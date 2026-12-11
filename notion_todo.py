"""Aba Tarefas do QG em cima do Notion (TO DO / Kanban life).

O Notion é a fonte única: o app lê as páginas abertas da data source e grava
nelas (adicionar, marcar feita, mover de "seção", bloquear). Concluir salva no
NAS e manda a página pra lixeira — o histórico não fica no Notion.

Seções não existem no Notion; elas são derivadas do prazo (`Fim`), como a Ana
pediu: Fim <= hoje = **Hoje**, até domingo = **Semana**, sem data = **Não
prioritários**. Bloqueada é a tarefa com motivo no campo `Text` — o app mostra
como `tarefa → motivo` (mesmo formato do arquivo .md antigo).
"""

from __future__ import annotations

import os
import re
import time
from datetime import date, datetime, timedelta

import notion_api

BRT = notion_api.BRT
CACHE_TTL = float(os.environ.get("QG_NOTION_TTL", "20"))

SECTIONS = ["Hoje", "Semana", "Não prioritários", "Blocked"]
STATUSES = ["Not started", "On going", "Scheduled", "In progress", "Done"]
CATEGORIES = ["Reading", "Programming", "Music", "Health", "Arts", "Content Creator",
              "Eletrica", "Casa", "Selfcare", "Workstuff", "Objectives", "Economizar",
              "Dinheiro", "DJ", "Academia", "Empreendedorismo", "Educacao", "Doc/Write",
              "portfolio"]
HOJE, SEMANA, DEPOIS, BLOCKED = SECTIONS
WEEK_ONLY = "semana"     # "esta semana (sem dia)" = domingo desta semana, sem hora
NO_DATE = "sem-data"     # sem data nenhuma
FAR = "9999-12-31"
DOW_PT = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]

_cache: dict = {"at": 0.0, "items": None}


def _today() -> date:
    return datetime.now(BRT).date()


def _sunday(today: date) -> date:
    return today + timedelta(days=(6 - today.weekday()))


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def fim_for_section(section: str, today: date | None = None) -> str | None:
    """Data que a seção significa (compat com as seções antigas)."""
    today = today or _today()
    if section == HOJE:
        return today.isoformat()
    if section == SEMANA:
        return _sunday(today).isoformat()
    return None


def _monday(today: date) -> date:
    return today - timedelta(days=today.weekday())


def when_parts(value) -> tuple[date | None, str]:
    """Separa o `Fim` do Notion em (dia, HH:MM). Meia-noite quer dizer só o dia."""
    if not value:
        return None, ""
    raw = str(value).strip()
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return _day(raw), ""
    if dt.tzinfo is not None:
        dt = dt.astimezone(BRT)
    hm = dt.strftime("%H:%M")
    return dt.date(), ("" if hm == "00:00" else hm)


def fim_value(day: date | None, hm: str = "") -> str | None:
    """Volta pro formato do Notion: `YYYY-MM-DD` ou datetime com fuso de SP."""
    if day is None:
        return None
    if hm:
        return f"{day.isoformat()}T{hm}:00-03:00"
    return day.isoformat()


def section_of(fim: str | None, blocked: bool, today: date | None = None,
               parent_status: str | None = None) -> str:
    """Chave da seção: data do `Fim`, ou uma das faixas.

    `semana` é **só** tarefa sem data nenhuma cujo projeto pai está `On going` (rotina
    sem dia marcado) — nunca uma tarefa com data que calhou de cair no domingo: ela
    ficava na faixa "esta semana (sem dia)" e sumia do calendário (reclamação dela).
    """
    if blocked:
        return BLOCKED
    today = today or _today()
    day, hm = when_parts(fim)
    if day is None:
        return WEEK_ONLY if str(parent_status or "") == "On going" else NO_DATE
    return day.isoformat()


def _sort_key(item: dict) -> tuple:
    return (0 if item.get("fast") else 1,
            item.get("fim") or FAR,
            item["text"].lower())


def _icon(page: dict) -> str:
    """Emoji do ícone da página (as páginas pai têm emoji; as tarefas quase nunca)."""
    icon = page.get("icon") or {}
    if icon.get("type") == "emoji":
        return icon.get("emoji") or ""
    return ""


