#!/usr/bin/env python3
"""QG — gerenciamento de eventos.

Um evento é uma pasta em `data/events/<id>/`:

    event.json   dados do evento + parâmetros do post no site
    notes.md     caderno de brainstorm (texto livre, autosave)
    refs.json    referências musicais (Tidal, Spotify, YouTube, SoundCloud…)
    media/       arquivos originais, no volume do NAS (/opt/data)

O evento entra no Google Calendar com hora + duração e, quando ela manda,
vira uma entrada em `dj/content/eventos.json` do site anabastos.me/dj por
**pull request** (nada vai direto pra `master`).

Só stdlib. Nada aqui depende de biblioteca externa.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import auth

HERE = os.path.dirname(os.path.abspath(__file__))
EVENTS_DIR = os.environ.get("QG_EVENTS_DIR") or os.path.join(HERE, "data", "events")
TRASH_DIR = os.path.join(os.path.dirname(EVENTS_DIR), ".trash")

BRT = timezone(timedelta(hours=-3))
MAX_MEDIA_BYTES = 60 * 1024 * 1024          # 60 MB por arquivo
MAX_PUBLISH_BYTES = 20 * 1024 * 1024        # vídeo/áudio grande fica só no NAS
CAL_API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GH_API = "https://api.github.com"
GH_TOKEN_FILE = os.environ.get("QG_GITHUB_TOKEN_FILE", os.path.join(
    os.environ.get("QG_SECRETS_DIR", "/opt/data/secrets"), "github-token"))

MESES = ["", "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
         "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]

# tipos de conteúdo aceitos pelo site (dj/script.js só imprime o texto)
CONTENT_TAGS = ["flyer", "post", "vídeo", "foto", "set recording", "line-up"]

PLATAFORMAS = {
    "tidal.com": "tidal", "listen.tidal.com": "tidal",
    "open.spotify.com": "spotify", "spotify.com": "spotify",
    "youtube.com": "youtube", "youtu.be": "youtube", "music.youtube.com": "youtube",
    "soundcloud.com": "soundcloud",
    "bandcamp.com": "bandcamp",
    "instagram.com": "instagram",
}


# ------------------------------------------------------------------ utilidades
def _slug(txt: str, limit: int = 40) -> str:
    raw = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode()
    raw = re.sub(r"[^a-zA-Z0-9]+", "-", raw).strip("-").lower()
    return (raw[:limit] or "evento").strip("-")


def _id_ok(eid: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{3,60}", str(eid or "")))


def _ev_dir(eid: str) -> str:
    if not _id_ok(eid):
        raise ValueError("id de evento inválido")
    return os.path.join(EVENTS_DIR, eid)


def _now_iso() -> str:
    return datetime.now(BRT).isoformat(timespec="seconds")


def _write_json(path: str, obj) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _iso_date(value: str) -> str:
    """Aceita '2026-11-22' ou '22/11/2026' e devolve ISO; levanta ValueError."""
    value = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError("data inválida (use AAAA-MM-DD)")


def _hm(value: str, default: str = "22:00") -> str:
    value = str(value or "").strip()
    if re.fullmatch(r"[0-2]\d:[0-5]\d", value):
        return value
    return default


def data_legivel(iso: str) -> str:
    """2026-11-22 → '22 de Novembro, 2026' (mesmo formato do site)."""
    try:
        d = datetime.strptime(iso, "%Y-%m-%d")
    except (TypeError, ValueError):
        return str(iso or "")
    return f"{d.day} de {MESES[d.month]}, {d.year}"


def plataforma(url: str) -> str:
    try:
        host = urllib.parse.urlparse(str(url or "").strip()).netloc.lower()
    except ValueError:
        return "link"
    host = host[4:] if host.startswith("www.") else host
    for dom, name in PLATAFORMAS.items():
        if host == dom or host.endswith("." + dom):
            return name
    return "link"


# ----------------------------------------------------------------- armazenamento
def _default_site(ev: dict) -> dict:
    return {
        "title": ev.get("title", ""),
        "date_text": data_legivel(ev.get("date", "")),
        "local": ev.get("local", ""),
        "genero": [],
        "content": [],
        "image": "",
        "instagram": "",
        "youtube": "",
        "soundcloud": "",
    }


def load_all() -> list[dict]:
    out = []
    if not os.path.isdir(EVENTS_DIR):
        return out
    for name in sorted(os.listdir(EVENTS_DIR)):
        path = os.path.join(EVENTS_DIR, name, "event.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                ev = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        out.append(_decorate(ev))
    out.sort(key=lambda e: (e.get("date", ""), e.get("time", "")), reverse=True)
    return out


def load(eid: str) -> dict:
    path = os.path.join(_ev_dir(eid), "event.json")
    with open(path, encoding="utf-8") as fh:
        return _decorate(json.load(fh))


def _decorate(ev: dict) -> dict:
    """Acrescenta caminhos úteis pra UI (não é gravado no disco)."""
    eid = ev.get("id", "")
    d = _ev_dir(eid)
    notes = ""
    npath = os.path.join(d, "notes.md")
    if os.path.isfile(npath):
        try:
            with open(npath, encoding="utf-8") as fh:
                notes = fh.read()
        except OSError:
            notes = ""
    refs = []
    rpath = os.path.join(d, "refs.json")
    if os.path.isfile(rpath):
        try:
            with open(rpath, encoding="utf-8") as fh:
                refs = json.load(fh) or []
        except (OSError, json.JSONDecodeError):
            refs = []
    ev = dict(ev)
    ev["notes"] = notes
    ev["refs"] = refs
    ev.setdefault("media", [])
    ev.setdefault("site", {})
    ev.setdefault("publish", {})
    return ev


def _save(ev: dict) -> None:
    d = _ev_dir(ev["id"])
    os.makedirs(os.path.join(d, "media"), exist_ok=True)
    ev["updated_at"] = _now_iso()
    clean = {k: v for k, v in ev.items() if k not in ("notes", "refs")}
    _write_json(os.path.join(d, "event.json"), clean)


def create(payload: dict) -> dict:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("título é obrigatório")
    iso = _iso_date(payload.get("date"))
    hm = _hm(payload.get("time"))
    try:
        dur = int(payload.get("duration_min") or 120)
    except (TypeError, ValueError):
        dur = 120
    dur = max(15, min(dur, 24 * 60))
    local = str(payload.get("local") or "").strip()

    os.makedirs(EVENTS_DIR, exist_ok=True)
    base = f"{iso}-{_slug(title)}"
    eid = base
    n = 2
    while os.path.isdir(os.path.join(EVENTS_DIR, eid)):
        eid = f"{base}-{n}"
        n += 1

    ev = {
        "id": eid[:60],
        "created_at": _now_iso(),
        "title": title,
        "date": iso,
        "time": hm,
        "duration_min": dur,
        "local": local,
        "calendar": {"status": "pendente", "id": "", "error": ""},
        "media": [],
        "publish": {},
    }
    ev["site"] = _default_site(ev)
    os.makedirs(os.path.join(_ev_dir(ev["id"]), "media"), exist_ok=True)
    _save(ev)

    err = calendar_insert(ev)
    ev = load(ev["id"])
    ev["calendar_warning"] = err
    return ev


def update(eid: str, patch: dict) -> dict:
    ev = load(eid)
    for key in ("title", "local"):
        if key in patch:
            ev[key] = str(patch[key] or "").strip()
    if "date" in patch:
        ev["date"] = _iso_date(patch["date"])
    if "time" in patch:
        ev["time"] = _hm(patch["time"], ev.get("time", "22:00"))
    if "duration_min" in patch:
        try:
            ev["duration_min"] = max(15, min(int(patch["duration_min"]), 24 * 60))
        except (TypeError, ValueError):
            pass
    if isinstance(patch.get("site"), dict):
        site = dict(ev.get("site") or {})
        for key, val in patch["site"].items():
            if key in ("genero", "content"):
                if isinstance(val, str):
                    val = [v.strip() for v in val.split(",") if v.strip()]
                site[key] = [str(v).strip() for v in (val or []) if str(v).strip()]
            elif key in ("title", "date_text", "local", "image", "instagram",
                         "youtube", "soundcloud"):
                site[key] = str(val or "").strip()
        ev["site"] = site
    _save(ev)
    return load(eid)


def delete(eid: str) -> None:
    src = _ev_dir(eid)
    if not os.path.isdir(src):
        raise ValueError("evento não existe")
    os.makedirs(TRASH_DIR, exist_ok=True)
    dst = os.path.join(TRASH_DIR, f"{eid}-{int(time.time())}")
    shutil.move(src, dst)


# ------------------------------------------------------------------ calendário
def calendar_state() -> dict:
    token = auth.access_token()
    return {"connected": bool(token),
            "scope": "calendar.events (escrita)" if token else "",
            "hint": "" if token else "Entre com o Google no QG para o evento cair na agenda."}


def calendar_insert(ev: dict) -> str:
    """Cria o evento no Google Calendar; devolve '' ou a mensagem de erro."""
    token = auth.access_token()
    if not token:
        _set_calendar(ev, "pendente", "", "sem token do Google (entre com o Google no QG)")
        return "evento salvo, mas sem Google conectado — a agenda não recebeu"
    start = datetime.strptime(f"{ev['date']} {ev['time']}", "%Y-%m-%d %H:%M").replace(tzinfo=BRT)
    end = start + timedelta(minutes=int(ev.get("duration_min") or 120))
    body = {
        "summary": ev["title"],
        "location": ev.get("local", ""),
        "description": "Criado no QG · aba Eventos",
        "start": {"dateTime": start.isoformat(), "timeZone": "America/Sao_Paulo"},
        "end": {"dateTime": end.isoformat(), "timeZone": "America/Sao_Paulo"},
    }
    try:
        req = urllib.request.Request(
            CAL_API + "?sendUpdates=none", data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="POST")
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        _set_calendar(ev, "ok", data.get("id", ""), "")
        return ""
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8", "replace")).get("error", {}).get("message", "")
        except Exception:  # noqa: BLE001
            pass
        msg = f"{exc.code} {detail}".strip()
        if exc.code in (401, 403):
            msg = "o token do Google não tem permissão de escrita (reconecte pedindo agenda)"
        _set_calendar(ev, "erro", "", msg)
        return msg
    except Exception as exc:  # noqa: BLE001
        _set_calendar(ev, "erro", "", f"{type(exc).__name__}: {exc}")
        return f"não consegui falar com o Google: {exc}"


def _set_calendar(ev: dict, status: str, cal_id: str, error: str) -> None:
    ev = load(ev["id"]) if os.path.isfile(os.path.join(_ev_dir(ev["id"]), "event.json")) else ev
    ev["calendar"] = {"status": status, "id": cal_id, "error": error}
    _save(ev)


# ---------------------------------------------------------------------- mídia
def media_save(eid: str, filename: str, data_b64: str) -> dict:
    ev = load(eid)
    raw = base64.b64decode(data_b64.split(",", 1)[-1])
    if not raw:
        raise ValueError("arquivo vazio")
    if len(raw) > MAX_MEDIA_BYTES:
        raise ValueError(f"arquivo maior que {MAX_MEDIA_BYTES // (1024 * 1024)} MB")

    name = os.path.basename(str(filename or "arquivo"))
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "arquivo"
    if "." not in name:
        ext = mimetypes.guess_extension(mimetypes.guess_type(name)[0] or "") or ".bin"
        name += ext
    mdir = os.path.join(_ev_dir(eid), "media")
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
            "added_at": _now_iso()}
    media = [m for m in ev.get("media", []) if m.get("filename") != name] + [item]
    ev["media"] = media
    site = dict(ev.get("site") or {})
    if kind == "image" and not site.get("image"):
        site["image"] = name
        ev["site"] = site
    _save(ev)
    return item


def media_path(eid: str, filename: str) -> str:
    name = os.path.basename(str(filename or ""))
    path = os.path.normpath(os.path.join(_ev_dir(eid), "media", name))
    if not path.startswith(_ev_dir(eid) + os.sep) or not os.path.isfile(path):
        raise ValueError("arquivo não encontrado")
    return path


def media_delete(eid: str, filename: str) -> dict:
    path = media_path(eid, filename)
    name = os.path.basename(path)
    os.remove(path)
    ev = load(eid)
    ev["media"] = [m for m in ev.get("media", []) if m.get("filename") != name]
    site = dict(ev.get("site") or {})
    if site.get("image") == name:
        rest = [m["filename"] for m in ev["media"] if m.get("kind") == "image"]
        site["image"] = rest[0] if rest else ""
        ev["site"] = site
    _save(ev)
    return {"ok": True, "media": ev["media"]}


# ----------------------------------------------------------- caderno e refs
def notes_save(eid: str, text: str) -> dict:
    _ev_dir(eid)
    if not os.path.isdir(_ev_dir(eid)):
        raise ValueError("evento não existe")
    path = os.path.join(_ev_dir(eid), "notes.md")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(str(text or ""))
    os.replace(tmp, path)
    return {"ok": True, "saved_at": _now_iso()}


def notes_file(eid: str) -> str:
    return os.path.join(_ev_dir(eid), "notes.md")


def refs_save(eid: str, refs) -> list[dict]:
    d = _ev_dir(eid)
    if not os.path.isdir(d):
        raise ValueError("evento não existe")
    clean = []
    for r in refs or []:
        if not isinstance(r, dict):
            continue
        url = str(r.get("url") or "").strip()
        item = {
            "title": str(r.get("title") or "").strip()[:200],
            "artist": str(r.get("artist") or "").strip()[:120],
            "url": url[:500],
            "note": str(r.get("note") or "").strip()[:500],
            "platform": plataforma(url),
            "added_at": r.get("added_at") or _now_iso(),
        }
        if item["title"] or item["url"]:
            clean.append(item)
    _write_json(os.path.join(d, "refs.json"), clean)
    return clean


# ------------------------------------------------------------------ publicação
def _gh_token() -> str:
    try:
        with open(GH_TOKEN_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        raise RuntimeError(f"token do GitHub indisponível: {exc}") from exc


def _gh(method: str, path: str, payload: dict | None = None) -> dict:
    url = GH_API + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {_gh_token()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "qg-events",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = resp.read().decode("utf-8", "replace")
            return json.loads(body) if body.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8", "replace")).get("message", "")
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"GitHub {exc.code} em {method} {path}: {detail}") from exc


def _gh_file(repo: str, path: str, ref: str) -> dict | None:
    try:
        data = _gh("GET", f"/repos/{repo}/contents/{urllib.parse.quote(path)}?ref={ref}")
    except RuntimeError as exc:
        if "404" in str(exc):
            return None
        raise
    return data


def _gh_put(repo: str, path: str, content: bytes, message: str, branch: str,
            sha: str | None = None) -> dict:
    payload = {"message": message, "branch": branch,
               "content": base64.b64encode(content).decode()}
    if sha:
        payload["sha"] = sha
    return _gh("PUT", f"/repos/{repo}/contents/{urllib.parse.quote(path)}", payload)


def _gh_branch(repo: str, base: str, name: str) -> None:
    try:
        _gh("GET", f"/repos/{repo}/git/ref/heads/{urllib.parse.quote(name)}")
        return
    except RuntimeError as exc:
        if "404" not in str(exc):
            raise
    head = _gh("GET", f"/repos/{repo}/git/ref/heads/{urllib.parse.quote(base)}")
    _gh("POST", f"/repos/{repo}/git/refs",
        {"ref": f"refs/heads/{name}", "sha": head["object"]["sha"]})


def build_entry(rec: dict, slug: str, files: dict[str, str]) -> dict:
    """Monta a entrada de dj/content/eventos.json (mesmo schema do site).

    `genero` e `content` saem sempre como lista: o script do site faz
    `e.content.length` direto e quebra o Feed inteiro quando o campo falta.
    """
    site = dict(rec.get("site") or {})
    entry = {
        "id": rec["id"],
        "title": site.get("title") or rec.get("title", ""),
        "date": site.get("date_text") or data_legivel(rec.get("date", "")),
        "genero": [str(g) for g in (site.get("genero") or []) if g],
        "local": site.get("local") or rec.get("local", ""),
        "content": [str(c) for c in (site.get("content") or []) if c],
    }
    pics = [files[m["filename"]] for m in rec.get("media", [])
            if m.get("kind") == "image" and m.get("filename") in files]
    cover = site.get("image") or ""
    if cover and cover in files:
        entry["image"] = files[cover]
        pics = [files[cover]] + [p for p in pics if p != files[cover]]
    if len(pics) > 1:
        entry["images"] = pics          # o site dá prioridade pra images[]
    video = next((m["filename"] for m in rec.get("media", [])
                  if m.get("kind") == "video" and m["filename"] in files), "")
    if video:
        entry["video"] = files[video]
    for key in ("instagram", "youtube", "soundcloud"):
        if site.get(key):
            entry[key] = site[key]
    return {k: v for k, v in entry.items()
            if k in ("genero", "content") or v not in ("", [], None)}


def publish(eid: str, cfg_site: dict) -> dict:
    """Cria/atualiza um PR com a mídia + a entrada nova em eventos.json."""
    ev = load(eid)
    ev["publish"] = publish_record(ev, _ev_dir(eid), cfg_site, kind="evento")
    _save(ev)
    return load(eid)


def publish_record(rec: dict, rec_dir: str, cfg_site: dict, kind: str = "evento") -> dict:
    """Publica um registro (evento ou post do site) num PR; devolve o `publish`."""
    repo = cfg_site.get("site_repo") or "anabastos/anabastos.github.io"
    base = cfg_site.get("site_branch") or "master"
    json_path = cfg_site.get("site_json") or "dj/content/eventos.json"
    assets_dir = cfg_site.get("site_assets") or "dj/assets/eventos"

    site = dict(rec.get("site") or {})
    title = (site.get("title") or rec.get("title") or "").strip()
    if not title:
        raise ValueError("dá um título pro post antes de publicar")
    pub = dict(rec.get("publish") or {})
    # o slug da pasta trava no primeiro publish: renomear o post depois não pode
    # espalhar a mídia num diretório novo (arquivo duplicado no PR)
    slug = pub.get("slug") or _slug(title)
    pub["slug"] = slug
    branch = pub.get("branch") or f"{kind}/{slug}-{str(rec.get('date', '')).replace('-', '')}"
    _gh_branch(repo, base, branch)

    # mídia: imagens sempre; vídeo/áudio só se couber no GitHub (20 MB)
    files: dict[str, str] = {}
    skipped: list[str] = []
    for item in rec.get("media", []):
        fname = item.get("filename", "")
        src = os.path.join(rec_dir, "media", fname)
        if not os.path.isfile(src):
            continue
        if item.get("kind") not in ("image", "video", "audio"):
            continue
        if os.path.getsize(src) > MAX_PUBLISH_BYTES:
            skipped.append(fname)
            continue
        target = f"{assets_dir}/{slug}/{fname}"
        with open(src, "rb") as fh:
            content = fh.read()
        existing = _gh_file(repo, target, branch) or {}
        _gh_put(repo, target, content, f"{kind} {slug}: {fname}", branch, existing.get("sha"))
        files[fname] = f"assets/eventos/{slug}/{fname}"

    entry = build_entry(rec, slug, files)

    current = _gh_file(repo, json_path, branch)
    if current:
        data = json.loads(base64.b64decode(current["content"]).decode("utf-8"))
        sha = current["sha"]
    else:
        data, sha = [], None
    idx = next((i for i, e in enumerate(data) if isinstance(e, dict) and e.get("id") == rec["id"]), None)
    if idx is None:
        data.append(entry)          # o site faz reverse(): o mais novo aparece primeiro
        action = "adicionado"
    else:
        data[idx] = entry
        action = "atualizado"
    body = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    _gh_put(repo, json_path, body.encode(), f"{kind} {slug}: {action} no site", branch, sha)

    if not pub.get("pr"):
        label = "Evento" if kind == "evento" else "Post"
        pr = _gh("POST", f"/repos/{repo}/pulls", {
            "title": f"{label}: {title}",
            "head": branch,
            "base": base,
            "body": (f"Entrada nova em `eventos.json` criada pelo QG · aba "
                     f"{'Eventos' if kind == 'evento' else 'Posts DJ'}.\n\n"
                     f"- {entry.get('date', '')}\n- local: {entry.get('local', '—')}\n"
                     f"- gêneros: {', '.join(entry.get('genero') or []) or '—'}\n"
                     f"- conteúdo: {', '.join(entry.get('content') or []) or '—'}\n"
                     f"- mídia enviada: {len(files)} arquivo(s)"
                     + (f"\n- fora do PR (>20 MB, só no NAS): {', '.join(skipped)}" if skipped else "")),
        })
        pub["pr"] = pr.get("html_url", "")
        pub["number"] = pr.get("number")

    pub.update({"branch": branch, "slug": slug, "repo": repo, "published_at": _now_iso(),
                "entry": entry, "files": len(files), "skipped": skipped,
                "action": action})
    return pub
