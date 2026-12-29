#!/usr/bin/env python3
"""QG — rotinas (manhã / tarde / noite / qualquer hora × dias ou meta na semana) com check-ins.

Rotina é o que se repete: mora aqui, **não** no Notion (lá fica só tarefa com começo e fim).

Cada rotina tem:

    periodo   manha | tarde | noite | qualquer (vale o dia inteiro, sem período)
    modo      "dias"    → dias fixos da semana (dias = [1,3,5])
              "semana"  → meta de N vezes na semana, aparecendo todo dia até bater (meta = 3)

Marcar feito grava um check-in do dia (1 por dia por rotina). No modo "semana" a rotina
volta no dia seguinte até a meta da semana ser batida — o contador é "2 de 3 na semana".

Arquivos (no volume do NAS, em `data/`):

    routines.json         {"itens":[{id, nome, periodo, modo, dias, meta, criado_em}]}
    routine_checks.json   {"YYYY-MM-DD": ["id", ...]}

Dias da semana na convenção do JS (`getDay`): 0=domingo … 6=sábado. Semana = segunda→domingo.
Só stdlib.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("QG_ROUTINES_DIR") or os.path.join(HERE, "data")
ROUTINES_FILE = os.path.join(DATA_DIR, "routines.json")
CHECKS_FILE = os.path.join(DATA_DIR, "routine_checks.json")

BRT = timezone(timedelta(hours=-3))
PERIODOS = ("manha", "tarde", "noite", "qualquer")
PERIODO_LABEL = {"manha": "manhã", "tarde": "tarde", "noite": "noite", "qualquer": "qualquer hora"}
DIAS_TODOS = [0, 1, 2, 3, 4, 5, 6]
DIAS_LABEL = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]
MODOS = ("dias", "semana")
KEEP_DAYS = 180          # histórico mantido (dias)


def hoje_brt() -> date:
    return datetime.now(BRT).date()


def _dow(d: date) -> int:
    """0=domingo … 6=sábado (mesma convenção do getDay do JS)."""
    return (d.weekday() + 1) % 7


def _read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _itens() -> list[dict]:
    data = _read_json(ROUTINES_FILE, {"itens": []})
    itens = data.get("itens") if isinstance(data, dict) else []
    return itens if isinstance(itens, list) else []


def _save_itens(itens: list[dict]) -> None:
    _write_json(ROUTINES_FILE, {"itens": itens})


def _checks() -> dict[str, list[str]]:
    data = _read_json(CHECKS_FILE, {})
    return data if isinstance(data, dict) else {}


def _clean_dias(dias) -> list[int]:
    if dias is None:
        return list(DIAS_TODOS)
    if isinstance(dias, str):
        dias = [d for d in dias.replace(" ", "").split(",") if d != ""]
    return sorted({int(d) for d in dias if str(d).lstrip("-").isdigit() and 0 <= int(d) <= 6})


def _clean_meta(meta) -> int:
    try:
        n = int(meta)
    except (TypeError, ValueError):
        n = 3
    return max(1, min(7, n))


def _norm(it: dict) -> dict:
    """Garante os campos novos em itens antigos (só `dias`)."""
    it.setdefault("modo", "dias" if it.get("dias") else "semana")
    it.setdefault("meta", max(1, len(it.get("dias") or [])) if it.get("modo") == "dias" else 3)
    it.setdefault("dias", [] if it["modo"] == "semana" else list(DIAS_TODOS))
    return it


def add(nome: str, periodo: str = "manha", dias=None, modo: str = "dias", meta=None) -> dict:
    nome = (nome or "").strip()
    if not nome:
        raise ValueError("nome vazio")
    if periodo not in PERIODOS:
        raise ValueError("período inválido (manha, tarde, noite ou qualquer)")
    modo = modo or "dias"
    if modo not in MODOS:
        raise ValueError("modo inválido (dias ou semana)")
    itens = _itens()
    item = {
        "id": uuid.uuid4().hex[:10],
        "nome": nome[:120],
        "periodo": periodo,
        "modo": modo,
        "dias": [] if modo == "semana" else (_clean_dias(dias) or list(DIAS_TODOS)),
        "meta": _clean_meta(meta if meta is not None else (len(_clean_dias(dias)) or 3)),
        "criado_em": datetime.now(BRT).isoformat(timespec="seconds"),
    }
    itens.append(item)
    _save_itens(itens)
    return item


def update(rid: str, patch: dict) -> dict:
    itens = _itens()
    for it in itens:
        if it["id"] != rid:
            continue
        _norm(it)
        if "nome" in patch and str(patch["nome"]).strip():
            it["nome"] = str(patch["nome"]).strip()[:120]
        if "periodo" in patch:
            if patch["periodo"] not in PERIODOS:
                raise ValueError("período inválido")
            it["periodo"] = patch["periodo"]
        if "modo" in patch:
            if patch["modo"] not in MODOS:
                raise ValueError("modo inválido")
            it["modo"] = patch["modo"]
            if it["modo"] == "dias" and not it["dias"]:
                it["dias"] = list(DIAS_TODOS)
        if "dias" in patch:
            dias = _clean_dias(patch["dias"])
            if dias:
                it["dias"] = dias
        if "meta" in patch:
            it["meta"] = _clean_meta(patch["meta"])
        _save_itens(itens)
        return it
    raise ValueError("rotina não encontrada")


def delete(rid: str) -> None:
    itens = _itens()
    novos = [it for it in itens if it["id"] != rid]
    if len(novos) == len(itens):
        raise ValueError("rotina não encontrada")
    _save_itens(novos)
    checks = _checks()
    for dia in list(checks):
        if rid in checks[dia]:
            checks[dia] = [x for x in checks[dia] if x != rid]
            if not checks[dia]:
                del checks[dia]
    _write_json(CHECKS_FILE, checks)


def _prune(checks: dict, today: date) -> None:
    limite = (today - timedelta(days=KEEP_DAYS)).isoformat()
    for dia in list(checks):
        if dia < limite:
            del checks[dia]


def toggle(rid: str, dia: str | None = None) -> dict:
    if rid not in {it["id"] for it in _itens()}:
        raise ValueError("rotina não encontrada")
    d = date.fromisoformat(dia) if dia else hoje_brt()
    if d > hoje_brt():
        raise ValueError("não dá pra marcar um dia que ainda não chegou")
    checks = _checks()
    key = d.isoformat()
    feito = checks.get(key, [])
    if rid in feito:
        feito = [x for x in feito if x != rid]
    else:
        feito = feito + [rid]
    if feito:
        checks[key] = feito
    else:
        checks.pop(key, None)
    _prune(checks, hoje_brt())
    _write_json(CHECKS_FILE, checks)
    return checks


def checkins() -> dict:
    """Só o histórico: {data: [ids]}."""
    return _checks()


# ------------------------------------------------------------------ contas
def _semana(today: date) -> list[date]:
    """Segunda → domingo da semana de `today`."""
    seg = today - timedelta(days=today.weekday())
    return [seg + timedelta(days=i) for i in range(7)]


def _feitos_no_periodo(checks: dict, rid: str, dias: list[date]) -> int:
    return sum(1 for d in dias if rid in checks.get(d.isoformat(), []))


def _meta_semana(it: dict) -> int:
    return it["meta"] if it["modo"] == "semana" else max(1, len(it["dias"]))


def _streak(it: dict, checks: dict, today: date) -> int:
    """dias seguidos (modo dias) ou semanas batendo a meta (modo semana)."""
    if it["modo"] == "semana":
        meta = it["meta"]
        seg = today - timedelta(days=today.weekday())
        n = 0
        # semana atual só conta se já bateu; senão começa na anterior
        semana_atual = _feitos_no_periodo(checks, it["id"], [seg + timedelta(days=i) for i in range(7)])
        if semana_atual < meta:
            seg -= timedelta(days=7)
        for _ in range(60):
            dias = [seg + timedelta(days=i) for i in range(7)]
            if _feitos_no_periodo(checks, it["id"], dias) >= meta:
                n += 1
                seg -= timedelta(days=7)
            else:
                break
        return n
    n = 0
    d = today
    if _dow(d) in it["dias"] and it["id"] not in checks.get(d.isoformat(), []):
        d = d - timedelta(days=1)
    for _ in range(400):
        if _dow(d) in it["dias"]:
            if it["id"] in checks.get(d.isoformat(), []):
                n += 1
            else:
                break
        d = d - timedelta(days=1)
    return n


def _pct30(it: dict, checks: dict, today: date, janela: int = 28) -> dict:
    """Últimos 28 dias: previsto (modo dias) ou meta proporcional (modo semana)."""
    inicio = today - timedelta(days=janela)
    dias = [inicio + timedelta(days=i) for i in range(janela)]
    feito = _feitos_no_periodo(checks, it["id"], dias)
    if it["modo"] == "semana":
        previsto = it["meta"] * (janela / 7)
    else:
        previsto = sum(1 for d in dias if _dow(d) in it["dias"])
    previsto_i = int(round(previsto))
    return {
        "feito28": feito,
        "previsto28": previsto_i,
        "pct28": round(100 * feito / previsto_i) if previsto_i else None,
    }


def _linha(it: dict, checks: dict, today: date) -> dict:
    sem = _semana(today)
    dias_sem = [d for d in sem if d <= today]
    feito_sem = _feitos_no_periodo(checks, it["id"], dias_sem)
    meta_sem = _meta_semana(it)
    return {
        **it,
        "feito_hoje": it["id"] in checks.get(today.isoformat(), []),
        "feito_semana": feito_sem,
        "meta_semana": meta_sem,
        "restante_semana": max(0, meta_sem - feito_sem),
        "streak": _streak(it, checks, today),
        **_pct30(it, checks, today),
    }


def build_state(dia: str | None = None) -> dict:
    """Estado que o QG consome: o que toca hoje por período, semana e stats."""
    today = date.fromisoformat(dia) if dia else hoje_brt()
    dow = _dow(today)
    checks = _checks()
    itens = [_norm(dict(it)) for it in _itens()]

    grupos = {p: [] for p in PERIODOS}
    for it in itens:
        linha = _linha(it, checks, today)
        if it["modo"] == "dias":
            aparece = dow in it["dias"]
        else:  # meta na semana: aparece todo dia até bater a meta
            aparece = linha["restante_semana"] > 0 or linha["feito_hoje"]
        if aparece:
            grupos[it["periodo"]].append(linha)

    for p in PERIODOS:
        grupos[p].sort(key=lambda x: (x["feito_hoje"], x["nome"].lower()))

    total = sum(1 for v in grupos.values() for x in v if not x["feito_hoje"])

    sem = _semana(today)
    sem_meta = sum(_meta_semana(it) for it in itens)
    sem_feito = sum(_feitos_no_periodo(checks, it["id"], sem) for it in itens)

    ultimos = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        ultimos.append({
            "data": d.isoformat(), "dow": _dow(d), "label": DIAS_LABEL[_dow(d)],
            "dia": d.day, "feitos": len(checks.get(d.isoformat(), [])),
        })

    return {
        "ok": True,
        "hoje": today.isoformat(),
        "hoje_label": DIAS_LABEL[dow],
        "dow": dow,
        "periodos": PERIODOS,
        "periodo_label": PERIODO_LABEL,
        "dias_label": DIAS_LABEL,
        "grupos": grupos,
        "resumo": {"feito": 0, "total": total},
        "semana_atual": {
            "inicio": sem[0].isoformat(), "fim": sem[-1].isoformat(),
            "feito": sem_feito, "meta": sem_meta,
            "pct": round(100 * sem_feito / sem_meta) if sem_meta else None,
        },
        "ultimos7": ultimos,
        "itens": [_linha(it, checks, today) for it in
                  sorted(itens, key=lambda x: (PERIODOS.index(x["periodo"]), x["nome"].lower()))],
    }


if __name__ == "__main__":
    print(json.dumps(build_state(), ensure_ascii=False, indent=1)[:1200])