def _items_from_pages(pages: list[dict], today: date | None = None) -> list[dict]:
    parents = {p.get("id"): notion_api.prop_name(p) for p in pages}
    parent_icons = {p.get("id"): _icon(p) for p in pages if _icon(p)}
    parent_status = {p.get("id"): notion_api.prop_status(p) for p in pages}
    # página que tem sub-itens é "tarefa pai": ela vive como projeto/guarda-chuva
    # na Home (notion_tasks), não na lista da aba Tarefas.
    kids = {}
    for page in pages:
        for pid in notion_api.prop_relation(page, "Parent item"):
            kids[pid] = kids.get(pid, 0) + 1
    items = []
    for page in pages:
        if notion_api.prop_status(page) == "Done":
            continue
        pid = page.get("id")
        name = notion_api.prop_name(page) or "(sem nome)"
        blocked = notion_api.prop_check(page, "Bloqueada")
        note = notion_api.prop_text(page) if blocked else ""
        fim = notion_api.prop_date(page, "Fim")
        fim_day, hm = when_parts(fim)
        parent_ids = notion_api.prop_relation(page, "Parent item")
        items.append({
            "id": page.get("id"),
            "text": f"{name} → {note}" if blocked else name,
            "raw": name,
            "name": name,
            "note": note,
            "done": False,
            "blocked": blocked,
            "status": notion_api.prop_status(page),
            "section": section_of(fim, blocked, today,
                                  parent_status.get(parent_ids[0]) if parent_ids else None),
            "fim": fim,
            "fim_date": fim_day.isoformat() if fim_day else None,
            "hm": hm,
            "inicio": notion_api.prop_date(page, "Início"),
            "category": notion_api.prop_multi(page, "Category"),
            "icon": _icon(page),
            "fast": bool(((page.get("properties") or {}).get("Fast") or {}).get("checkbox")),
            "is_parent": pid in kids,
            "kids": kids.get(pid, 0),
            "parent": parents.get(parent_ids[0]) if parent_ids else None,
            "parent_status": parent_status.get(parent_ids[0]) if parent_ids else None,
            "parent_id": parent_ids[0] if parent_ids else None,
            "parent_icon": parent_icons.get(parent_ids[0]) if parent_ids else None,
            "url": page.get("url"),
        })
    items.sort(key=_sort_key)
    return items


def _all_items(force: bool = False) -> list[dict]:
    """Itens abertos de todas as páginas (pais incluídas), com cache curto."""
    now = time.time()
    if not force and _cache["items"] is not None and now - _cache["at"] < CACHE_TTL:
        return _cache["items"]
    items = _items_from_pages(notion_api.query_all())
    _cache.update({"at": now, "items": items})
    return items


def _section_label(key: str, today: date) -> str:
    """Rótulo humano da seção (a chave é a data ISO; `semana`/`sem-data`/`Blocked`)."""
    if key == BLOCKED:
        return "Blocked"
    if key == WEEK_ONLY:
        return "rotina · sem data (projeto on going)"
    if key == NO_DATE:
        return "sem data (não prioritário)"
    day = _day(key)
    if day is None:
        return key
    dow = DOW_PT[day.weekday()]
    if day < today:
        return f"atrasada · {dow} {day:%d/%m}"
    if day == today:
        return f"hoje · {dow} {day:%d/%m}"
    if day == today + timedelta(days=1):
        return f"amanhã · {dow} {day:%d/%m}"
    return f"{dow} {day:%d/%m}"


