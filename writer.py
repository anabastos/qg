#!/usr/bin/env python3
"""QG — content writer: projetos de roteiro montados por conversa.

Cada projeto é uma pasta `data/writer/<id>/project.json`:

    { id, name, kind, tone, audience, brief, script (markdown),
      messages: [{role, content, at}], created_at, updated_at, model }

A conversa é a interface: ela joga informação solta, referência e correção, e o
modelo devolve o **roteiro inteiro atualizado** (não um diff) + uma resposta
curta pro chat. Nada é apagado: as mensagens ficam no projeto.

Modelo: DeepSeek (`DEEPSEEK_API_KEY` no env ou em /opt/data/.env), configurável
em `writer_model` no qg.config.json. Só stdlib.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import auth

HERE = os.path.dirname(os.path.abspath(__file__))
WRITER_DIR = os.environ.get("QG_WRITER_DIR") or os.path.join(HERE, "data", "writer")
ENV_FILE = os.environ.get("QG_ENV_FILE", "/opt/data/.env")
BRT = timezone(timedelta(hours=-3))

API_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_MODEL = "deepseek-chat"
MAX_TOKENS = 4096
HISTORY_TURNS = 12
MAX_MESSAGE = 8000

SYSTEM = (
    "Você é o roteirista de conteúdo da Ana — DJ RAMBDA, DJ e produtora de São Paulo "
    "(hardcore, techno, bass, house). Ela usa esta conversa como mesa de trabalho: "
    "manda informação solta, referência, correção e pedido, e você mantém UM roteiro "
    "em markdown sempre completo e atualizado.\n\n"
    "Regras:\n"
    "- Responda SEMPRE em JSON válido com as chaves \"resposta\" e \"roteiro\".\n"
    "- \"roteiro\" é o documento INTEIRO reescrito (não diff, não \"...igual acima\"), "
    "pronto pra copiar. Use markdown com títulos (##), listas e parágrafos curtos.\n"
    "- \"resposta\" é 1–3 frases no chat: o que você mudou ou o que falta decidir. "
    "Sem elogio, sem resumo do roteiro inteiro.\n"
    "- Se a mensagem for só informação nova, incorpore no lugar certo do roteiro e "
    "diga em uma frase onde entrou.\n"
    "- Se faltar informação essencial (público, duração, objetivo), assuma o mais "
    "provável pelo contexto e escreva; pergunte no fim da \"resposta\" em uma linha.\n"
    "- Escreva em português do Brasil, voz ativa, sem clichê de IA (nada de "
    "\"mergulhe\", \"desvende\", \"no mundo de\").\n"
    "- Não invente dado factual (data, local, preço, nome de convidado): se não veio "
    "da conversa, deixe como [a definir].\n"
    "- Referências: as da lista 'Referências (links)' são URLs reais que ela adicionou. "
    "Quando citar alguma no roteiro, use link markdown [rótulo](url) com a URL exata da lista; "
    "nunca invente URL nem link de referência que não esteja na lista."
)

KINDS = ["roteiro de vídeo", "roteiro de set", "post", "carrossel", "newsletter",
         "legenda", "pitch"]


# ------------------------------------------------------------------ utilidades
def _now() -> str:
    return datetime.now(BRT).isoformat(timespec="seconds")


def _slug(txt: str, limit: int = 40) -> str:
    raw = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode()
    raw = re.sub(r"[^a-zA-Z0-9]+", "-", raw).strip("-").lower()
    return (raw[:limit] or "projeto").strip("-")


def _dir(pid: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{3,60}", str(pid or "")):
        raise ValueError("id inválido")
    return os.path.join(WRITER_DIR, pid)


def _load(pid: str) -> dict:
    path = os.path.join(_dir(pid), "project.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError as exc:
        raise ValueError("projeto não existe") from exc


def _save(project: dict) -> None:
    os.makedirs(_dir(project["id"]), exist_ok=True)
    project["updated_at"] = _now()
    tmp = os.path.join(_dir(project["id"]), "project.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(project, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, os.path.join(_dir(project["id"]), "project.json"))


def _api_key() -> str:
    for var in ("DEEPSEEK_API_KEY", "DEEPSEEK_KEY"):
        val = os.environ.get(var)
        if val:
            return val.strip()
    try:
        with open(ENV_FILE, encoding="utf-8") as fh:
            for line in fh:
                m = re.match(r"^(DEEPSEEK_API_KEY|DEEPSEEK_KEY)=(.+)$", line.strip())
                if m:
                    return m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def _model() -> str:
    try:
        return (auth.load_config().get("writer_model") or DEFAULT_MODEL).strip()
    except Exception:  # noqa: BLE001
        return DEFAULT_MODEL


# ------------------------------------------------------------------- projetos
URL_RE = re.compile(r"^https?://", re.I)


def _clean_refs(raw) -> list[dict]:
    """Normaliza referências: aceita "https://…", "www.x.com" ou {url,label}."""
    out: list[dict] = []
    seen: set[str] = set()
    if isinstance(raw, str):
        raw = [r for r in re.split(r"[\s,]+", raw) if r]
    for r in raw or []:
        if isinstance(r, str):
            url, label = r.strip(), ""
        elif isinstance(r, dict):
            url = str(r.get("url") or r.get("href") or "").strip()
            label = str(r.get("label") or r.get("title") or "").strip()
        else:
            continue
        if not url:
            continue
        if not URL_RE.match(url):
            if re.match(r"^[\w-]+(\.[\w-]+)+(/|$)", url):
                url = "https://" + url
            else:
                continue
        if url in seen:
            continue
        seen.add(url)
        out.append({"url": url[:1000], "label": label[:200]})
    return out[:60]


def list_all() -> list[dict]:
    out = []
    if not os.path.isdir(WRITER_DIR):
        return out
    for name in os.listdir(WRITER_DIR):
        if name.startswith("."):
            continue
        path = os.path.join(WRITER_DIR, name, "project.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                p = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        out.append({
            "id": p.get("id", name), "name": p.get("name", "(sem nome)"),
            "kind": p.get("kind", ""), "updated_at": p.get("updated_at", ""),
            "messages": len(p.get("messages") or []),
            "script_chars": len(p.get("script") or ""),
            "refs_count": len(p.get("refs") or []),
        })
    out.sort(key=lambda p: p.get("updated_at", ""), reverse=True)
    return out


def get(pid: str) -> dict:
    p = _load(pid)
    p.setdefault("messages", [])
    p.setdefault("script", "")
    p.setdefault("refs", [])
    return p


def create(payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("dá um nome pro projeto")
    os.makedirs(WRITER_DIR, exist_ok=True)
    base = _slug(name)
    pid = base
    n = 2
    while os.path.isdir(os.path.join(WRITER_DIR, pid)):
        pid = f"{base}-{n}"
        n += 1
    project = {
        "id": pid[:60],
        "name": name[:120],
        "kind": str(payload.get("kind") or KINDS[0]),
        "tone": str(payload.get("tone") or "").strip()[:200],
        "audience": str(payload.get("audience") or "").strip()[:200],
        "brief": str(payload.get("brief") or "").strip()[:2000],
        "refs": _clean_refs(payload.get("refs")),
        "script": "",
        "messages": [],
        "model": _model(),
        "created_at": _now(),
        "updated_at": _now(),
    }
    _save(project)
    return project


def update(pid: str, patch: dict) -> dict:
    p = _load(pid)
    for key in ("name", "kind", "tone", "audience", "brief"):
        if key in patch:
            p[key] = str(patch[key] or "").strip()[:2000]
    if "refs" in patch:
        p["refs"] = _clean_refs(patch.get("refs"))
    if "script" in patch:
        p["script"] = str(patch["script"] or "")[:60000]
    _save(p)
    return get(pid)


def delete(pid: str) -> None:
    """Some da lista, mas não é destruído: vai pra lixeira ao lado do diretório."""
    import shutil
    path = _dir(pid)
    if not os.path.isdir(path):
        raise ValueError("projeto não existe")
    trash = os.path.join(os.path.dirname(WRITER_DIR.rstrip("/")), ".trash-writer")
    os.makedirs(trash, exist_ok=True)
    shutil.move(path, os.path.join(trash, f"{os.path.basename(path)}-{int(datetime.now().timestamp())}"))


# ---------------------------------------------------------------------- chat
def _llm(messages: list[dict], key: str, model: str) -> dict:
    body = json.dumps({
        "model": model,
        "messages": messages,
        "max_tokens": MAX_TOKENS,
        "temperature": 0.8,
        "response_format": {"type": "json_object"},
    }).encode()
    req = urllib.request.Request(API_URL, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8", "replace")).get("error", {}).get("message", "")
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"modelo recusou ({exc.code}): {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"sem conexão com o modelo: {exc.reason}") from exc
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("o modelo devolveu vazio")
    return {"raw": content, "usage": data.get("usage") or {}}


def _parse(raw: str) -> dict:
    txt = raw.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```[a-zA-Z]*\n?", "", txt)
        txt = re.sub(r"\n?```$", "", txt).strip()
    try:
        obj = json.loads(txt)
    except json.JSONDecodeError:
        start, end = txt.find("{"), txt.rfind("}")
        if start < 0 or end <= start:
            return {"resposta": "", "roteiro": ""}
        try:
            obj = json.loads(txt[start:end + 1])
        except json.JSONDecodeError:
            return {"resposta": txt[:400], "roteiro": ""}
    if not isinstance(obj, dict):
        return {"resposta": "", "roteiro": ""}
    return {
        "resposta": str(obj.get("resposta") or obj.get("resposta_chat") or "").strip(),
        "roteiro": str(obj.get("roteiro") or obj.get("script") or "").strip(),
    }


def chat(pid: str, text: str) -> dict:
    text = str(text or "").strip()
    if not text:
        raise ValueError("mensagem vazia")
    if len(text) > MAX_MESSAGE:
        raise ValueError(f"mensagem muito longa (máx. {MAX_MESSAGE} caracteres)")
    key = _api_key()
    if not key:
        raise RuntimeError("falta a DEEPSEEK_API_KEY no ambiente do QG")

    p = _load(pid)
    p.setdefault("messages", [])
    p.setdefault("script", "")

    context = [
        f"Projeto: {p['name']}",
        f"Tipo: {p.get('kind', '')}",
    ]
    if p.get("audience"):
        context.append(f"Público: {p['audience']}")
    if p.get("tone"):
        context.append(f"Tom: {p['tone']}")
    if p.get("brief"):
        context.append(f"Briefing inicial: {p['brief']}")
    if p.get("refs"):
        linhas = [f"- {r.get('label') or r['url']}: {r['url']}" if r.get("label") else f"- {r['url']}"
                  for r in p["refs"]]
        context.append("Referências (links) que ela adicionou:\n" + "\n".join(linhas))
    context.append("Roteiro atual:\n" + (p.get("script") or "(vazio — comece do zero)"))

    msgs = [{"role": "system", "content": SYSTEM + "\n\n" + "\n".join(context)}]
    for m in p["messages"][-HISTORY_TURNS:]:
        if m.get("role") in ("user", "assistant") and m.get("content"):
            msgs.append({"role": m["role"], "content": m["content"]})
    msgs.append({"role": "user", "content": text})

    out = _llm(msgs, key, _model())
    parsed = _parse(out["raw"])

    p["messages"].append({"role": "user", "content": text, "at": _now()})
    p["messages"].append({"role": "assistant",
                          "content": parsed["resposta"] or "(roteiro atualizado)",
                          "at": _now()})
    if parsed["roteiro"]:
        p["script"] = parsed["roteiro"][:60000]
    p["last_usage"] = out["usage"]
    _save(p)
    return get(pid)
