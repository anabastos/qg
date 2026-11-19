"""Aba Zap — leitor do log do bridge WhatsApp (`messages.jsonl`).

O bridge do Hermes grava 1 JSON por linha (`ts` em ms, `chat_id`, `chat_name`,
`is_group`, `from_me`, `sender_name`, `kind`, `text`). O arquivo passa de 45 MB,
então o índice é montado **uma vez** e atualizado de forma incremental: cada
request só lê os bytes novos (o arquivo é append-only) e, se ele encolher ou for
trocado, o índice é refeito do zero.

Nada aqui escreve no WhatsApp — é só leitura. Envio fica no bridge (`/send`).
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

WA_FILE = os.environ.get("QG_WA_FILE", "/opt/data/whatsapp-inbox/messages.jsonl")
MEDIA_DIR = os.environ.get("QG_WA_MEDIA_DIR", os.path.join(os.path.dirname(WA_FILE), "media"))
BRT = timezone(timedelta(hours=-3))

MAX_TEXT = 4000          # texto guardado por mensagem
PREVIEW = 180            # tamanho do preview na lista
DEFAULT_DAYS = 30
MAX_LIMIT = 400

KIND_LABEL = {
    "image": "📷 foto",
    "video": "🎬 vídeo",
    "voice": "🎤 áudio",
    "audio": "🎤 áudio",
    "sticker": "🎨 figurinha",
    "document": "📄 documento",
    "poll": "📊 enquete",
    "contact": "👤 contato",
    "location": "📍 localização",
    "other": "•",
}

_lock = threading.Lock()
_state: dict = {"offset": 0, "ino": None, "chats": {}, "total": 0, "lines": 0, "built_at": 0.0}


# ------------------------------------------------------------------ índice
def _new_chat(cid: str, is_group: bool) -> dict:
    return {"id": cid, "name": "", "group": bool(is_group), "msgs": [],
            "names": {}, "phones": {}}


def _add(rec: dict) -> None:
    cid = rec.get("chat_id") or ""
    if not cid:
        return
    chats = _state["chats"]
    c = chats.get(cid)
    if c is None:
        c = chats[cid] = _new_chat(cid, rec.get("is_group") or cid.endswith("@g.us"))
    try:
        ts = int(rec.get("ts") or 0)
    except (TypeError, ValueError):
        return
    if not ts:
        return
    nm = rec.get("chat_name")
    if nm:
        c["name"] = nm
    from_me = bool(rec.get("from_me"))
    sender = rec.get("sender_name") or ""
    if sender and not from_me:
        c["names"][sender] = c["names"].get(sender, 0) + 1
    sid = rec.get("sender_id") or ""
    if not from_me and sid.endswith("@s.whatsapp.net"):
        num = sid.split("@")[0].split(":")[0]
        if num.isdigit():
            c["phones"][num] = c["phones"].get(num, 0) + 1
    kind = rec.get("kind") or "text"
    text = rec.get("text") or ""
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "…"
    if kind == "poll" and not text:
        poll = rec.get("poll") or {}
        bits = [poll.get("name") or ""] + list(poll.get("options") or [])
        text = " — ".join(b for b in bits if b)
    c["msgs"].append([ts, 1 if from_me else 0, sender, kind, text, rec.get("id") or ""])
    _state["total"] += 1
    _state["lines"] += 1


def _rebuild() -> None:
    _state.update({"offset": 0, "ino": None, "chats": {}, "total": 0, "lines": 0})


def _ensure() -> bool:
    """Mantém o índice sincronizado com o arquivo. Devolve True se há dados."""
    with _lock:
        try:
            st = os.stat(WA_FILE)
        except OSError:
            _rebuild()
            return False
        if _state["ino"] != st.st_ino or st.st_size < _state["offset"]:
            _rebuild()
        if st.st_size == _state["offset"]:
            return bool(_state["total"])
        try:
            with open(WA_FILE, "rb") as fh:
                fh.seek(_state["offset"])
                buf = fh.read(st.st_size - _state["offset"])
        except OSError:
            return bool(_state["total"])
        end = buf.rfind(b"\n")
        if end < 0:                      # última linha ainda incompleta
            return bool(_state["total"])
        chunk = buf[: end + 1]
        for line in chunk.split(b"\n"):
            if not line.strip():
                continue
            try:
                rec = json.loads(line.decode("utf-8", "replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                _add(rec)
        _state["offset"] += len(chunk)
        _state["ino"] = st.st_ino
        _state["built_at"] = time.time()
        return True


# ------------------------------------------------------------------ helpers
def _fmt_phone(num: str) -> str:
    if num.startswith("55") and len(num) >= 12:
        ddd, rest = num[2:4], num[4:]
        if len(rest) == 9:
            return f"+55 {ddd} {rest[:5]}-{rest[5:]}"
        if len(rest) == 8:
            return f"+55 {ddd} {rest[:4]}-{rest[4:]}"
    return "+" + num


def _name(c: dict) -> str:
    if c["name"]:
        return c["name"]
    if c["names"]:
        return max(c["names"].items(), key=lambda kv: kv[1])[0]
    if c.get("phones"):
        return _fmt_phone(max(c["phones"].items(), key=lambda kv: kv[1])[0])
    cid = c["id"]
    head = cid.split("@")[0]
    if "@newsletter" in cid:
        return "canal …" + head[-4:]
    if "@lid" in cid:
        return "contato …" + head[-4:]
    return head


def _preview(m: list) -> str:
    text = (m[4] or "").replace("\n", " ").strip()
    label = KIND_LABEL.get(m[3])
    if label and m[3] != "other":
        text = (label + (" · " + text if text else "")).strip()
    elif not text:
        text = "[sem texto]"
    return text[:PREVIEW]


def _hm(ts: int, now: datetime) -> str:
    dt = datetime.fromtimestamp(ts / 1000, BRT)
    today = now.date()
    if dt.date() == today:
        return dt.strftime("%H:%M")
    if dt.date() == today - timedelta(days=1):
        return "ontem"
    if dt.year == today.year:
        return dt.strftime("%d/%m")
    return dt.strftime("%d/%m/%y")


def _window(cut_ms: int) -> list[tuple[dict, list]]:
    out = []
    for c in _state["chats"].values():
        msgs = c["msgs"]
        if not msgs or msgs[-1][0] < cut_ms:
            continue
        out.append((c, msgs))
    out.sort(key=lambda t: t[1][-1][0], reverse=True)
    return out


MIME_BY_EXT = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
    "gif": "image/gif", "mp4": "video/mp4", "3gp": "video/3gpp", "mov": "video/quicktime",
    "ogg": "audio/ogg", "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac",
    "wav": "audio/wav", "pdf": "application/pdf",
}
MEDIA_KINDS = ("image", "video", "voice", "audio", "sticker", "document")
MEDIA_EXTS = ("jpg", "jpeg", "png", "webp", "gif", "mp4", "3gp", "mov", "ogg", "mp3", "m4a", "aac", "wav", "pdf", "bin")


def _safe_id(mid: str) -> str:
    mid = (mid or "").strip()
    if not mid or len(mid) > 120:
        return ""
    for ch in mid:
        if not (ch.isalnum() or ch in "-_"):
            return ""
    return mid


def media_path(mid: str) -> tuple[str, str] | None:
    """(caminho, mime) da midia da mensagem `mid`, ou None. O bridge grava media/<id>.<ext>."""
    safe = _safe_id(mid)
    if not safe:
        return None
    for ext in MEDIA_EXTS:
        p = os.path.join(MEDIA_DIR, f"{safe}.{ext}")
        if os.path.exists(p):
            return p, MIME_BY_EXT.get(ext, "application/octet-stream")
    return None


def media_file(mid: str) -> dict | None:
    """Metadados da midia para a UI (URL autenticada por ?t=, mime e tamanho)."""
    found = media_path(mid)
    if not found:
        return None
    p, mime = found
    try:
        size = os.path.getsize(p)
    except OSError:
        return None
    return {"url": f"/api/zap/media?id={_safe_id(mid)}", "mime": mime,
            "ext": p.rsplit(".", 1)[-1].lower(), "bytes": size}


# ------------------------------------------------------------------- API
def chats(days: int = DEFAULT_DAYS, q: str = "", only: str = "all", limit: int = 250) -> dict:
    """Lista de conversas, da mais recente para a mais antiga."""
    if not _ensure():
        return {"ok": False, "chats": [], "error": "log do WhatsApp indisponível"}
    now = time.time()
    now_dt = datetime.now(BRT)
    cut = int((now - days * 86400) * 1000) if days and days > 0 else 0
    ql = (q or "").strip().lower()

    rows = []
    counted = 0
    for c, msgs in _window(cut):
        name = _name(c)
        if only == "grupos" and not c["group"]:
            continue
        news = "@newsletter" in c["id"]
        if only == "pessoas" and (c["group"] or news):
            continue
        if only == "esperando" and (msgs[-1][1] == 1 or c["group"] or news):
            continue
        if ql:
            hit = ql in name.lower()
            if not hit:
                hit = any(ql in (m[4] or "").lower() for m in reversed(msgs[-1500:]))
            if not hit:
                continue
        # primeira mensagem dentro da janela (contagem da janela)
        start = 0
        if cut:
            lo, hi = 0, len(msgs) - 1
            start = len(msgs)
            while lo <= hi:
                mid = (lo + hi) // 2
                if msgs[mid][0] >= cut:
                    start, hi = mid, mid - 1
                else:
                    lo = mid + 1
        win = msgs[start:]
        last = msgs[-1]
        counted += len(win)
        waiting = round((now - last[0] / 1000) / 3600, 1) if last[1] == 0 else None
        rows.append({
            "id": c["id"], "name": name, "group": c["group"],
            "kind": "grupo" if c["group"] else ("canal" if news else "pessoa"),
            "n": len(win), "today": sum(1 for m in win if m[0] / 1000 >= now - 86400),
            "last": _preview(last), "ts": last[0], "hm": _hm(last[0], now_dt),
            "from_me": bool(last[1]), "sender": last[2] or "",
            "waiting_h": waiting,
        })
        if len(rows) >= limit:
            break
    return {"ok": True, "chats": rows, "days": days, "q": q, "only": only,
            "total": counted, "chats_total": len(rows)}


def thread(chat_id: str, limit: int = 120, before: int = 0) -> dict:
    """Mensagens de uma conversa, em ordem cronológica."""
    if not _ensure():
        return {"ok": False, "error": "log do WhatsApp indisponível"}
    c = _state["chats"].get(chat_id)
    if c is None:
        return {"ok": False, "error": "conversa não encontrada"}
    msgs = c["msgs"]
    if before:
        idx = len(msgs)
        while idx > 0 and msgs[idx - 1][0] >= before:
            idx -= 1
        msgs = msgs[:idx]
    limit = max(1, min(int(limit or 120), MAX_LIMIT))
    part = msgs[-limit:]
    out = []
    for m in part:
        item = {"ts": m[0], "me": bool(m[1]), "sender": m[2], "kind": m[3],
                "text": m[4], "label": KIND_LABEL.get(m[3], "") if m[3] not in ("text", "other") else "",
                "id": m[5] if len(m) > 5 else ""}
        found = media_file(item["id"]) if m[3] in MEDIA_KINDS else None
        if found:
            item["media"] = found
        out.append(item)
    return {"ok": True,
            "chat": {"id": c["id"], "name": _name(c), "group": c["group"], "n": len(c["msgs"])},
            "messages": out, "has_more": len(msgs) > len(part),
            "first_ts": out[0]["ts"] if out else 0}


def search(q: str, days: int = 30, limit: int = 80) -> dict:
    """Busca texto em todas as conversas (mais recentes primeiro)."""
    ql = (q or "").strip().lower()
    if len(ql) < 2:
        return {"ok": False, "error": "busque com 2 letras ou mais", "hits": []}
    if not _ensure():
        return {"ok": False, "error": "log do WhatsApp indisponível", "hits": []}
    cut = int((time.time() - days * 86400) * 1000) if days and days > 0 else 0
    limit = max(1, min(int(limit or 80), 300))
    hits = []
    now_dt = datetime.now(BRT)
    for c, msgs in _window(cut):
        name = _name(c)
        for m in reversed(msgs):
            if m[0] < cut:
                break
            if ql in (m[4] or "").lower():
                hits.append({"chat_id": c["id"], "chat_name": name, "group": c["group"],
                             "ts": m[0], "me": bool(m[1]), "sender": m[2] or "",
                             "text": _preview(m), "hm": _hm(m[0], now_dt)})
                if len(hits) >= limit:
                    return {"ok": True, "hits": hits, "q": q, "days": days}
        if len(hits) >= limit:
            break
    hits.sort(key=lambda h: h["ts"], reverse=True)
    return {"ok": True, "hits": hits, "q": q, "days": days}


def chat_name(chat_id: str) -> str:
    """Nome resolvido de um chat (usado pelo collector na aba Inbox)."""
    _ensure()
    c = _state["chats"].get(chat_id)
    return _name(c) if c else ""


def status() -> dict:
    _ensure()
    return {"ok": True, "file": WA_FILE, "messages": _state["total"],
            "chats": len(_state["chats"]),
            "size_mb": round((_state["offset"] or 0) / 1048576, 1),
            "indexed_at": _state["built_at"]}


if __name__ == "__main__":  # conferência rápida
    t0 = time.time()
    s = status()
    lst = chats(days=30)
    print("status:", s, "em", round(time.time() - t0, 2), "s")
    for c in lst["chats"][:8]:
        print(f"  {c['hm']:>8}  {'👥' if c['group'] else '  '} {c['name'][:34]:<34} {c['n']:>4}m  {c['last'][:50]}")
    if lst["chats"]:
        cid = lst["chats"][0]["id"]
        th = thread(cid, limit=5)
        print("thread:", th["chat"]["name"], len(th["messages"]), "has_more", th["has_more"])
        for m in th["messages"]:
            print("   ", datetime.fromtimestamp(m["ts"] / 1000, BRT).strftime("%d/%m %H:%M"),
                  "eu" if m["me"] else (m["sender"] or "?"), "|", (m["text"] or m["label"])[:60])
