#!/usr/bin/env python3
"""QG — Posts DJ: o caminho curto pra jogar um post no Feed do site.

Um post é uma pasta em `data/posts/<id>/`:

    post.json   título, data, gêneros, local, links e capa
    media/      flyers/fotos/vídeos, no volume do NAS

Publicar abre um **pull request** em `dj/content/eventos.json` do repo do site
(`anabastos/anabastos.github.io`) — mesmo caminho da aba Eventos, mas sem agenda,
sem duração e sem caderno: flyer, reel, set, line-up.

O registro tem o mesmo shape que o do `events.py` (`title`, `date`, `site`,
`media`, `publish`) de propósito: assim `events.publish_record()` e
`events.build_entry()` são reaproveitados e existe **um** código de PR no app.

Só stdlib.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import time

import events

HERE = os.path.dirname(os.path.abspath(__file__))
POSTS_DIR = os.environ.get("QG_POSTS_DIR") or os.path.join(HERE, "data", "posts")
TRASH_DIR = os.path.join(os.path.dirname(POSTS_DIR), ".trash-posts")

DEFAULT_CONTENT = ["post"]


# ------------------------------------------------------------------ utilidades
def _id_ok(pid: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{3,60}", str(pid or "")))


def _pdir(pid: str) -> str:
    if not _id_ok(pid):
        raise ValueError("id de post inválido")
    return os.path.join(POSTS_DIR, pid)


def _clean_list(value) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[,\n;]", value)
    return [str(v).strip() for v in (value or []) if str(v).strip()]


def _clean_url(value) -> str:
    return str(value or "").strip()


def _save(post: dict) -> dict:
    post["updated_at"] = events._now_iso()
    events._write_json(os.path.join(_pdir(post["id"]), "post.json"), post)
    return post


def _default_site(post: dict) -> dict:
    return {
        "title": post.get("title", ""),
        "date_text": events.data_legivel(post.get("date", "")),
        "local": post.get("local", ""),
        "genero": list(post.get("genero") or []),
        "content": list(post.get("content") or DEFAULT_CONTENT),
        "image": post.get("cover", ""),
        "instagram": post.get("instagram", ""),
        "youtube": post.get("youtube", ""),
        "soundcloud": post.get("soundcloud", ""),
    }


def _view(post: dict) -> dict:
    """Payload pro SPA: o registro + o que o site vai receber (preview)."""
    out = dict(post)
    out["site"] = dict(post.get("site") or _default_site(post))
    out["entry"] = events.build_entry(
        dict(post, media=[]), events._slug(post.get("title", ""), 40), {})
    return out


# --------------------------------------------------------------------- storage
def load(pid: str) -> dict:
    path = os.path.join(_pdir(pid), "post.json")
    if not os.path.isfile(path):
        raise ValueError("post não existe")
    with open(path, encoding="utf-8") as fh:
        post = json.load(fh)
    if not post.get("site"):
        post["site"] = _default_site(post)
    post.setdefault("media", [])
    post.setdefault("publish", {})
    return post


def load_all() -> list[dict]:
    if not os.path.isdir(POSTS_DIR):
        return []
    out = []
    for name in sorted(os.listdir(POSTS_DIR)):
        if name.startswith(".") or not _id_ok(name):
            continue
        try:
            out.append(_view(load(name)))
        except (ValueError, OSError):
            continue
    out.sort(key=lambda p: (str(p.get("date") or ""), str(p.get("created_at") or "")),
             reverse=True)              # mais novo primeiro na lista da aba
    return out


def create(payload: dict) -> dict:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("título é obrigatório")
    iso = events._iso_date(payload.get("date") or events._now_iso()[:10])
    content = _clean_list(payload.get("content")) or list(DEFAULT_CONTENT)

    os.makedirs(POSTS_DIR, exist_ok=True)
    base = f"{iso}-{events._slug(title)}"
    pid, n = base, 2
    while os.path.isdir(os.path.join(POSTS_DIR, pid)):
        pid = f"{base}-{n}"
        n += 1

    post = {
        "id": pid[:60],
        "created_at": events._now_iso(),
        "title": title,
        "date": iso,
        "local": str(payload.get("local") or "").strip(),
        "genero": _clean_list(payload.get("genero")),
        "content": content,
        "instagram": _clean_url(payload.get("instagram")),
        "youtube": _clean_url(payload.get("youtube")),
        "soundcloud": _clean_url(payload.get("soundcloud")),
        "cover": "",
        "media": [],
        "publish": {},
    }
    post["site"] = _default_site(post)
    os.makedirs(os.path.join(_pdir(post["id"]), "media"), exist_ok=True)
    _save(post)
    return _view(post)


def update(pid: str, patch: dict) -> dict:
    post = load(pid)
    if "title" in patch:
        post["title"] = str(patch["title"] or "").strip()
    if "date" in patch:
        post["date"] = events._iso_date(patch["date"])
    if "local" in patch:
        post["local"] = str(patch["local"] or "").strip()
    for key in ("instagram", "youtube", "soundcloud"):
        if key in patch:
            post[key] = _clean_url(patch[key])
    if "genero" in patch:
        post["genero"] = _clean_list(patch["genero"])
    if "content" in patch:
        post["content"] = _clean_list(patch["content"]) or list(DEFAULT_CONTENT)
    if "cover" in patch:
        want = os.path.basename(str(patch["cover"] or ""))
        names = {m["filename"] for m in post.get("media", []) if m.get("kind") == "image"}
        post["cover"] = want if want in names else ""
    if not post["title"]:
        raise ValueError("título é obrigatório")
    post["site"] = _default_site(post)
    _save(post)
    return _view(post)


def delete(pid: str) -> None:
    src = _pdir(pid)
    if not os.path.isdir(src):
        raise ValueError("post não existe")
    os.makedirs(TRASH_DIR, exist_ok=True)
    shutil.move(src, os.path.join(TRASH_DIR, f"{pid}-{int(time.time())}"))


# ----------------------------------------------------------------------- mídia
def media_save(pid: str, filename: str, data_b64: str) -> dict:
    post = load(pid)
    raw = base64.b64decode(str(data_b64 or "").split(",", 1)[-1])
    if not raw:
        raise ValueError("arquivo vazio")
    if len(raw) > events.MAX_MEDIA_BYTES:
        raise ValueError(f"arquivo maior que {events.MAX_MEDIA_BYTES // (1024 * 1024)} MB")

    name = os.path.basename(str(filename or "arquivo"))
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "arquivo"
    if "." not in name:
        ext = mimetypes.guess_extension(mimetypes.guess_type(name)[0] or "") or ".bin"
        name += ext
    mdir = os.path.join(_pdir(pid), "media")
    os.makedirs(mdir, exist_ok=True)
    stem, ext = os.path.splitext(name)
    n = 2
    while os.path.exists(os.path.join(mdir, name)):
        name = f"{stem}-{n}{ext}"
        n += 1
    with open(os.path.join(mdir, name), "wb") as fh:
        fh.write(raw)

    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    kind = ("image" if mime.startswith("image/") else
            "video" if mime.startswith("video/") else
            "audio" if mime.startswith("audio/") else "file")
    item = {"filename": name, "kind": kind, "mime": mime, "size": len(raw),
            "added_at": events._now_iso()}
    post["media"] = [m for m in post.get("media", []) if m.get("filename") != name] + [item]
    if kind == "image" and not post.get("cover"):
        post["cover"] = name
    post["site"] = _default_site(post)
    _save(post)
    return item


def media_path(pid: str, filename: str) -> str:
    name = os.path.basename(str(filename or ""))
    path = os.path.normpath(os.path.join(_pdir(pid), "media", name))
    if not path.startswith(_pdir(pid) + os.sep) or not os.path.isfile(path):
        raise ValueError("arquivo não encontrado")
    return path


def media_delete(pid: str, filename: str) -> dict:
    path = media_path(pid, filename)
    name = os.path.basename(path)
    os.remove(path)
    post = load(pid)
    post["media"] = [m for m in post.get("media", []) if m.get("filename") != name]
    if post.get("cover") == name:
        rest = [m["filename"] for m in post["media"] if m.get("kind") == "image"]
        post["cover"] = rest[0] if rest else ""
    post["site"] = _default_site(post)
    _save(post)
    return _view(post)


# -------------------------------------------------------------------- publicar
def publish(pid: str, cfg_site: dict) -> dict:
    post = load(pid)
    post["publish"] = events.publish_record(post, _pdir(pid), cfg_site, kind="post")
    _save(post)
    return _view(load(pid))


def site_state(cfg_site: dict) -> dict:
    return {"repo": cfg_site.get("site_repo") or "anabastos/anabastos.github.io",
            "branch": cfg_site.get("site_branch") or "master",
            "url": "https://anabastos.me/dj/#eventos",
            "content_tags": list(events.CONTENT_TAGS)}
