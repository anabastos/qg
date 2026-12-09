#!/usr/bin/env python3
"""QG — ponte entre as tarefas do Notion e a agenda do Google.

Duas direções, ambas opcionais e reversíveis:

- **tarefa → agenda** (`push_task`): leva a tarefa pro calendário (com hora =
  compromisso de 30 min; só data = dia inteiro) e guarda o id do evento em
  `data/task_events.json`. Concluir a tarefa apaga o evento (`drop_task_event`).
- **agenda → tarefa** (`import_event`): cria a tarefa no Notion com a data/hora
  do evento e o pai escolhido. Evento **recorrente conta uma vez só**: a chave é
  o `recurringEventId`, não o id da ocorrência.

Só stdlib; usa o token do Google que o QG já guarda (`auth.access_token`).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import auth
import notion_api

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("QG_DATA_DIR") or os.path.join(HERE, "data")
TASK_EVENTS = os.environ.get("QG_TASK_EVENTS_FILE") or os.path.join(DATA_DIR, "task_events.json")
EVENT_TASKS = os.environ.get("QG_EVENT_TASKS_FILE") or os.path.join(DATA_DIR, "event_tasks.json")
EVENT_KINDS = os.environ.get("QG_EVENT_KINDS_FILE") or os.path.join(DATA_DIR, "event_kinds.json")
KINDS = ("rotina", "tarefa")

CAL_API = "https://www.googleapis.com/calendar/v3"
BRT = timezone(timedelta(hours=-3))
EVENT_MINUTES = 30          # duração do compromisso criado a partir de uma tarefa


class CalendarError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------ arquivos
def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _norm(tid: str) -> str:
    return str(tid or "").replace("-", "").strip().lower()


# ------------------------------------------------------------------ API REST
def _api(method: str, path: str, body: dict | None = None, allow_404: bool = False) -> dict:
    token = auth.access_token()
    if not token:
        raise CalendarError("sem token do Google Calendar — entre no QG com o Google", 503)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        CAL_API + path, method=method, data=data,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as res:
            raw = res.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        if allow_404 and exc.code in (404, 410):
            return {}
        raise CalendarError(f"Google Calendar {exc.code}: {detail}", 502) from exc
    except urllib.error.URLError as exc:
        raise CalendarError(f"não consegui falar com o Google: {exc.reason}", 502) from exc


# ------------------------------------------------------------------ util
def _parts(value) -> tuple:
    """`2026-12-10T19:00:00-03:00` → (date, 'HH:MM'); meia-noite = só o dia."""
    raw = str(value or "").strip()
    if not raw:
        return None, ""
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None, ""
    if dt.tzinfo is not None:
        dt = dt.astimezone(BRT)
    hm = dt.strftime("%H:%M")
    return dt.date(), ("" if hm == "00:00" else hm)


def _event_body(name: str, fim: str, task_id: str = "", url: str = "") -> dict:
    day, hm = _parts(fim)
    if day is None:
        raise ValueError("tarefa sem data: não dá pra colocar na agenda")
    desc = "tarefa do QG" + (f"\n{url}" if url else "")
    body = {
        "summary": name,
        "description": desc,
        "extendedProperties": {"private": {"qg_task": _norm(task_id)}} if task_id else {},
        "reminders": {"useDefault": True},
    }
    if hm:
        start = datetime(day.year, day.month, day.day, int(hm[:2]), int(hm[3:5]), tzinfo=BRT)
        body["start"] = {"dateTime": start.isoformat(), "timeZone": "America/Sao_Paulo"}
        body["end"] = {"dateTime": (start + timedelta(minutes=EVENT_MINUTES)).isoformat(),
                       "timeZone": "America/Sao_Paulo"}
    else:
        body["start"] = {"date": day.isoformat()}
        body["end"] = {"date": (day + timedelta(days=1)).isoformat()}
    return body


# ------------------------------------------------------------------ tarefa → agenda
def task_event(task_id: str) -> str | None:
    return _read(TASK_EVENTS).get(_norm(task_id))


def push_task(page: dict, fim: str) -> dict:
    """Cria (ou atualiza) o evento da tarefa na agenda. Devolve {ok, event_id}."""
    pid = _norm(page.get("id"))
    if not pid:
        raise ValueError("tarefa sem id")
    name = notion_api.prop_name(page) or "tarefa"
    body = _event_body(name, fim, pid, page.get("url") or "")
    links = _read(TASK_EVENTS)
    event_id = links.get(pid)
    if event_id:
        path = f"/calendars/primary/events/{urllib.parse.quote(event_id)}"
        if _api("PATCH", path, body, allow_404=True):
            return {"ok": True, "event_id": event_id, "updated": True}
        links.pop(pid, None)        # evento sumiu do calendário: cria de novo
    created = _api("POST", "/calendars/primary/events", body)
    event_id = created.get("id")
    if not event_id:
        raise CalendarError("o Google não devolveu o id do evento")
    links[pid] = event_id
    _write(TASK_EVENTS, links)
    return {"ok": True, "event_id": event_id, "created": True}


def drop_task_event(task_id: str) -> dict:
    """Apaga o evento da tarefa (concluir ou sair da agenda)."""
    pid = _norm(task_id)
    links = _read(TASK_EVENTS)
    event_id = links.pop(pid, None)
    if not event_id:
        return {"ok": True, "removed": False}
    _api("DELETE", f"/calendars/primary/events/{urllib.parse.quote(event_id)}", allow_404=True)
    _write(TASK_EVENTS, links)
    return {"ok": True, "removed": True, "event_id": event_id}


def push_from_id(task_id: str) -> dict:
    """Leva a tarefa pro calendário lendo o `Fim` direto do Notion."""
    page = notion_api.get_page(str(task_id or "").replace("-", ""))
    fim = notion_api.prop_date(page, "Fim")
    if not fim:
        raise ValueError("a tarefa não tem data — arraste ela pra um dia primeiro")
    return push_task(page, fim)


# ------------------------------------------------------------------ agenda → tarefa
def series_key(event: dict) -> str:
    """Chave de dedupe: evento recorrente conta uma vez (`recurringEventId`)."""
    return str(event.get("recurring_id") or event.get("id") or "").strip()


def import_event(event: dict, parent_id: str = "") -> dict:
    """Cria a tarefa no Notion a partir de um evento da agenda (uma por série)."""
    key = series_key(event)
    if not key:
        raise ValueError("evento sem id")
    links = _read(EVENT_TASKS)
    if key in links:
        return {"ok": True, "already": True, "task_id": links[key].get("task_id"),
                "name": links[key].get("name")}

    title = str(event.get("title") or "").strip()[:300] or "(evento)"
    start = str(event.get("start") or "").strip()
    if not start:
        raise ValueError("evento sem data")
    all_day = bool(event.get("all_day"))
    day, hm = _parts(start)
    if day is None:
        day = datetime.fromisoformat(start[:10]).date() if start[:4].isdigit() else None
    if day is None:
        raise ValueError("data do evento inválida")
    fim = f"{day.isoformat()}T{hm}:00-03:00" if (hm and not all_day) else day.isoformat()

    parent = _norm(parent_id) or None
    page = notion_api.create_task(title, fim=fim, parent_id=parent,
                                  text=f"importado da agenda ({event.get('calendar') or 'google'})")
    task_id = page.get("id")
    links[key] = {"task_id": task_id, "name": title, "event_id": event.get("id"),
                  "recurring": bool(event.get("recurring_id")),
                  "start": start,
                  "at": datetime.now(BRT).isoformat(timespec="seconds")}
    _write(EVENT_TASKS, links)
    return {"ok": True, "created": True, "task_id": task_id, "name": title}


def imported_events() -> dict:
    """Mapa chave-do-evento → tarefa criada (pro selo "já é tarefa" na agenda)."""
    return _read(EVENT_TASKS)


def event_task_for(event: dict) -> dict | None:
    return imported_events().get(series_key(event))


# ------------------------------------------------------------------ rotina × tarefa
def event_kinds() -> dict:
    """Classificação que ela escolheu na agenda: `rotina` ou `tarefa`."""
    raw = _read(EVENT_KINDS)
    return {k: v for k, v in raw.items() if v in KINDS}


def kind_for(event: dict) -> str:
    """Tipo do evento; sem escolha salva, recorrente = rotina e o resto = tarefa."""
    key = series_key(event)
    saved = event_kinds().get(key)
    if saved:
        return saved
    return "rotina" if str(event.get("recurring_id") or "") else "tarefa"


def set_kind(event: dict, kind: str) -> dict:
    if kind not in KINDS:
        raise ValueError("tipo inválido (rotina ou tarefa)")
    key = series_key(event)
    if not key:
        raise ValueError("evento sem id")
    kinds = event_kinds()
    kinds[key] = kind
    _write(EVENT_KINDS, kinds)
    return {"ok": True, "key": key, "kind": kind}


def links() -> dict:
    return {"tasks": _read(TASK_EVENTS), "events": imported_events(),
            "kinds": event_kinds()}