def build(force: bool = False, keep_parents: bool = False) -> dict:
    """Lista aberta pronta pra UI. Cai no arquivo .md se o token faltar.

    A lista é agrupada **por data** (chave = `YYYY-MM-DD`), não mais por
    Hoje/Semana/Não prioritários. Por padrão só saem as tarefas **filhas** (e as
    soltas, que não têm sub-item): as páginas pai ficam fora, que é o que a Ana
    pediu — o guarda-chuva aparece na Home e no rolê de pais ativos da semana.
    `keep_parents` existe pro painel de detalhes, que precisa escolher o pai.
    """
    if not notion_api.configured():
        return _fallback("token do Notion não configurado")

    try:
        all_items = _all_items(force)
    except Exception as exc:  # noqa: BLE001
        return _fallback(str(exc))

    today = _today()
    items = all_items if keep_parents else [i for i in all_items if not i["is_parent"]]

    # ordem: datas crescentes → esta semana (sem dia) → sem data → Blocked
    dates = sorted({i["section"] for i in items if i["section"] not in (WEEK_ONLY, NO_DATE, BLOCKED)})
    order = list(dates)
    for key in (WEEK_ONLY, NO_DATE, BLOCKED):
        if any(i["section"] == key for i in items):
            order.append(key)

    # pais ativos: faixa Início→Fim de cada guarda-chuva, pro calendarinho dizer
    # quais projetos estão rolando em cada dia e até quando.
    plan_parents = [{
        "id": i["id"], "name": i["name"], "icon": i.get("icon") or "",
        "inicio": (i.get("inicio") or "")[:10] or None,
        "fim": i.get("fim_date"), "kids": i.get("kids", 0), "status": i.get("status"),
    } for i in all_items if i["is_parent"]]

    # candidatos a **tarefa pai**: páginas sem `Parent item` (guarda-chuva e soltas).
    # Vão no payload pra que criar e editar tarefa escolham o projeto sem outra
    # request; `is_parent` separa os projetos das páginas soltas no optgroup do select.
    parent_options = [{
        "id": i["id"], "name": i["name"], "icon": i.get("icon") or "",
        "kids": i.get("kids", 0), "is_parent": bool(i["is_parent"]), "status": i.get("status"),
    } for i in all_items if not i.get("parent_id")]
    parent_options.sort(key=lambda p: (not p["is_parent"], p["name"].lower()))

    data = {
        "ok": True,
        "source": "notion",
        "synced_at": datetime.now(BRT).isoformat(timespec="seconds"),
        "today": today.isoformat(),
        "week_start": _monday(today).isoformat(),
        "sections": order,
        "section_labels": {k: _section_label(k, today) for k in order},
        "items": items,
        "open": len(items),
        "done": 0,
        "counts": {
            "total": len(items),
            "hoje": sum(1 for i in items if i["fim_date"] == today.isoformat()),
            "semana": sum(1 for i in items if i["section"] == WEEK_ONLY),
            "blocked": sum(1 for i in items if i["section"] == BLOCKED),
            "sem_data": sum(1 for i in items if i["section"] == NO_DATE),
            "com_hora": sum(1 for i in items if i.get("hm")),
        },
        "parents_hidden": sum(1 for i in all_items if i["is_parent"]),
        "plan_parents": plan_parents,
        "parent_options": parent_options,
    }
    return data


def _fallback(reason: str) -> dict:
    import collector  # noqa: PLC0415  (evita ciclo na importação)

    data = collector.build_todos_file()
    data = dict(data)
    data["source"] = "arquivo"
    data["notice"] = f"Notion indisponível ({reason}); mostrando o .md antigo"
    return data


def invalidate() -> None:
    _cache["items"] = None
    _cache["at"] = 0.0


# ------------------------------------------------------------------- escrita
def _norm(tid: str) -> str:
    """Id do Notion sem hífen e em minúsculas, pra comparar."""
    return str(tid or "").replace("-", "").strip().lower()


def _page_id(tid: str) -> str:
    """Aceita o id do Notion com ou sem hífens."""
    raw = _norm(tid)
    if len(raw) != 32 or any(c not in "0123456789abcdef" for c in raw):
        raise ValueError("id inválido")
    return raw


def _parse_hm(value) -> str:
    hm = str(value or "").strip()
    if not hm:
        return ""
    try:
        datetime.strptime(hm, "%H:%M")
    except ValueError as exc:
        raise ValueError(f"hora inválida: {hm}") from exc
    return hm


def fim_from_section(section: str, hm: str = "") -> str | None:
    """Chave da seção (ou `2026-12-10T19:00`) → valor do `Fim` no Notion."""
    today = _today()
    s = str(section or "").strip()
    day = None
    time_part = ""
    if s == HOJE:
        day = today
    elif s in (SEMANA, WEEK_ONLY):
        day = _sunday(today)
    elif s in (NO_DATE, DEPOIS, ""):
        return None
    else:
        try:
            if "T" in s:
                day_s, time_part = s.split("T", 1)
                time_part = time_part[:5]
                datetime.strptime(time_part, "%H:%M")
                day = date.fromisoformat(day_s[:10])
            else:
                day = date.fromisoformat(s[:10])
        except ValueError as exc:
            raise ValueError(f"seção desconhecida: {section}") from exc
    return fim_value(day, _parse_hm(hm) or time_part)


