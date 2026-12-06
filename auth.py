#!/usr/bin/env python3
"""QG — autenticação e token do Google.

- Login: OAuth 2.0 authorization code (server-side), aberto só para os e-mails
  da allowlist (`allowed_emails` no qg.config.json).
- O mesmo consentimento pede `calendar.readonly`, então o token que o QG guarda
  em /opt/data/secrets/qg-google-token.json também serve para a agenda.
- Sessão: cookie assinado (HMAC-SHA256), HttpOnly, Secure, SameSite=Lax.
- Chave de acesso avulsa (`qg-access-token`) existe só como plano B enquanto o
  cliente OAuth não estiver configurado no Google Cloud.

Nada aqui depende de biblioteca externa.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets as pysecrets
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("QG_CONFIG", os.path.join(HERE, "qg.config.json"))
SECRETS_DIR = os.environ.get("QG_SECRETS_DIR", "/opt/data/secrets")
TOKEN_STORE = os.path.join(SECRETS_DIR, "qg-google-token.json")
HERMES_TOKEN = os.environ.get("QG_HERMES_TOKEN", "/opt/data/google_token.json")
SESSION_SECRET_FILE = os.path.join(SECRETS_DIR, "qg-session-secret")
ACCESS_KEY_FILE = os.path.join(SECRETS_DIR, "qg-access-token")
CLIENT_SECRET_FILE = os.path.join(SECRETS_DIR, "qg-google-client-secret")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
# Leitura + escrita de eventos (mínimo necessário: agenda do app + aba Eventos).
# A tela de consentimento do projeto já tem esses dois escopos.
SCOPES = ("openid email profile "
          "https://www.googleapis.com/auth/calendar.readonly "
          "https://www.googleapis.com/auth/calendar.events "
          "https://www.googleapis.com/auth/drive.readonly")


# --------------------------------------------------------------------- config
def load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg.setdefault("allowed_emails", [])
    cfg.setdefault("base_path", "/qg")
    cfg.setdefault("port", 8792)
    cfg.setdefault("session_days", 30)
    cfg.setdefault("public_url", "https://app.portellolabs.co/qg")
    return cfg


def base_path(cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    bp = cfg.get("base_path") or ""
    return "" if bp == "/" else bp.rstrip("/")


# -------------------------------------------------------------------- secrets
def _read_secret(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except FileNotFoundError:
        return None


def _ensure_secret(path: str, nbytes: int = 32, mode: int = 0o600) -> str:
    val = _read_secret(path)
    if val:
        return val
    os.makedirs(os.path.dirname(path), exist_ok=True)
    val = pysecrets.token_urlsafe(nbytes)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(val + "\n")
    return val


def session_secret() -> bytes:
    return _ensure_secret(SESSION_SECRET_FILE).encode()


def access_key() -> str | None:
    return _read_secret(ACCESS_KEY_FILE)


def ensure_access_key() -> str:
    return _ensure_secret(ACCESS_KEY_FILE, 24)


# ------------------------------------------------------------------- client
def google_client() -> tuple[str, str] | None:
    """(client_id, client_secret) do cliente OAuth "Web application"."""
    cfg = load_config()
    client_id = (cfg.get("google_client_id") or "").strip()
    secret = _read_secret(CLIENT_SECRET_FILE) or (cfg.get("google_client_secret") or "").strip()
    if client_id and secret:
        return client_id, secret
    return None


def redirect_uri(cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    return (cfg.get("public_url") or "").rstrip("/") + "/auth/callback"


# ------------------------------------------------------------------- sessão
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(txt: str) -> bytes:
    return base64.urlsafe_b64decode(txt + "=" * (-len(txt) % 4))


def make_session(email: str, days: int | None = None) -> str:
    days = days or int(load_config().get("session_days", 30))
    payload = json.dumps({"e": email, "exp": int(time.time()) + days * 86400}).encode()
    body = _b64e(payload)
    sig = hmac.new(session_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def read_session(cookie: str | None) -> str | None:
    """Devolve o e-mail da sessão se o cookie for válido e não expirado."""
    if not cookie or "." not in cookie:
        return None
    body, _, sig = cookie.rpartition(".")
    expect = hmac.new(session_secret(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expect):
        return None
    try:
        data = json.loads(_b64d(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(data.get("exp", 0)) < time.time():
        return None
    return data.get("e")


def make_api_token(email: str, days: int | None = None) -> str:
    """Token de API pro localStorage do app (não depende de cookie)."""
    days = days or int(load_config().get("session_days", 30))
    payload = json.dumps({"e": email, "exp": int(time.time()) + days * 86400,
                          "k": "api"}).encode()
    body = _b64e(payload)
    sig = hmac.new(session_secret(), b"api." + body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def read_api_token(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    body, _, sig = token.rpartition(".")
    expect = hmac.new(session_secret(), b"api." + body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expect):
        return None
    try:
        data = json.loads(_b64d(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if data.get("k") != "api" or int(data.get("exp", 0)) < time.time():
        return None
    return data.get("e")


def check_access_key(candidate: str) -> bool:
    key = access_key()
    if not key or not candidate:
        return False
    return hmac.compare_digest(candidate.strip(), key)


# ---------------------------------------------------------------- OAuth code
def state_token() -> str:
    nonce = pysecrets.token_urlsafe(16)
    ts = str(int(time.time()))
    sig = hmac.new(session_secret(), f"{nonce}.{ts}".encode(), hashlib.sha256).hexdigest()[:16]
    return f"{nonce}.{ts}.{sig}"


def state_ok(state: str | None) -> bool:
    if not state or state.count(".") != 2:
        return False
    nonce, ts, sig = state.split(".")
    expect = hmac.new(session_secret(), f"{nonce}.{ts}".encode(), hashlib.sha256).hexdigest()[:16]
    if not hmac.compare_digest(sig, expect):
        return False
    try:
        return (time.time() - int(ts)) < 900
    except ValueError:
        return False


def setup_token(ttl: int = 86400) -> str:
    """Link de uso único-ish pro /setup, pra quando ela não tem sessão aberta."""
    exp = int(time.time()) + ttl
    sig = hmac.new(session_secret(), f"setup.{exp}".encode(), hashlib.sha256).hexdigest()[:24]
    return f"{exp}.{sig}"


def setup_token_ok(token: str | None) -> bool:
    exp, _, sig = str(token or "").partition(".")
    if not exp.isdigit() or not sig:
        return False
    expect = hmac.new(session_secret(), f"setup.{exp}".encode(), hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(sig, expect):
        return False
    return int(exp) > time.time()


def authorize_url(state: str, scope: str | None = None, prompt: str = "consent",
                  login_hint: str | None = None) -> str:
    client = google_client()
    if not client:
        raise RuntimeError("cliente OAuth do Google não configurado")
    params = {
        "client_id": client[0],
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": scope or SCOPES,
        "access_type": "offline",
        "prompt": prompt,
        "include_granted_scopes": "true",
        "state": state,
        "login_hint": login_hint or (load_config().get("allowed_emails") or [""])[0],
    }
    if scope and "calendar" not in scope and "drive" not in scope:
        params.pop("include_granted_scopes", None)
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def _post_token(data: dict) -> dict:
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, headers={
        "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def exchange_code(code: str, store: bool = True) -> dict:
    client = google_client()
    if not client:
        raise RuntimeError("cliente OAuth do Google não configurado")
    tokens = _post_token({
        "code": code,
        "client_id": client[0],
        "client_secret": client[1],
        "redirect_uri": redirect_uri(),
        "grant_type": "authorization_code",
    })
    tokens["_client_id"] = client[0]
    tokens["_client_secret"] = client[1]
    tokens["_saved_at"] = int(time.time())
    if not store:
        # login de terceiro (Whering): não encosta no token da agenda nem no espelho
        # do Hermes — senão um consent sem escopo de calendário apaga a agenda toda.
        return tokens
    if "refresh_token" not in tokens:
        tokens["refresh_token"] = (load_tokens() or {}).get("refresh_token", "")
    save_tokens(tokens)
    return tokens


def userinfo(access_token: str) -> dict:
    req = urllib.request.Request(USERINFO_URL, headers={
        "Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


# ------------------------------------------------------------- token em disco
def load_tokens() -> dict | None:
    try:
        with open(TOKEN_STORE, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_tokens(tokens: dict, cfg: dict | None = None) -> None:
    os.makedirs(SECRETS_DIR, exist_ok=True)
    tmp = TOKEN_STORE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(tokens, fh)
    os.replace(tmp, TOKEN_STORE)
    if (cfg or {}).get("mirror_to_hermes_token", True):
        _mirror_hermes(tokens)


def _mirror_hermes(tokens: dict) -> None:
    """Mantém /opt/data/google_token.json vivo — é dele que o relatório diário lê a agenda."""
    if not tokens.get("refresh_token") or not tokens.get("_client_id"):
        return
    expiry = time.time() + int(tokens.get("expires_in", 3600)) - 60
    scopes = (tokens.get("scope") or "").split() or ["https://www.googleapis.com/auth/calendar"]
    payload = {
        "token": tokens.get("access_token", ""),
        "access_token": tokens.get("access_token", ""),
        "refresh_token": tokens["refresh_token"],
        "token_uri": TOKEN_URL,
        "client_id": tokens["_client_id"],
        "client_secret": tokens["_client_secret"],
        "scopes": scopes,
        "universe_domain": "googleapis.com",
        "account": "",
        "expiry": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(expiry)),
        "type": "authorized_user",
    }
    tmp = HERMES_TOKEN + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    os.replace(tmp, HERMES_TOKEN)


def refresh_tokens(tokens: dict) -> dict:
    client_id = tokens.get("_client_id") or (google_client() or ("", ""))[0]
    client_secret = tokens.get("_client_secret") or (google_client() or ("", ""))[1]
    if not (tokens.get("refresh_token") and client_id and client_secret):
        raise RuntimeError("sem refresh_token utilizável")
    fresh = _post_token({
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": tokens["refresh_token"],
        "grant_type": "refresh_token",
    })
    fresh.update({"_client_id": client_id, "_client_secret": client_secret,
                  "_saved_at": int(time.time()),
                  "refresh_token": tokens["refresh_token"]})
    save_tokens(fresh)
    return fresh


def access_token() -> str | None:
    """Token de acesso à agenda: do QG quando existir, senão o do Hermes."""
    tokens = load_tokens()
    if tokens and tokens.get("access_token"):
        saved = int(tokens.get("_saved_at", 0))
        ttl = int(tokens.get("expires_in", 3600))
        if time.time() < saved + ttl - 120:
            return tokens["access_token"]
        try:
            return refresh_tokens(tokens)["access_token"]
        except Exception:  # noqa: BLE001
            pass
    try:
        from sources import _access_token  # type: ignore  # noqa: WPS433
        return _access_token(HERMES_TOKEN) if os.path.exists(HERMES_TOKEN) else None
    except Exception:  # noqa: BLE001
        return None


def status() -> dict:
    cfg = load_config()
    tokens = load_tokens()
    return {
        "google_configured": bool(google_client()),
        "redirect_uri": redirect_uri(cfg),
        "has_token": bool(tokens and tokens.get("refresh_token")),
        "token_email": (tokens or {}).get("email", ""),
        "token_saved_at": (tokens or {}).get("_saved_at", 0),
        "allowed_emails": cfg.get("allowed_emails", []),
        "access_key": bool(access_key()),
    }
