"""Cliente REST do Notion para o QG (tarefas).

Usa um token de integração interno em `/opt/data/secrets/notion-token` — o token
do MCP expira em 8h e só funciona contra o endpoint MCP, então não serve pra
script/app. Sem o arquivo, `configured()` é False e o QG cai no arquivo .md
(ver `notion_todo.build`), em vez de fingir que salvou.

Concluir tarefa = gravar no NAS (`tasks/checked/done-<data>.txt` +
`tasks/completed.jsonl`) e mandar a página pra lixeira do Notion. O Notion fica
só com o que está aberto; o histórico mora no NAS.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.notion.com/v1"
VERSION = "2025-09-03"
TOKEN_FILE = os.environ.get("QG_NOTION_TOKEN_FILE", "/opt/data/secrets/notion-token")

# Kanban life / TO DO
DATA_SOURCE_ID = os.environ.get(
    "QG_NOTION_DS", "3de08fdd-75a0-4a14-bdf9-357775661f21")

BRT = timezone(timedelta(hours=-3))
TASKS_ROOT = os.environ.get("QG_TASKS_ROOT", "/opt/data/tasks")
CHECKED_DIR = os.path.join(TASKS_ROOT, "checked")
COMPLETED_LOG = os.path.join(TASKS_ROOT, "completed.jsonl")


def token() -> str | None:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fh:
            value = fh.read().strip()
    except OSError:
        return None
    return value or None


def configured() -> bool:
    return bool(token())


class NotionError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _request(method: str, path: str, payload: dict | None = None) -> dict:
    tok = token()
    if not tok:
        raise NotionError(
            "token do Notion não configurado em /opt/data/secrets/notion-token", 503)
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        API + path,
        method=method,
        data=data,
        headers={
            "Authorization": f"Bearer {tok}",
            "Notion-Version": VERSION,
            "Content-Type": "application/json",
        },
    )
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                raw = res.read()
                return json.loads(raw or b"{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:400]
            if exc.code == 404 and "/data_sources/" in path:
                raise NotionError(
                    "a integração do Notion não tem acesso ao board TO DO — no Notion, "
                    "abre o database TO DO → '...' → Connections → adiciona a integração "
                    "\"hermes\" (ou em notion.so/my-integrations → hermes → Access)", 503) from exc
            if exc.code == 429 or exc.code >= 500:
                last = NotionError(f"Notion {exc.code}: {detail}", 502)
                time.sleep(0.8 * (attempt + 1))
                continue
            raise NotionError(f"Notion {exc.code}: {detail}", 502) from exc
        except urllib.error.URLError as exc:
            last = NotionError(f"não consegui falar com o Notion: {exc.reason}", 502)
            time.sleep(0.8 * (attempt + 1))
    raise last or NotionError("falha desconhecida no Notion")


# ------------------------------------------------------------------ leitura
def query_all(page_size: int = 100) -> list[dict]:
    """Todas as páginas da data source, paginado (o padrão já exclui a lixeira)."""
    out: list[dict] = []
    cursor = None
    while True:
        payload: dict = {"page_size": page_size}
        if cursor:
            payload["start_cursor"] = cursor
        res = _request("POST", f"/data_sources/{DATA_SOURCE_ID}/query", payload)
        out.extend(res.get("results") or [])
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
        if not cursor:
            break
    return out


def get_page(page_id: str) -> dict:
    return _request("GET", f"/pages/{page_id}")


def plain(prop: dict | None) -> str:
    if not prop:
        return ""
    kind = prop.get("type")
    if kind == "title":
        chunks = prop.get("title") or []
    elif kind == "rich_text":
        chunks = prop.get("rich_text") or []
    else:
        return ""
    return "".join(c.get("plain_text") or "" for c in chunks).strip()


def prop_name(page: dict) -> str:
    for value in (page.get("properties") or {}).values():
        if isinstance(value, dict) and value.get("type") == "title":
            return plain(value)
    return ""


def prop_status(page: dict) -> str:
    status = (page.get("properties") or {}).get("Status") or {}
    if status.get("type") == "status" and status.get("status"):
        return status["status"].get("name") or ""
    return ""


def prop_date(page: dict, name: str = "Fim") -> str | None:
    value = (page.get("properties") or {}).get(name) or {}
    if value.get("type") == "date" and value.get("date"):
        return value["date"].get("start")
    return None


def prop_text(page: dict, name: str = "Text") -> str:
    return plain((page.get("properties") or {}).get(name))


def prop_check(page: dict, name: str) -> bool:
    value = (page.get("properties") or {}).get(name) or {}
    return bool(value.get("checkbox")) if value.get("type") == "checkbox" else False


def prop_relation(page: dict, name: str) -> list[str]:
    value = (page.get("properties") or {}).get(name) or {}
    if value.get("type") == "relation":
        return [r.get("id") for r in (value.get("relation") or []) if r.get("id")]
    return []


def prop_multi(page: dict, name: str) -> list[str]:
    """Nomes de um `multi_select` (vazio quando a propriedade não existe)."""
    value = (page.get("properties") or {}).get(name) or {}
    return [c.get("name") for c in (value.get("multi_select") or []) if c.get("name")]


# ------------------------------------------------------------------ escrita
def create_task(name: str, fim: str | None = None, inicio: str | None = None,
                parent_id: str | None = None, category: list[str] | None = None,
                fast: bool = False, text: str = "") -> dict:
    props: dict = {
        "Name": {"title": [{"text": {"content": name[:2000]}}]},
        "Status": {"status": {"name": "Not started"}},
    }
    if fim:
        props["Fim"] = {"date": {"start": fim}}
    if inicio:
        props["Início"] = {"date": {"start": inicio}}
    if parent_id:
        props["Parent item"] = {"relation": [{"id": parent_id}]}
    if category:
        props["Category"] = {"multi_select": [{"name": c} for c in category]}
    if fast:
        props["Fast"] = {"checkbox": True}
    if text:
        props["Text"] = {"rich_text": [{"text": {"content": text[:2000]}}]}
    return _request("POST", "/pages", {
        "parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE_ID},
        "properties": props,
    })


def patch_props(page_id: str, props: dict) -> dict:
    return _request("PATCH", f"/pages/{page_id}", {"properties": props})


def set_fim(page_id: str, day: str | None) -> dict:
    return patch_props(page_id, {"Fim": {"date": {"start": day} if day else None}})


def set_text(page_id: str, text: str) -> dict:
    payload = {"rich_text": [{"text": {"content": text}}] if text else []}
    return patch_props(page_id, {"Text": payload})


def set_status(page_id: str, status: str) -> dict:
    return patch_props(page_id, {"Status": {"status": {"name": status}}})


def set_blocked(page_id: str, blocked: bool) -> dict:
    return patch_props(page_id, {"Bloqueada": {"checkbox": bool(blocked)}})


def archive(page_id: str) -> dict:
    """Manda a página pra lixeira do Notion."""
    try:
        return _request("PATCH", f"/pages/{page_id}", {"in_trash": True})
    except NotionError:
        return _request("PATCH", f"/pages/{page_id}", {"archived": True})


# ------------------------------------------------------------------ NAS
def record_done(page: dict) -> dict:
    """Grava a tarefa concluída no NAS. Devolve o registro gravado.

    Dois destinos: `checked/done-<data>.txt` (uma tarefa por linha, formato que a
    lista já usava) e `completed.jsonl` (linha JSON com id do Notion, pai,
    categoria e datas — o histórico rico, que é o que sobra quando o Notion
    arquiva). Data sempre em BRT.
    """
    name = prop_name(page)
    props = page.get("properties") or {}
    cats = [c.get("name") for c in ((props.get("Category") or {}).get("multi_select") or [])]
    stamp = datetime.now(BRT)
    rec = {
        "id": page.get("id"),
        "name": name,
        "url": page.get("url"),
        "status": prop_status(page),
        "fim": prop_date(page, "Fim"),
        "inicio": prop_date(page, "Início"),
        "parents": prop_relation(page, "Parent item"),
        "category": [c for c in cats if c],
        "nota": prop_text(page),
        "concluida_em": stamp.isoformat(timespec="seconds"),
        "origem": "notion",
    }
    os.makedirs(CHECKED_DIR, exist_ok=True)
    day_file = os.path.join(CHECKED_DIR, f"done-{stamp.date().isoformat()}.txt")
    existing = set()
    if os.path.exists(day_file):
        with open(day_file, encoding="utf-8") as fh:
            existing = {l.strip().lower() for l in fh if l.strip()}
    if name and name.lower() not in existing:
        with open(day_file, "a", encoding="utf-8") as fh:
            fh.write(name + "\n")
    with open(COMPLETED_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def complete_page(page_id: str) -> dict:
    """Concluir = gravar no NAS e mandar a página pra lixeira."""
    if not page_id:
        raise ValueError("id da página faltando")
    page = get_page(page_id)
    if page.get("in_trash") or page.get("archived"):
        return {"ok": True, "already": True, "id": page_id}
    rec = record_done(page)
    archive(page_id)
    return {"ok": True, "id": page_id, "saved": rec}


def mark_done(page_id: str) -> dict:
    """Compat: concluir também arquiva (o Notion não guarda o histórico)."""
    return complete_page(page_id)


def status() -> dict:
    """Diagnóstico pra UI (sem expor o token)."""
    return {"configured": configured(), "token_file": TOKEN_FILE,
            "data_source": DATA_SOURCE_ID}
