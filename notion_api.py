"""Escrita no Notion (marcar uma tarefa como Done) via REST.

O app não usa o MCP — ele precisa de um token de integração do Notion em
`/opt/data/secrets/notion-token` (a página "Kanban life" conectada à
integração). Sem o arquivo, o QG responde com um erro claro em vez de fingir
que salvou.

Marcar como feita = `Status: Done` (não apaga a página). O `notion_tasks`
esconde as Done do plano, então na prática a tarefa "sai" da lista.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

API = "https://api.notion.com/v1"
VERSION = "2025-09-03"
TOKEN_FILE = os.environ.get("QG_NOTION_TOKEN_FILE", "/opt/data/secrets/notion-token")


def token() -> str | None:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fh:
            value = fh.read().strip()
    except OSError:
        return None
    return value or None


def configured() -> bool:
    return bool(token())


def _request(method: str, path: str, payload: dict | None = None) -> dict:
    tok = token()
    if not tok:
        raise RuntimeError("token do Notion não configurado em /opt/data/secrets/notion-token")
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
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            raw = res.read()
            return json.loads(raw or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"Notion {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"não consegui falar com o Notion: {exc.reason}") from exc


def mark_done(page_id: str) -> dict:
    """`Status: Done` na página; devolve o objeto atualizado."""
    if not page_id:
        raise ValueError("id da página faltando")
    return _request("PATCH", f"/pages/{page_id}", {
        "properties": {"Status": {"status": {"name": "Done"}}},
    })


def status() -> dict:
    """Diagnóstico pra UI (sem expor o token)."""
    return {"configured": configured(), "token_file": TOKEN_FILE}
