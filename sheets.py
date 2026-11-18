#!/usr/bin/env python3
"""QG — tabs de violão, sheets de teclado, cifras de ukulele.

Um lugar só: cada item é um **link** ou um **PDF** guardado no NAS, com tags.

    data/sheets/index.json   { "tags": {...}, "entries": [...] }
    data/sheets/pdfs/<id>.pdf

Tags vivem em três categorias:

    instrumento   violão · teclado · ukulele      (dá pra criar mais)
    dificuldade   fácil · médio · difícil          (dá pra criar mais)
    outras        livre

O filtro combina **OU dentro da categoria** e **E entre categorias**:
(violão OU ukulele) E (fácil) — que é como se pensa ao procurar.

Só stdlib.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import unicodedata
import urllib.parse
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SHEETS_DIR = os.environ.get("QG_SHEETS_DIR") or os.path.join(HERE, "data", "sheets")
INDEX = os.path.join(SHEETS_DIR, "index.json")
PDFS = os.path.join(SHEETS_DIR, "pdfs")
MAX_PDF_BYTES = 60 * 1024 * 1024
BRT = timezone(timedelta(hours=-3))

CATEGORIAS = ["instrumento", "dificuldade", "outras"]
TAGS_PADRAO = {
    "instrumento": ["violão", "teclado", "ukulele"],
    "dificuldade": ["fácil", "médio", "difícil"],
    "outras": [],
}


# ------------------------------------------------------------------ utilidades
def _now() -> str:
    return datetime.now(BRT).isoformat(timespec="seconds")


def _slug(txt: str, limit: int = 40) -> str:
    raw = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode()
    raw = re.sub(r"[^a-zA-Z0-9]+", "-", raw).strip("-").lower()
    return (raw[:limit] or "item").strip("-")


def _key(tag: str) -> str:
    """Chave de comparação de tag: sem acento, minúscula."""
    return unicodedata.normalize("NFKD", str(tag or "")).strip().lower()


def _clean_tag(tag: str) -> str:
    tag = re.sub(r"\s+", " ", str(tag or "")).strip()
    return tag[:40]


def _load() -> dict:
    try:
        with open(INDEX, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        data = {}
    tags = data.get("tags") if isinstance(data.get("tags"), dict) else {}
    for cat, defaults in TAGS_PADRAO.items():
        tags.setdefault(cat, list(defaults))
    data["tags"] = {cat: tags.get(cat, []) for cat in CATEGORIAS}
    data["entries"] = data.get("entries") if isinstance(data.get("entries"), list) else []
    return data


def _save(data: dict) -> None:
    os.makedirs(SHEETS_DIR, exist_ok=True)
    os.makedirs(PDFS, exist_ok=True)
    tmp = INDEX + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, INDEX)


# ----------------------------------------------------------------------- tags
def tag_category(data: dict, tag: str) -> str:
    k = _key(tag)
    for cat in CATEGORIAS:
        if any(_key(t) == k for t in data["tags"].get(cat, [])):
            return cat
    return "outras"


def add_tag(categoria: str, tag: str) -> dict:
    tag = _clean_tag(tag)
    if not tag:
        raise ValueError("tag vazia")
    categoria = categoria if categoria in CATEGORIAS else "outras"
    data = _load()
    existing = {_key(t) for t in data["tags"][categoria]}
    if _key(tag) not in existing:
        data["tags"][categoria].append(tag)
        _save(data)
    return {"tags": data["tags"], "tag": tag, "categoria": categoria}


def remove_tag(tag: str) -> dict:
    data = _load()
    k = _key(tag)
    for cat in CATEGORIAS:
        data["tags"][cat] = [t for t in data["tags"][cat] if _key(t) != k]
    for ev in data["entries"]:
        ev["tags"] = [t for t in ev.get("tags", []) if _key(t) != k]
    _save(data)
    return {"tags": data["tags"]}


# ---------------------------------------------------------------------- itens
def _url_ok(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _id_ok(eid: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{3,60}", str(eid or "")))


def list_all() -> dict:
    data = _load()
    entries = sorted(data["entries"], key=lambda e: (_key(e.get("artist", "")),
                                                    _key(e.get("title", ""))))
    return {"entries": entries, "tags": data["tags"], "categorias": CATEGORIAS}


def create(payload: dict) -> dict:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("título é obrigatório")
    url = str(payload.get("url") or "").strip()
    pdf_b64 = payload.get("data") or ""
    if not url and not pdf_b64:
        raise ValueError("manda um link ou anexa um PDF")
    if url and not _url_ok(url):
        raise ValueError("link inválido (precisa começar com http:// ou https://)")

    data = _load()
    base = f"{_slug(payload.get('artist') or title)}-{_slug(title, 24)}".strip("-")
    eid = base
    n = 2
    taken = {e.get("id") for e in data["entries"]}
    while eid in taken:
        eid = f"{base}-{n}"
        n += 1

    entry = {
        "id": eid[:60],
        "title": title,
        "artist": str(payload.get("artist") or "").strip()[:120],
        "url": url,
        "kind": "pdf" if pdf_b64 else "link",
        "file": "",
        "note": str(payload.get("note") or "").strip()[:500],
        "tags": [],
        "added_at": _now(),
    }
    entry["tags"] = _normalize_tags(data, payload.get("tags") or [])
    if pdf_b64:
        entry["file"] = _save_pdf(entry["id"], payload.get("filename") or f"{entry['id']}.pdf", pdf_b64)
    data["entries"].append(entry)
    _save(data)
    return entry


def _normalize_tags(data: dict, tags) -> list[str]:
    out: list[str] = []
    for raw in tags or []:
        tag = _clean_tag(raw)
        if not tag:
            continue
        cat = tag_category(data, tag)
        if cat == "outras" and _key(tag) not in {_key(t) for t in data["tags"]["outras"]}:
            # tag nova criada na hora: registra pra aparecer na barra de filtros
            data["tags"]["outras"].append(tag)
        if _key(tag) not in {_key(t) for t in out}:
            out.append(tag)
    return out


def _save_pdf(eid: str, filename: str, data_b64: str) -> str:
    raw = base64.b64decode(str(data_b64).split(",", 1)[-1])
    if not raw:
        raise ValueError("PDF vazio")
    if len(raw) > MAX_PDF_BYTES:
        raise ValueError(f"PDF maior que {MAX_PDF_BYTES // (1024 * 1024)} MB")
    if not raw.startswith(b"%PDF"):
        raise ValueError("o arquivo não parece um PDF")
    os.makedirs(PDFS, exist_ok=True)
    name = f"{eid}.pdf"
    with open(os.path.join(PDFS, name), "wb") as fh:
        fh.write(raw)
    return name


def update(eid: str, patch: dict) -> dict:
    data = _load()
    for entry in data["entries"]:
        if entry.get("id") != eid:
            continue
        if "title" in patch:
            entry["title"] = str(patch["title"] or "").strip() or entry["title"]
        if "artist" in patch:
            entry["artist"] = str(patch["artist"] or "").strip()[:120]
        if "url" in patch:
            url = str(patch["url"] or "").strip()
            if url and not _url_ok(url):
                raise ValueError("link inválido")
            entry["url"] = url
        if "note" in patch:
            entry["note"] = str(patch["note"] or "").strip()[:500]
        if "tags" in patch:
            entry["tags"] = _normalize_tags(data, patch["tags"])
        if patch.get("data"):
            entry["file"] = _save_pdf(eid, patch.get("filename") or f"{eid}.pdf", patch["data"])
            entry["kind"] = "pdf"
        if not entry.get("url") and not entry.get("file"):
            raise ValueError("o item ficaria sem link e sem PDF")
        _save(data)
        return entry
    raise ValueError("item não encontrado")


def delete(eid: str) -> None:
    data = _load()
    before = len(data["entries"])
    data["entries"] = [e for e in data["entries"] if e.get("id") != eid]
    if len(data["entries"]) == before:
        raise ValueError("item não encontrado")
    _save(data)
    path = os.path.join(PDFS, f"{eid}.pdf")
    if os.path.isfile(path):
        os.remove(path)


def pdf_path(eid: str) -> str:
    if not _id_ok(eid):
        raise ValueError("id inválido")
    path = os.path.normpath(os.path.join(PDFS, f"{eid}.pdf"))
    if not path.startswith(PDFS + os.sep) or not os.path.isfile(path):
        raise ValueError("PDF não encontrado")
    return path
