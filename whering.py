"""Aba Guarda-roupa — o Whering da Ana dentro do QG.

Duas metades:

1. **Leitura** — espelho local gerado por `/opt/data/scripts/whering_sync.py`,
   em `/opt/data/wardrobe/<user>` (`pieces.json`, `summary.json`, `img/`).
   Nada aqui inventa dado: se o sync não rodou, a aba mostra o que existe.
2. **Escrita** — a API privada da Whering (`api.whering.co.uk/app/v1`) exige
   token do Firebase da conta dela. O login é por **Google**: o QG roda o OAuth
   dele, troca o `id_token` do Google por um token do Firebase
   (`accounts:signInWithIdp`) e guarda só o `refreshToken` — a senha da Whering
   nunca passa por aqui.

O `uid` da conta é conferido no login: token de outra conta não entra (senão a
aba apagaria peça do perfil errado).
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DIR = os.environ.get("QG_WARDROBE_DIR", "/opt/data/wardrobe/anapbastos")
TOKEN_FILE = os.environ.get("QG_WHERING_TOKEN", "/opt/data/secrets/whering-token.json")
SYNC_SCRIPT = os.environ.get("QG_WHERING_SYNC", "/opt/data/scripts/whering_sync.py")

USERNAME = "anapbastos"
UID = "PCOvgx9CW3ffWdEYmBsXfMZzZpC2"
API = "https://api.whering.co.uk/app/v1"

# Chave pública do projeto Firebase "whering" (vai no JS do site deles).
DEFAULT_FB_KEY = "AIzaSyB-q8zrBPXb75HgvzD5brgH84Qj0TvvMsg"
FB_KEY = os.environ.get("QG_WHERING_FB_KEY") or DEFAULT_FB_KEY
IDP_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithIdp"
UPLOAD_URL = "https://firebasestorage.googleapis.com/v0/b/whering.appspot.com/o"
DOWNLOAD_BASE = "https://storage.googleapis.com/download/storage/v1/b/whering.appspot.com/o/"
MAX_IMAGE_BYTES = 14 * 1024 * 1024
REFRESH_URL = "https://securetoken.googleapis.com/v1/token"

CACHE_DIR = os.path.join(DIR, "cache")
IMG_DIR = os.path.join(DIR, "img")

_pieces_cache: dict = {"mtime": 0.0, "items": []}
_fb_cache: dict = {"id_token": "", "exp": 0.0}


# --------------------------------------------------------------------- leitura
def _load_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)
    os.replace(tmp, path)


def pieces_path() -> str:
    return os.path.join(DIR, "pieces.json")


def pieces() -> list:
    """Peças do espelho local (recarrega quando o sync reescreve o arquivo)."""
    path = pieces_path()
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return []
    if mtime != _pieces_cache["mtime"]:
        raw = _load_json(path, [])
        items = []
        for p in raw if isinstance(raw, list) else []:
            items.append({
                "id": p.get("id", ""),
                "categoria": p.get("categoria", ""),
                "grupo": p.get("categoria_whering", ""),
                "subcategoria": p.get("subcategoria_whering", ""),
                "cores": [{"nome": c.get("nome", ""), "hex": c.get("hex", "")}
                          for c in (p.get("cores") or [])],
                "tags": [t for t in (p.get("tags") or []) if isinstance(t, str)],
                "marca": p.get("marca", ""),
                "tecido": p.get("tecido") or [],
                "ocasiao": p.get("ocasiao", ""),
                "vezes_usado": p.get("vezes_usado") or 0,
                "favorito": bool(p.get("favorito")),
                "arquivado": bool(p.get("arquivado")),
                "adicionado": p.get("adicionado") or 0,
                "comentarios": p.get("comentarios", ""),
            })
        _pieces_cache.update({"mtime": mtime, "items": items})
    return _pieces_cache["items"]


def summary() -> dict:
    return _load_json(os.path.join(DIR, "summary.json"), {})


def meta() -> dict:
    """Contagens pras barras de filtro (sai do próprio espelho, não do summary)."""
    itens = pieces()
    cat: dict[str, int] = {}
    cores: dict[str, dict] = {}
    for p in itens:
        cat[p["categoria"]] = cat.get(p["categoria"], 0) + 1
        for c in p["cores"]:
            nome = c["nome"]
            if not nome or nome.lower() in ("multicolor", "multicolour"):
                continue
            slot = cores.setdefault(nome, {"nome": nome, "hex": c["hex"], "count": 0})
            slot["count"] += 1
            if not slot["hex"]:
                slot["hex"] = c["hex"]
    return {
        "categorias": sorted(
            [{"nome": k, "count": v} for k, v in cat.items()],
            key=lambda x: (-x["count"], x["nome"])),
        "cores": sorted(cores.values(), key=lambda x: (-x["count"], x["nome"])),
        "total": len(itens),
        "atualizado": time.strftime("%Y-%m-%dT%H:%M:%S",
                                    time.localtime(max([0.0] + [
                                        os.path.getmtime(pieces_path())]))),
    }


def image_bytes(pid: str) -> tuple[bytes, str] | None:
    """Imagem da peça: PNG local do sync ou baixa da Whering e guarda no cache."""
    if not pid or not all(c.isalnum() or c in "-_" for c in pid):
        return None
    os.makedirs(CACHE_DIR, exist_ok=True)
    for cand in (os.path.join(IMG_DIR, pid + ".png"),
                 os.path.join(IMG_DIR, pid + ".jpg"),
                 os.path.join(CACHE_DIR, pid + ".png"),
                 os.path.join(CACHE_DIR, pid + ".jpg")):
        if os.path.isfile(cand):
            with open(cand, "rb") as fh:
                return fh.read(), ("image/png" if cand.endswith(".png") else "image/jpeg")
    url = ""
    for p in _load_json(pieces_path(), []):
        if isinstance(p, dict) and p.get("id") == pid:
            url = p.get("imagem") or p.get("imagem_sem_fundo") or ""
            break
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (qg)"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
            ctype = resp.headers.get("Content-Type") or "image/jpeg"
    except Exception:  # noqa: BLE001
        return None
    ext = ".png" if "png" in ctype else ".jpg"
    try:
        with open(os.path.join(CACHE_DIR, pid + ext), "wb") as fh:
            fh.write(data)
    except OSError:
        pass
    return data, ctype if ctype.startswith("image/") else "image/jpeg"


def thumb_bytes(pid: str, width: int = 360) -> tuple[bytes, str] | None:
    """Miniatura webp pro grid (as PNGs sem fundo têm até 1,4 MB cada)."""
    if not pid or not all(c.isalnum() or c in "-_" for c in pid):
        return None
    thumb_path = os.path.join(CACHE_DIR, "thumbs", pid + ".webp")
    if os.path.isfile(thumb_path):
        with open(thumb_path, "rb") as fh:
            return fh.read(), "image/webp"
    src = image_bytes(pid)
    if not src:
        return None
    data, _ctype = src
    try:
        import io

        from PIL import Image  # type: ignore

        img = Image.open(io.BytesIO(data))
        img.thumbnail((width, width * 2), Image.LANCZOS)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        buf = io.BytesIO()
        img.save(buf, "WEBP", quality=82, method=4)
        out = buf.getvalue()
        os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
        with open(thumb_path, "wb") as fh:
            fh.write(out)
        return out, "image/webp"
    except Exception:  # noqa: BLE001
        return data, "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"


# ---------------------------------------------------------------------- login
def _secret(path: str) -> dict:
    return _load_json(path, {})


def _save_secret(obj: dict) -> None:
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    tmp = TOKEN_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    os.replace(tmp, TOKEN_FILE)
    os.chmod(TOKEN_FILE, 0o600)


def login_state() -> dict:
    tok = _secret(TOKEN_FILE)
    return {
        "connected": bool(tok.get("refresh_token")),
        "email": tok.get("email", ""),
        "uid_ok": tok.get("uid", "") == UID,
        "saved_at": tok.get("saved_at", 0),
    }


def connect_session(refresh_token: str) -> dict:
    """Recebe o refreshToken que o navegador obteve do Firebase e valida a conta.

    A senha da Whering nunca passa por aqui: o login (email+senha) é feito no
    navegador direto no `identitytoolkit` do Google, e só o refreshToken chega.
    Antes de gravar, o token é trocado por um id_token e o `user_id` devolvido tem
    que ser o da Ana — senão a aba apagaria peça do perfil errado.
    """
    if not refresh_token or len(refresh_token) < 20:
        raise ValueError("refresh token vazio")
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }).encode()
    req = urllib.request.Request(REFRESH_URL + "?key=" + FB_KEY, data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            msg = json.loads(detail)["error"]["message"]
        except Exception:  # noqa: BLE001
            msg = detail[:160]
        raise RuntimeError(f"o Firebase recusou esse login: {msg}") from exc

    uid = data.get("user_id", "")
    if uid != UID:
        raise RuntimeError(
            "essa conta não é a do Whering da Ana (uid diferente) — "
            f"recebi {uid or 'nada'}, esperava {UID}")
    _save_secret({
        "refresh_token": refresh_token,
        "email": data.get("email", ""),
        "uid": uid,
        "saved_at": int(time.time()),
    })
    _fb_cache.update({"id_token": data.get("id_token", ""),
                      "exp": time.time() + int(data.get("expires_in", 3600)) - 120})
    return {"email": data.get("email", ""), "uid": uid}


def disconnect() -> None:
    try:
        os.remove(TOKEN_FILE)
    except OSError:
        pass
    _fb_cache.update({"id_token": "", "exp": 0.0})


def id_token() -> str:
    """Token do Firebase (1 h) pro Authorization das chamadas de escrita."""
    tok = _secret(TOKEN_FILE)
    if not tok.get("refresh_token"):
        raise PermissionError("conta do Whering não conectada (aba Guarda-roupa → conectar)")
    if _fb_cache["id_token"] and time.time() < _fb_cache["exp"]:
        return _fb_cache["id_token"]
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": tok["refresh_token"],
    }).encode()
    req = urllib.request.Request(REFRESH_URL + "?key=" + FB_KEY, data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"sessão da Whering expirou ({detail[:160]}) — conecte de novo") from exc
    _fb_cache.update({"id_token": data.get("id_token", ""),
                      "exp": time.time() + int(data.get("expires_in", 3600)) - 120})
    return _fb_cache["id_token"]


def api(method: str, path: str, body: dict | None = None) -> dict:
    """Chamada autenticada na API da Whering."""
    token = id_token()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (qg)",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else {"ok": True, "status": resp.status}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"Whering {method} {path} → HTTP {exc.code}: {raw[:300]}") from exc


# --------------------------------------------------------------------- escrita
def _drop_local(pid: str) -> None:
    for name in ("pieces.json", "pieces_raw.json"):
        path = os.path.join(DIR, name)
        items = _load_json(path, [])
        if not isinstance(items, list):
            continue
        kept = [p for p in items if not (isinstance(p, dict) and p.get("id") == pid)]
        if len(kept) != len(items):
            _write_json(path, kept)
    for cand in (os.path.join(IMG_DIR, pid + ".png"), os.path.join(IMG_DIR, pid + ".jpg"),
                 os.path.join(CACHE_DIR, pid + ".png"), os.path.join(CACHE_DIR, pid + ".jpg")):
        try:
            os.remove(cand)
        except OSError:
            pass
    _pieces_cache["mtime"] = 0.0


def delete_piece(pid: str) -> dict:
    if not pid or not all(c.isalnum() or c in "-_" for c in pid):
        raise ValueError("id de peça inválido")
    out = api("DELETE", "/piece/" + pid)
    _drop_local(pid)
    return {"deleted": pid, "whering": out}


CAMPO_EXTRA = ("brand", "price", "comments", "piece_occasion", "piece_style",
               "size", "season", "occasions")


def _image_magic(data: bytes) -> tuple[str, str]:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png", "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    raise ValueError("a foto precisa ser PNG, JPG ou WEBP")


def _upload_image(data: bytes) -> str:
    """Sobe a foto pro Firebase Storage da Whering (mesmo bucket que o app usa)."""
    ext, ctype = _image_magic(data)
    name = "piece_images/qg-%s%s" % (uuid.uuid4().hex[:12], ext)
    req = urllib.request.Request(UPLOAD_URL + "?name=" + urllib.parse.quote(name, safe=""),
                                 data=data, method="POST", headers={
                                     "Authorization": "Bearer " + id_token(),
                                     "Content-Type": ctype,
                                 })
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            json.loads(resp.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"upload da foto falhou (HTTP {exc.code}): "
                           f"{exc.read().decode('utf-8', 'replace')[:200]}") from exc
    return DOWNLOAD_BASE + urllib.parse.quote(name, safe="") + "?alt=media"


def create_piece(image_b64: str, filename: str = "", fields: dict | None = None) -> dict:
    """Cria a peça: sobe a foto, POST /piece com a imagem e PATCH nos extras.

    O Whering tira o fundo e classifica sozinho (tax, cores, atributos, ocasião) —
    o corpo do POST é só `image_url`; o resto vai por PATCH logo depois. Testado
    em 18/11 com peça de verdade criada e apagada na sequência.
    """
    if not image_b64:
        raise ValueError("manda a foto da peça")
    if "," in image_b64 and image_b64.strip().startswith("data:"):
        image_b64 = image_b64.split(",", 1)[1]
    try:
        data = base64.b64decode(image_b64, validate=False)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("foto em base64 inválida") from exc
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("foto grande demais (máx. 14 MB)")
    url = _upload_image(data)
    peca = api("POST", "/piece", {"image_url": url})

    extras = {}
    for k, v in (fields or {}).items():
        if k in CAMPO_EXTRA and v not in (None, "", []):
            if k == "price":
                try:
                    v = float(str(v).replace(",", "."))
                except ValueError:
                    continue
            extras[k] = v
    if extras:
        try:
            peca = api("PATCH", "/piece/" + peca["id"], extras)
        except RuntimeError:
            pass        # a peça existe; os extras são opcionais
    return {"id": peca.get("id", ""), "image_url": peca.get("image_url", url),
            "extras": extras, "filename": filename}


def sync_soon(delay: int = 20) -> None:
    """Roda o sync em segundo plano — o Whering tira o fundo/classifica em ~15 s."""
    def run() -> None:
        time.sleep(delay)
        try:
            sync()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, daemon=True).start()


# ------------------------------------------------------------------------ sync
def sync(timeout: int = 180) -> dict:
    """Roda o whering_sync.py e devolve o que ele imprimiu."""
    if not os.path.isfile(SYNC_SCRIPT):
        raise RuntimeError(f"script de sync não existe: {SYNC_SCRIPT}")
    py = "/opt/hermes/.venv/bin/python"
    if not os.path.isfile(py):
        py = "python3"
    try:
        proc = subprocess.run([py, SYNC_SCRIPT, USERNAME], capture_output=True,
                              text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("sync demorou demais (>3 min) — tente de novo") from exc
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "sync falhou")[-400:])
    _pieces_cache["mtime"] = 0.0
    return {"ok": True, "log": (proc.stdout or "").strip()[-400:], "total": len(pieces())}


def payload() -> dict:
    return {"ok": True, "user": USERNAME, "uid": UID, "auth": login_state(),
            "fb_key": FB_KEY, "login_email": (summary() or {}).get("email", ""),
            "pieces": pieces(), **meta()}
