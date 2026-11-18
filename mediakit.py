#!/usr/bin/env python3
"""QG — mídia kit da DJ Rambda.

O mídia kit é a **fonte única** das imagens/vídeos que aparecem em
https://anabastos.me/dj/#midia. Ele mora no volume do NAS e o site consome
pela rota pública deste servidor:

    https://app.portellolabs.co/qg/mediakit/manifest.json
    https://app.portellolabs.co/qg/mediakit/file/<id>
    https://app.portellolabs.co/qg/mediakit/thumb/<id>

Estrutura em disco (MEDIAKIT_DIR, padrão /opt/data/mediakit — NAS):

    library.json          índice: um item por arquivo (título, legenda, ordem…)
    logo/                 logotipos (png/svg/jpg)
    fotos/                fotos de festa / retratos
    videos/               vídeos de festa
    bio/                  presskit em documento (docx/pdf)
    thumbs/               miniaturas geradas (webp/jpg) — nunca servidas de fora
    .trash/               itens removidos (recuperáveis à mão)

Regras:
- dedupe por sha256: o mesmo arquivo nunca entra duas vezes, em nenhuma pasta;
- nada de path vindo do cliente: arquivo é sempre `<slug>.<ext>` dentro da pasta
  da categoria; o download público usa o **id**, não o nome;
- só stdlib para o servidor; PIL/ffmpeg são opcionais e viram miniatura quando existem.
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
MEDIAKIT_DIR = os.environ.get("QG_MEDIAKIT_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(HERE)), "mediakit")
MEDIAKIT_DIR = os.path.abspath(MEDIAKIT_DIR)
TRASH_DIR = os.path.join(MEDIAKIT_DIR, ".trash")
LIB_FILE = os.path.join(MEDIAKIT_DIR, "library.json")
THUMBS_DIR = os.path.join(MEDIAKIT_DIR, "thumbs")

BRT = timezone(timedelta(hours=-3))
MAX_UPLOAD_BYTES = 90 * 1024 * 1024        # limite do corpo HTTP do QG
THUMB_MAX = 1400                            # px do lado maior
VIDEO_POSTER_MAX = 1280

CATEGORIAS = {
    "logo": {"label": "Logos", "hint": "marca em fundo claro e escuro, com e sem transparência"},
    "fotos": {"label": "Fotos", "hint": "fotos de festa, retratos e backstage"},
    "videos": {"label": "Vídeos de festas", "hint": "clipes curtos, aftermovies, projeções"},
    "bio": {"label": "Bio & presskit", "hint": "texto de apresentação, rider, documentos"},
}

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v"}
DOC_EXT = {".pdf", ".docx", ".doc", ".txt", ".md", ".rtf"}

_lock = threading.Lock()


# ------------------------------------------------------------------ utilidades
def _now() -> str:
    return datetime.now(BRT).isoformat(timespec="seconds")


def _slug(txt: str, limit: int = 48) -> str:
    raw = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode()
    raw = re.sub(r"[^a-zA-Z0-9]+", "-", raw).strip("-").lower()
    return (raw[:limit] or "arquivo").strip("-")


def _id_ok(item_id: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{2,80}", str(item_id or "")))


def _cat_ok(cat: str) -> bool:
    return cat in CATEGORIAS


def _ext_for(name: str, data: bytes) -> str:
    ext = os.path.splitext(name or "")[1].lower()
    if ext in IMAGE_EXT | VIDEO_EXT | DOC_EXT:
        return ext
    head = data[:16]
    if head.startswith(b"\x89PNG"):
        return ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"GIF8"):
        return ".gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head[4:8] == b"ftyp":
        return ".mp4"
    if head.startswith(b"%PDF"):
        return ".pdf"
    if head.startswith(b"PK\x03\x04"):
        return ".docx"
    if head.lstrip().startswith(b"<svg") or b"<svg" in data[:400]:
        return ".svg"
    return ".bin"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _mime(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".svg":
        return "image/svg+xml"
    return mimetypes.guess_type(path)[0] or "application/octet-stream"


def _dedupe_index(lib: dict) -> dict[str, dict]:
    return {it["sha256"]: it for it in lib.get("items", []) if it.get("sha256")}


# --------------------------------------------------------------------- library
def _ensure_dirs() -> None:
    for cat in CATEGORIAS:
        os.makedirs(os.path.join(MEDIAKIT_DIR, cat), exist_ok=True)
    os.makedirs(THUMBS_DIR, exist_ok=True)
    os.makedirs(TRASH_DIR, exist_ok=True)


def load() -> dict:
    _ensure_dirs()
    try:
        with open(LIB_FILE, encoding="utf-8") as fh:
            lib = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        lib = {}
    lib.setdefault("version", 1)
    lib.setdefault("items", [])
    lib.setdefault("updated", _now())
    return lib


def save(lib: dict) -> None:
    lib["updated"] = _now()
    lib["items"] = sorted(lib["items"], key=lambda i: (i.get("category", ""), i.get("order", 0),
                                                       i.get("added", "")))
    tmp = LIB_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(lib, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, LIB_FILE)


def _next_order(lib: dict, cat: str) -> int:
    orders = [i.get("order", 0) for i in lib["items"] if i.get("category") == cat]
    return (max(orders) + 10) if orders else 10


# ------------------------------------------------------------------ miniaturas
def _pil():
    try:
        from PIL import Image  # noqa: PLC0415
        return Image
    except Exception:  # pragma: no cover - PIL é opcional
        return None


def _ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def _thumb_image(src: str, dest_base: str) -> dict:
    Image = _pil()
    meta = {}
    if Image is None:
        # sem PIL: ffmpeg dá conta de imagem também (webp/jpg), só sem width/height
        ff = _ffmpeg()
        if not ff:
            return meta
        out = dest_base + ".webp"
        try:
            subprocess.run([ff, "-y", "-v", "error", "-i", src, "-frames:v", "1",
                            "-vf", f"scale='min({THUMB_MAX},iw)':-2", "-q:v", "4", out],
                           capture_output=True, timeout=60)
            if os.path.exists(out) and os.path.getsize(out) > 0:
                meta["thumb"] = out
        except Exception as exc:  # noqa: BLE001
            meta["thumb_error"] = str(exc)
        return meta
    try:
        with Image.open(src) as im:
            w, h = im.size
            meta["width"], meta["height"] = w, h
            im = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
            if im.mode == "RGBA":
                bg = Image.new("RGB", im.size, (12, 14, 17))
                bg.paste(im, mask=im.split()[-1])
                im = bg
            im.thumbnail((THUMB_MAX, THUMB_MAX), Image.LANCZOS)
            out = dest_base + ".webp"
            im.save(out, "WEBP", quality=82, method=4)
            meta["thumb"] = out
    except Exception as exc:  # noqa: BLE001
        meta["thumb_error"] = str(exc)
    return meta


def _thumb_video(src: str, dest_base: str) -> dict:
    meta = {}
    ff = _ffmpeg()
    probe = shutil.which("ffprobe")
    if probe:
        try:
            out = subprocess.run(
                [probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                 "stream=width,height:format=duration", "-of", "json", src],
                capture_output=True, text=True, timeout=25)
            info = json.loads(out.stdout or "{}")
            stream = (info.get("streams") or [{}])[0]
            meta["width"], meta["height"] = stream.get("width"), stream.get("height")
            dur = (info.get("format") or {}).get("duration")
            if dur:
                meta["duration_s"] = round(float(dur), 1)
        except Exception:  # noqa: BLE001
            pass
    if not ff:
        return meta
    try:
        out = dest_base + ".jpg"
        subprocess.run(
            [ff, "-y", "-v", "error", "-ss", "1", "-i", src, "-frames:v", "1",
             "-vf", f"scale='min({VIDEO_POSTER_MAX},iw)':-2", "-q:v", "3", out],
            capture_output=True, timeout=60)
        if os.path.exists(out) and os.path.getsize(out) > 0:
            meta["thumb"] = out
        else:
            subprocess.run(
                [ff, "-y", "-v", "error", "-i", src, "-frames:v", "1",
                 "-vf", f"scale='min({VIDEO_POSTER_MAX},iw)':-2", "-q:v", "3", out],
                capture_output=True, timeout=60)
            if os.path.exists(out) and os.path.getsize(out) > 0:
                meta["thumb"] = out
    except Exception as exc:  # noqa: BLE001
        meta["thumb_error"] = str(exc)
    return meta


def _make_thumb(item: dict, src: str) -> dict:
    base = os.path.join(THUMBS_DIR, item["id"])
    ext = os.path.splitext(src)[1].lower()
    if ext in IMAGE_EXT:
        meta = _thumb_image(src, base)
    elif ext in VIDEO_EXT:
        meta = _thumb_video(src, base)
    else:
        meta = {}
    if meta.get("thumb"):
        meta["thumb"] = os.path.relpath(meta["thumb"], MEDIAKIT_DIR)
    return meta


# ------------------------------------------------------------------- operações
def _add_file(lib: dict, cat: str, filename: str, data: bytes, *, origin: str = "",
              title: str = "", overwrite: bool = False) -> dict:
    """Grava um arquivo novo no kit. Devolve {item, duplicate}. Sempre com lock."""
    sha = _sha256(data)
    existing = _dedupe_index(lib).get(sha)
    if existing and not overwrite:
        return {"item": existing, "duplicate": True}

    ext = _ext_for(filename, data)
    stem = _slug(os.path.splitext(os.path.basename(filename or ""))[0]) or _slug(cat)
    item_id = stem
    n = 2
    used = {i["id"] for i in lib["items"]}
    while item_id in used:
        item_id = f"{stem}-{n}"
        n += 1

    rel = os.path.join(cat, item_id + ext)
    abs_path = os.path.join(MEDIAKIT_DIR, rel)
    with open(abs_path + ".part", "wb") as fh:
        fh.write(data)
    os.replace(abs_path + ".part", abs_path)

    item = {
        "id": item_id,
        "category": cat,
        "file": rel.replace(os.sep, "/"),
        "title": (title or os.path.splitext(os.path.basename(filename or ""))[0] or item_id).strip(),
        "caption": "",
        "credit": "",
        "tags": [],
        "site": True,
        "order": _next_order(lib, cat),
        "bytes": len(data),
        "sha256": sha,
        "mime": _mime(abs_path),
        "origin": origin,
        "added": _now(),
    }
    item.update(_make_thumb(item, abs_path))
    lib["items"].append(item)
    return {"item": item, "duplicate": False}


def upload(category: str, filename: str, data_b64: str, *, title: str = "") -> dict:
    if not _cat_ok(category):
        raise ValueError("categoria inválida")
    try:
        data = base64.b64decode(data_b64 or "", validate=False)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("base64 inválido: %s" % exc) from exc
    if not data:
        raise ValueError("arquivo vazio")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("arquivo grande demais (máx. %d MB pela interface)"
                         % (MAX_UPLOAD_BYTES // (1024 * 1024)))
    with _lock:
        lib = load()
        out = _add_file(lib, category, filename, data, title=title, origin="upload")
        if not out["duplicate"]:
            save(lib)
    if out["duplicate"]:
        out["message"] = "%s já está no kit como “%s”" % (filename, out["item"]["title"])
    return out


def scan() -> dict:
    """Varre as pastas do kit e registra arquivos colocados direto no NAS.

    Deduplica por sha256 contra o índice — arquivo repetido é apontado, não duplicado.
    """
    added, duplicates, total = [], [], 0
    with _lock:
        lib = load()
        index = _dedupe_index(lib)
        for cat in CATEGORIAS:
            folder = os.path.join(MEDIAKIT_DIR, cat)
            if not os.path.isdir(folder):
                continue
            for name in sorted(os.listdir(folder)):
                path = os.path.join(folder, name)
                if not os.path.isfile(path) or name.startswith("."):
                    continue
                known = any(i.get("file") == f"{cat}/{name}" for i in lib["items"])
                if known:
                    continue
                total += 1
                size = os.path.getsize(path)
                if size > 400 * 1024 * 1024:
                    # arquivo gigante: registra sem ler tudo em memória de uma vez
                    h = hashlib.sha256()
                    with open(path, "rb") as fh:
                        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                            h.update(chunk)
                    sha = h.hexdigest()
                else:
                    with open(path, "rb") as fh:
                        data = fh.read()
                    sha = _sha256(data)
                if sha in index:
                    duplicates.append({"file": f"{cat}/{name}",
                                       "same_as": index[sha]["id"]})
                    continue
                item = {
                    "id": _slug(os.path.splitext(name)[0]),
                    "category": cat,
                    "file": f"{cat}/{name}",
                    "title": os.path.splitext(name)[0].replace("-", " ").strip(),
                    "caption": "", "credit": "", "tags": [], "site": True,
                    "order": _next_order(lib, cat),
                    "bytes": size, "sha256": sha, "mime": _mime(path),
                    "origin": "scan", "added": _now(),
                }
                base = item["id"]
                n = 2
                used = {i["id"] for i in lib["items"]}
                while item["id"] in used:
                    item["id"] = "%s-%d" % (base, n)
                    n += 1
                item.update(_make_thumb(item, path))
                lib["items"].append(item)
                index[sha] = item
                added.append(item)
        if added:
            save(lib)
    return {"added": added, "duplicates": duplicates, "scanned": total}


def get(item_id: str) -> dict | None:
    for it in load()["items"]:
        if it["id"] == item_id:
            return it
    return None


def abs_path(item: dict) -> str:
    rel = item.get("file") or ""
    path = os.path.abspath(os.path.join(MEDIAKIT_DIR, rel))
    if not path.startswith(MEDIAKIT_DIR + os.sep):
        raise ValueError("caminho inválido")
    return path


def thumb_path(item: dict) -> str | None:
    rel = item.get("thumb")
    if not rel:
        return None
    path = os.path.abspath(os.path.join(MEDIAKIT_DIR, rel))
    if not path.startswith(MEDIAKIT_DIR + os.sep) or not os.path.exists(path):
        return None
    return path


def update(item_id: str, patch: dict) -> dict:
    with _lock:
        lib = load()
        item = next((i for i in lib["items"] if i["id"] == item_id), None)
        if not item:
            raise ValueError("item não encontrado")
        for key in ("title", "caption", "credit"):
            if key in patch:
                item[key] = str(patch[key] or "")[:400]
        if "tags" in patch:
            tags = patch["tags"]
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",")]
            item["tags"] = [str(t).strip()[:40] for t in (tags or []) if str(t).strip()][:12]
        if "site" in patch:
            item["site"] = bool(patch["site"])
        if "order" in patch:
            try:
                item["order"] = int(patch["order"])
            except (TypeError, ValueError):
                pass
        if patch.get("move") in ("up", "down"):
            siblings = sorted([i for i in lib["items"] if i["category"] == item["category"]],
                              key=lambda i: (i.get("order", 0), i.get("added", "")))
            idx = siblings.index(item)
            swap = idx - 1 if patch["move"] == "up" else idx + 1
            if 0 <= swap < len(siblings):
                other = siblings[swap]
                item["order"], other["order"] = other.get("order", 0), item.get("order", 0)
        save(lib)
    return item


def set_site(value: bool, ids=None, category: str = "", only_off: bool = False) -> dict:
    """Liga/desliga o "aparece no site" em lote (items, categoria ou tudo)."""
    with _lock:
        lib = load()
        alvo = set(ids or [])
        changed = 0
        for item in lib["items"]:
            if alvo and item["id"] not in alvo:
                continue
            if category and item.get("category") != category:
                continue
            if only_off and item.get("site", True):
                continue
            if bool(item.get("site", True)) != bool(value):
                item["site"] = bool(value)
                changed += 1
            elif item.get("site") is None:
                item["site"] = bool(value)
        if changed:
            save(lib)
    return {"changed": changed, "site": bool(value)}


def delete(item_id: str) -> dict:
    with _lock:
        lib = load()
        item = next((i for i in lib["items"] if i["id"] == item_id), None)
        if not item:
            raise ValueError("item não encontrado")
        lib["items"] = [i for i in lib["items"] if i["id"] != item_id]
        save(lib)
        src = os.path.join(MEDIAKIT_DIR, item["file"])
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest_dir = os.path.join(TRASH_DIR, stamp)
        os.makedirs(dest_dir, exist_ok=True)
        if os.path.exists(src):
            shutil.move(src, os.path.join(dest_dir, os.path.basename(src)))
        th = thumb_path(item)
        if th and os.path.exists(th):
            shutil.move(th, os.path.join(dest_dir, os.path.basename(th)))
        with open(os.path.join(dest_dir, "item.json"), "w", encoding="utf-8") as fh:
            json.dump(item, fh, ensure_ascii=False, indent=1)
    return {"deleted": item_id, "trash": os.path.relpath(dest_dir, MEDIAKIT_DIR)}


def rethumbs() -> dict:
    lib = load()
    done = 0
    for item in lib["items"]:
        path = abs_path(item)
        if os.path.exists(path):
            item.update(_make_thumb(item, path))
            done += 1
    save(lib)
    return {"regenerated": done}


# ------------------------------------------------------------------ API pública
def list_public() -> dict:
    """Índice agrupado para o app (inclui itens fora do site)."""
    lib = load()
    cats = []
    for key, meta in CATEGORIAS.items():
        items = [i for i in lib["items"] if i.get("category") == key]
        items.sort(key=lambda i: (i.get("order", 0), i.get("added", "")))
        cats.append({
            "key": key, "label": meta["label"], "hint": meta["hint"],
            "count": len(items),
            "bytes": sum(int(i.get("bytes") or 0) for i in items),
            "items": items,
        })
    return {"categories": cats, "updated": lib.get("updated"),
            "dir": MEDIAKIT_DIR,
            "total_bytes": sum(int(i.get("bytes") or 0) for i in lib["items"])}


def manifest(base_url: str) -> dict:
    """Manifesto consumido pelo site (só o que está marcado para publicar)."""
    lib = load()
    base = (base_url or "").rstrip("/")
    out_cats = []
    for key, meta in CATEGORIAS.items():
        items = [i for i in lib["items"] if i.get("category") == key and i.get("site", True)]
        items.sort(key=lambda i: (i.get("order", 0), i.get("added", "")))
        if not items:
            continue
        out = []
        for i in items:
            entry = {
                "id": i["id"],
                "title": i.get("title") or i["id"],
                "caption": i.get("caption") or "",
                "credit": i.get("credit") or "",
                "tags": i.get("tags") or [],
                "kind": ("video" if os.path.splitext(i["file"])[1].lower() in VIDEO_EXT
                         else "doc" if os.path.splitext(i["file"])[1].lower() in DOC_EXT
                         else "image"),
                "mime": i.get("mime"),
                "bytes": i.get("bytes"),
                "width": i.get("width"),
                "height": i.get("height"),
                "duration_s": i.get("duration_s"),
                "url": f"{base}/file/{i['id']}",
            }
            if i.get("thumb"):
                entry["thumb"] = f"{base}/thumb/{i['id']}"
            out.append(entry)
        out_cats.append({"key": key, "label": meta["label"], "items": out})
    return {"version": 1, "updated": lib.get("updated"), "categories": out_cats}