def add(text: str, section: str = "", hm: str = "", fast: bool = False,
        agenda: bool = False, inicio: str = "", parent_id: str = "") -> dict:
    """Cria a tarefa no Notion.

    `section` é o **Fim** (data, `semana`, `sem-data` ou data+hora). `inicio`, quando
    vem, marca que a tarefa é um intervalo (`Início` → `Fim`); sem ele a tarefa fica
    com uma data só, como ela pediu. `parent_id` já nasce como sub-item do projeto
    escolhido (a "tarefa pai" do formulário).
    """
    name = re.sub(r"\s+", " ", str(text or "")).strip()
    if not name:
        raise ValueError("tarefa sem nome")
    # `semana` = sem data fixa (não cai no domingo): fica na faixa de rotina
    fim = None if section == WEEK_ONLY else fim_from_section(section, hm)
    ini = str(inicio or "").strip()[:10] or None
    if ini:
        try:
            date.fromisoformat(ini)
        except ValueError as exc:
            raise ValueError(f"data de início inválida: {ini}") from exc
        if fim and ini > fim[:10]:
            ini, fim = fim[:10], ini
    parent = _page_id(parent_id) if str(parent_id or "").strip() else None
    page = notion_api.create_task(name, fim=fim, inicio=ini, fast=bool(fast),
                                  parent_id=parent)
    invalidate()
    out = build(force=True)
    out["created"] = {"id": page.get("id"), "name": name, "fim": fim,
                      "parent_id": parent}
    if agenda and fim:
        import calendar_bridge  # noqa: PLC0415
        try:
            out["agenda"] = calendar_bridge.push_task(page, fim)
        except Exception as exc:  # noqa: BLE001
            out["agenda"] = {"ok": False, "error": str(exc)}
    return out


def _agenda_link(pid: str):
    """Id do evento da agenda ligado a essa tarefa (None se não está na agenda)."""
    try:
        import calendar_bridge  # noqa: PLC0415

        return calendar_bridge.task_event(pid)
    except Exception:  # noqa: BLE001
        return None


def done(tid: str) -> dict:
    """Concluir: NAS + lixeira do Notion (e tira o evento da agenda, se houver)."""
    pid = _page_id(tid)
    notion_api.complete_page(pid)
    try:
        import calendar_bridge  # noqa: PLC0415

        calendar_bridge.drop_task_event(pid)
    except Exception:  # noqa: BLE001
        pass
    invalidate()
    return build(force=True)


def move(tid: str, section: str) -> dict:
    pid = _page_id(tid)
    if section == BLOCKED:
        # sem motivo ainda; o botão 🔒 troca pelo motivo real
        notion_api.set_blocked(pid, True)
        notion_api.set_text(pid, "sem motivo ainda")
    else:
        # `semana` = rotina sem data fixa: largar ali tira a data (não joga no domingo)
        fim = None if section == WEEK_ONLY else fim_from_section(section)
        notion_api.set_blocked(pid, False)
        notion_api.set_text(pid, "")
        notion_api.set_fim(pid, fim)
    invalidate()
    return build(force=True)


def block(tid: str, reason: str) -> dict:
    pid = _page_id(tid)
    notion_api.set_blocked(pid, True)
    notion_api.set_text(pid, reason)
    invalidate()
    return build(force=True)


def unblock(tid: str, section: str = "") -> dict:
    pid = _page_id(tid)
    notion_api.set_blocked(pid, False)
    notion_api.set_text(pid, "")
    if section:
        notion_api.set_fim(pid, fim_from_section(section))
    invalidate()
    return build(force=True)


