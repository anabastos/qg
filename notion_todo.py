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
FAR = "9999-12-31"

_cache: dict = {"at": 0.0, "data": None}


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
    """Data que a seção significa: Hoje = hoje, Semana = domingo, resto = sem data."""
    today = today or _today()
    if section == HOJE:
        return today.isoformat()
    if section == SEMANA:
        return _sunday(today).isoformat()
    return None


def section_of(fim: str | None, blocked: bool, today: date | None = None) -> str:
    if blocked:
        return BLOCKED
    today = today or _today()
    day = _day(fim)
    if day is None:
        return DEPOIS
    if day <= today:
        return HOJE
    if day <= _sunday(today):
        return SEMANA
    return DEPOIS


def _sort_key(item: dict) -> tuple:
    day = _day(item.get("fim"))
    return (0 if item.get("fast") else 1,
            day.isoformat() if day else FAR,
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
    items = []
    for page in pages:
        if notion_api.prop_status(page) == "Done":
            continue
        name = notion_api.prop_name(page) or "(sem nome)"
        blocked = notion_api.prop_check(page, "Bloqueada")
        note = notion_api.prop_text(page) if blocked else ""
        fim = notion_api.prop_date(page, "Fim")
        parent_ids = notion_api.prop_relation(page, "Parent item")
        items.append({
            "id": page.get("id"),
            "text": f"{name} → {note}" if blocked else name,
            "raw": name,
            "name": name,
            "note": note,
            "done": False,
            "blocked": blocked,
            "section": section_of(fim, blocked, today),
            "fim": fim,
            "fast": bool(((page.get("properties") or {}).get("Fast") or {}).get("checkbox")),
            "parent": parents.get(parent_ids[0]) if parent_ids else None,
            "parent_id": parent_ids[0] if parent_ids else None,
            "parent_icon": parent_icons.get(parent_ids[0]) if parent_ids else None,
            "url": page.get("url"),
        })
    items.sort(key=_sort_key)
    return items


def build(force: bool = False) -> dict:
    """Lista aberta pronta pra UI. Cai no arquivo .md se o token faltar."""
    if not notion_api.configured():
        return _fallback("token do Notion não configurado")

    now = time.time()
    if not force and _cache["data"] and now - _cache["at"] < CACHE_TTL:
        return _cache["data"]

    try:
        pages = notion_api.query_all()
    except Exception as exc:  # noqa: BLE001
        return _fallback(str(exc))

    items = _items_from_pages(pages)
    data = {
        "ok": True,
        "source": "notion",
        "synced_at": datetime.now(BRT).isoformat(timespec="seconds"),
        "sections": SECTIONS,
        "items": items,
        "open": len(items),
        "done": 0,
        "counts": {
            "total": len(items),
            "hoje": sum(1 for i in items if i["section"] == HOJE),
            "semana": sum(1 for i in items if i["section"] == SEMANA),
            "blocked": sum(1 for i in items if i["section"] == BLOCKED),
        },
    }
    _cache.update({"at": now, "data": data})
    return data


def _fallback(reason: str) -> dict:
    import collector  # noqa: PLC0415  (evita ciclo na importação)

    data = collector.build_todos_file()
    data = dict(data)
    data["source"] = "arquivo"
    data["notice"] = f"Notion indisponível ({reason}); mostrando o .md antigo"
    return data


def invalidate() -> None:
    _cache["data"] = None
    _cache["at"] = 0.0


# ------------------------------------------------------------------- escrita
def _page_id(tid: str) -> str:
    """Aceita o id do Notion com ou sem hífens."""
    raw = str(tid or "").replace("-", "").strip().lower()
    if len(raw) != 32 or any(c not in "0123456789abcdef" for c in raw):
        raise ValueError("id inválido")
    return raw


def add(text: str, section: str = "") -> dict:
    fim = fim_for_section(section) if section in (HOJE, SEMANA) else None
    notion_api.create_task(text, fim=fim)
    invalidate()
    return build(force=True)


def done(tid: str) -> dict:
    """Concluir: NAS + lixeira do Notion."""
    notion_api.complete_page(_page_id(tid))
    invalidate()
    return build(force=True)


def move(tid: str, section: str) -> dict:
    pid = _page_id(tid)
    if section == BLOCKED:
        # sem motivo ainda; o botão 🔒 troca pelo motivo real
        notion_api.set_blocked(pid, True)
        notion_api.set_text(pid, "sem motivo ainda")
    elif section in SECTIONS:
        notion_api.set_blocked(pid, False)
        notion_api.set_text(pid, "")
        notion_api.set_fim(pid, fim_for_section(section))
    else:
        raise ValueError("seção desconhecida")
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
    if section in (HOJE, SEMANA):
        notion_api.set_fim(pid, fim_for_section(section))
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

    lista = build(force=True)
    items = lista.get("items") or []
    parents = [{"id": i["id"], "name": i["name"]}
               for i in items if not i.get("parent_id") and i["id"] != pid]
    parents.sort(key=lambda p: p["name"].lower())
    siblings = [{"id": i["id"], "name": i["name"]} for i in items if i.get("parent_id") == pid]

    return {
        "ok": True,
        "source": lista.get("source"),
        "task": {
            "id": pid,
            "name": notion_api.prop_name(page),
            "status": notion_api.prop_status(page),
            "inicio": notion_api.prop_date(page, "Início"),
            "fim": notion_api.prop_date(page, "Fim"),
            "category": [c for c in cats if c],
            "parent_id": parent_ids[0] if parent_ids else None,
            "parent_name": next((i["parent"] for i in items if i["id"] == pid), None),
            "parent_icon": next((i.get("parent_icon") for i in items if i["id"] == pid), None),
            "fast": notion_api.prop_check(page, "Fast"),
            "blocked": blocked,
            "note": notion_api.prop_text(page),
            "url": page.get("url"),
            "section": next((i["section"] for i in items if i["id"] == pid), None),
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
