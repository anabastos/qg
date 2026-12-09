"""Tarefas do Notion (kanban "TO DO" / Kanban life) — o plano do dia.

Lê o snapshot `data/notion_tasks.json` (gravado pelo sync do Notion) e devolve
a lista na ordem que a Ana pediu:

1. **Fast** — tarefas rápidas, sem priorização, sempre no topo;
2. tarefas cujo **pai** está em `In progress`;
3. tarefas cujo **pai** está em `Scheduled`;
4. o resto (`On going`, `Not started`, sem pai).

Dentro de cada grupo a ordem é por data (`Fim`, senão `Início`), mais próxima
primeiro; sem data vai para o fim do grupo. Tarefas `Done` ficam fora do plano.

Também monta a visão de kanban (pais agrupados por `Status`) usada pela aba.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta, timezone

DEFAULT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "notion_tasks.json")

PARENT_RANK = {"In progress": 1, "Scheduled": 2}
KANBAN_ORDER = ["In progress", "Scheduled", "On going", "Not started", "Done"]
FAR_FUTURE = "9999-12-31"


def snapshot_file() -> str:
    return os.environ.get("QG_NOTION_FILE", DEFAULT_FILE)


def _load() -> dict:
    try:
        with open(snapshot_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("snapshot inválido")
        data.setdefault("parents", [])
        data.setdefault("tasks", [])
        return data
    except FileNotFoundError:
        return {"ok": False, "error": "snapshot ainda não gerado", "parents": [], "tasks": []}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc), "parents": [], "tasks": []}


def refresh(max_age_min: float = 5, force: bool = False) -> bool:
    """Regrava o snapshot a partir da API do Notion (o kanban fica vivo).

    Devolve True se regravou. Sem token ou com erro, mantém o snapshot antigo —
    a aba continua mostrando a última leitura boa em vez de esvaziar.
    """
    import time

    import notion_api  # noqa: PLC0415  (evita import circular no carregamento)

    if not notion_api.configured():
        return False
    try:
        age = (time.time() - os.path.getmtime(snapshot_file())) / 60
    except OSError:
        age = 1e9
    if not force and age < max_age_min:
        return False

    try:
        pages = notion_api.query_all()
    except Exception:  # noqa: BLE001
        return False

    parents, tasks = [], []
    for page in pages:
        if page.get("in_trash") or page.get("archived"):
            continue
        icon = page.get("icon") or {}
        row = {
            "id": (page.get("id") or "").replace("-", ""),
            "name": notion_api.prop_name(page) or "(sem nome)",
            "icon": icon.get("emoji") if icon.get("type") == "emoji" else None,
            "status": notion_api.prop_status(page),
            "start": notion_api.prop_date(page, "Início"),
            "end": notion_api.prop_date(page, "Fim"),
            "fast": bool(((page.get("properties") or {}).get("Fast") or {}).get("checkbox")),
            "url": page.get("url"),
        }
        parent_ids = notion_api.prop_relation(page, "Parent item")
        if parent_ids:
            row["parent_id"] = parent_ids[0].replace("-", "")
            tasks.append(row)
        else:
            parents.append(row)

    known = {p["id"] for p in parents}
    orphans = [r for r in tasks if r.get("parent_id") not in known]
    for row in orphans:  # pai arquivado/fora da data source = vira tarefa solta
        row.pop("parent_id", None)
        tasks.remove(row)
        parents.append(row)

    payload = {
        "ok": True,
        "synced_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": f"notion:collection://{notion_api.DATA_SOURCE_ID}",
        "note": "snapshot gerado da API do Notion pelo QG",
        "parents": parents,
        "tasks": tasks,
    }
    target = snapshot_file()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, target)
    return True


def _day(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def bucket(task: dict, today: date) -> str:
    """Hoje / amanhã / atrasada / esta semana / depois / sem data (pelo Fim)."""
    end = _day(task.get("end")) or _day(task.get("start"))
    if not end:
        return "sem data"
    if end < today:
        return "atrasada"
    if end == today:
        return "hoje"
    if end == today + timedelta(days=1):
        return "amanhã"
    if end <= today + timedelta(days=7):
        return "esta semana"
    return "depois"


def _sort_date(task: dict) -> str:
    end = _day(task.get("end"))
    start = _day(task.get("start"))
    if end:
        return end.isoformat()
    if start:
        return start.isoformat()
    return FAR_FUTURE


def _norm(value) -> str:
    return " ".join(str(value or "").lower().split())


def find_task(name: str) -> dict | None:
    """Acha a tarefa do snapshot pelo nome (para casar um item do .md)."""
    target = _norm(name)
    if not target:
        return None
    snap = _load()
    rows = snap.get("tasks", [])
    exact = [t for t in rows if _norm(t.get("name")) == target]
    if len(exact) == 1:
        return exact[0]
    partial = [t for t in rows if target in _norm(t.get("name")) or _norm(t.get("name")) in target]
    return partial[0] if len(partial) == 1 else None


def build(today: date | None = None) -> dict:
    refresh()  # mantém o snapshot fresco quando há token do Notion
    today = today or date.today()
    snap = _load()
    parents = {p["id"]: p for p in snap.get("parents", []) if p.get("id")}

    all_tasks = []
    for raw in snap.get("tasks", []):
        parent = parents.get(raw.get("parent_id") or "")
        all_tasks.append({
            "id": raw.get("id"),
            "name": raw.get("name") or "(sem nome)",
            "status": raw.get("status") or "",
            "done": (raw.get("status") or "") == "Done",
            "start": raw.get("start"),
            "end": raw.get("end"),
            "fast": bool(raw.get("fast")),
            "url": raw.get("url"),
            "parent": parent.get("name") if parent else None,
            "parent_id": parent.get("id") if parent else None,
            "parent_status": parent.get("status") if parent else None,
            "parent_url": parent.get("url") if parent else None,
            "bucket": bucket(raw, today),
        })

    tasks = [t for t in all_tasks if not t["done"]]

    def rank(task: dict) -> int:
        if task["fast"]:
            return 0
        return PARENT_RANK.get(task["parent_status"] or "", 3)

    tasks.sort(key=lambda t: (rank(t), _sort_date(t), t["name"].lower()))

    groups = []
    for key, label in (("fast", "Fast"), ("in_progress", "Pai em andamento"),
                       ("scheduled", "Pai agendado"), ("other", "Resto")):
        if key == "fast":
            items = [t for t in tasks if t["fast"]]
        elif key == "in_progress":
            items = [t for t in tasks if not t["fast"] and t["parent_status"] == "In progress"]
        elif key == "scheduled":
            items = [t for t in tasks if not t["fast"] and t["parent_status"] == "Scheduled"]
        else:
            items = [t for t in tasks if not t["fast"] and t["parent_status"] not in PARENT_RANK]
        groups.append({"key": key, "label": label, "count": len(items), "tasks": items})

    # kanban: pais por Status, com as tarefas filhas (abertas primeiro)
    columns = []
    for status in KANBAN_ORDER:
        cards = []
        for parent in snap.get("parents", []):
            if (parent.get("status") or "") != status:
                continue
            children = [t for t in all_tasks if t["parent_id"] == parent.get("id")]
            open_children = [t for t in children if not t["done"]]
            nxt = next((t for t in sorted(open_children, key=_sort_date) if t["end"] or t["start"]), None)
            cards.append({
                "id": parent.get("id"),
                "name": parent.get("name"),
                "icon": parent.get("icon"),
                "status": status,
                "start": parent.get("start"),
                "end": parent.get("end"),
                "url": parent.get("url"),
                "total": len(children),
                "open": len(open_children),
                "next": nxt["name"] if nxt else None,
                "next_date": nxt["end"] if nxt else None,
                "children": open_children,
            })
        columns.append({"status": status, "count": len(cards), "cards": cards})

    return {
        "ok": bool(snap.get("ok", True)) and bool(snap.get("parents")),
        "error": snap.get("error"),
        "synced_at": snap.get("synced_at"),
        "counts": {
            "total": len(tasks),
            "fast": sum(1 for t in tasks if t["fast"]),
            "today": sum(1 for t in tasks if t["bucket"] == "hoje"),
            "late": sum(1 for t in tasks if t["bucket"] == "atrasada"),
        },
        "groups": groups,
        "tasks": tasks,
        "kanban": columns,
    }


def sync_note() -> str:
    """Texto curto pro rodapé da UI."""
    snap = _load()
    stamp = snap.get("synced_at")
    if not stamp:
        return "sem sync"
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        return "sync " + moment.strftime("%d/%m %H:%M")
    except ValueError:
        return "sync " + str(stamp)[:16]