# ------------------------------------------------------------------- detalhe
def detail(tid: str) -> dict:
    """Tudo que a tarefa tem, pronto pro painel de edição do QG."""
    pid = _page_id(tid)
    page = notion_api.get_page(pid)
    if page.get("in_trash") or page.get("archived"):
        raise ValueError("essa tarefa já foi concluída (está na lixeira)")

    props = page.get("properties") or {}
    cats = [c.get("name") for c in ((props.get("Category") or {}).get("multi_select") or [])]
    parent_ids = notion_api.prop_relation(page, "Parent item")
    blocked = notion_api.prop_check(page, "Bloqueada")
    fim_day, fim_hm = when_parts(notion_api.prop_date(page, "Fim"))

    lista = build(force=True, keep_parents=True)
    items = lista.get("items") or []
    # os ids que vêm do Notion têm hífen e o `pid` aqui não — comparar normalizado,
    # senão o pai e os sub-itens do painel somem (comparação de id cru falha sempre).
    me = next((i for i in items if _norm(i["id"]) == pid), None)
    # pais = páginas sem `Parent item` (inclui as guarda-chuva e as soltas);
    # a lista da aba Tarefas não as mostra, mas o seletor do painel precisa delas.
    parents = [{"id": i["id"], "name": i["name"], "icon": i.get("icon") or "",
                "kids": i.get("kids", 0), "is_parent": bool(i["is_parent"])}
               for i in items if not i.get("parent_id") and _norm(i["id"]) != pid]
    parents.sort(key=lambda p: (not p["is_parent"], p["name"].lower()))
    siblings = [{"id": i["id"], "name": i["name"]}
                for i in items if i.get("parent_id") and _norm(i["parent_id"]) == pid]

    return {
        "ok": True,
        "source": lista.get("source"),
        "task": {
            "id": pid,
            "name": notion_api.prop_name(page),
            "status": notion_api.prop_status(page),
            "inicio": notion_api.prop_date(page, "Início"),
            "fim": notion_api.prop_date(page, "Fim"),
            "fim_date": fim_day.isoformat() if fim_day else None,
            "hm": fim_hm,
            "category": [c for c in cats if c],
            "parent_id": parent_ids[0] if parent_ids else None,
            "parent_name": (me or {}).get("parent"),
            "parent_icon": (me or {}).get("parent_icon"),
            "fast": notion_api.prop_check(page, "Fast"),
            "blocked": blocked,
            "note": notion_api.prop_text(page),
            "url": page.get("url"),
            "section": (me or {}).get("section"),
            "in_agenda": _agenda_link(pid),
        },
        "children": siblings,
        "options": {"statuses": STATUSES, "categories": CATEGORIES, "parents": parents},
    }


def update(tid: str, fields: dict) -> dict:
    """Edita as propriedades da página (o mesmo que editar no Notion).

    `status: "Done"` não vira propriedade: conclui de verdade (NAS + lixeira).
    """
    pid = _page_id(tid)
    fields = fields or {}

    if str(fields.get("status") or "") == "Done":
        notion_api.complete_page(pid)
        try:
            import calendar_bridge  # noqa: PLC0415

            calendar_bridge.drop_task_event(pid)
        except Exception:  # noqa: BLE001
            pass
        invalidate()
        return {"ok": True, "completed": True, "todos": build(force=True)}

    props: dict = {}
    if "name" in fields:
        name = re.sub(r"\s+", " ", str(fields.get("name") or "")).strip()
        if not name:
            raise ValueError("nome não pode ficar vazio")
        props["Name"] = {"title": [{"text": {"content": name[:2000]}}]}
    if "status" in fields:
        status = str(fields.get("status") or "").strip()
        if status not in STATUSES:
            raise ValueError("status inválido")
        props["Status"] = {"status": {"name": status}}
    for key, prop in (("inicio", "Início"), ("fim", "Fim")):
        if key in fields:
            value = str(fields.get(key) or "").strip()[:10] or None
            if value:
                try:
                    date.fromisoformat(value)
                except ValueError as exc:
                    raise ValueError(f"data inválida em {key}: {value}") from exc
            props[prop] = {"date": {"start": value} if value else None}
    # hora: só o `Fim` aceita (a tarefa vira compromisso com horário na agenda)
    if "hm" in fields:
        hm = _parse_hm(fields.get("hm"))
        raw_fim = str(fields.get("fim") or "").strip()[:10]
        if "fim" in fields and not raw_fim:
            props["Fim"] = {"date": None}          # sem data = sem hora
        else:
            day = _day(raw_fim) or when_parts(
                notion_api.prop_date(notion_api.get_page(pid), "Fim"))[0]
            if day is not None:
                props["Fim"] = {"date": {"start": fim_value(day, hm)}}
    if "category" in fields:
        cats = [c for c in (fields.get("category") or []) if c in CATEGORIES]
        props["Category"] = {"multi_select": [{"name": c} for c in cats]}
    if "parent_id" in fields:
        parent = str(fields.get("parent_id") or "").strip()
        if parent and parent.replace("-", "") == pid:
            raise ValueError("a tarefa não pode ser pai dela mesma")
        props["Parent item"] = {"relation": [{"id": _page_id(parent)}] if parent else []}
    if "fast" in fields:
        props["Fast"] = {"checkbox": bool(fields.get("fast"))}
    if "blocked" in fields:
        props["Bloqueada"] = {"checkbox": bool(fields.get("blocked"))}
    if "note" in fields:
        note = str(fields.get("note") or "").strip()[:2000]
        props["Text"] = {"rich_text": [{"text": {"content": note}}] if note else []}

    if not props:
        raise ValueError("nada para salvar")
    notion_api.patch_props(pid, props)
    invalidate()
    return {"ok": True, "todos": build(force=True), "task": detail(pid)["task"]}
