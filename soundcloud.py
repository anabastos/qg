#!/usr/bin/env python3
"""SoundCloud integration for QG (stdlib only).

OAuth state and tokens live in the configured secrets directory. Uploads are
streamed to a temporary file and then streamed to SoundCloud so full mixes do
not need to fit in RAM.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import auth

API = "https://api.soundcloud.com"
AUTH = "https://secure.soundcloud.com"
SECRETS_DIR = os.environ.get("QG_SECRETS_DIR", "/opt/data/secrets")
TOKEN_FILE = os.path.join(SECRETS_DIR, "qg-soundcloud-token.json")
FLOW_FILE = os.path.join(SECRETS_DIR, "qg-soundcloud-flow.json")
CLIENT_SECRET_FILE = os.path.join(SECRETS_DIR, "qg-soundcloud-client-secret")
MAX_UPLOAD_BYTES = 4 * 1024 * 1024 * 1024
_lock = threading.RLock()
_AUDIO_EXTS = {".mp3", ".wav", ".wave", ".aiff", ".aif", ".flac", ".ogg",
               ".oga", ".opus", ".m4a", ".aac", ".wma", ".amr", ".mp2"}


class SoundCloudError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _client() -> tuple[str, str] | None:
    cfg = auth.load_config()
    cid = str(os.environ.get("QG_SOUNDCLOUD_CLIENT_ID") or
              cfg.get("soundcloud_client_id") or "").strip()
    secret = str(os.environ.get("QG_SOUNDCLOUD_CLIENT_SECRET") or "").strip()
    try:
        with open(CLIENT_SECRET_FILE, encoding="utf-8") as fh:
            file_secret = fh.read().strip()
    except FileNotFoundError:
        file_secret = ""
    secret = secret or file_secret
    return (cid, secret) if cid and secret else None


def configured() -> bool:
    return _client() is not None


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def _write_json(path: str, value: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(value, fh)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def begin_auth() -> str:
    client = _client()
    if not client:
        raise SoundCloudError("SoundCloud app credentials are not configured", 503)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    _write_json(FLOW_FILE, {"state": state, "verifier": verifier, "created": time.time()})
    cfg = auth.load_config()
    redirect_uri = (cfg.get("public_url") or "").rstrip("/") + "/soundcloud/callback"
    params = {"client_id": client[0], "redirect_uri": redirect_uri,
              "response_type": "code", "state": state,
              "code_challenge": challenge, "code_challenge_method": "S256"}
    return AUTH + "/authorize?" + urllib.parse.urlencode(params)


def _token_post(values: dict) -> dict:
    body = urllib.parse.urlencode(values).encode()
    req = urllib.request.Request(AUTH + "/oauth/token", data=body, headers={
        "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=35) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        # Never surface upstream bodies here; auth responses can contain token details.
        raise SoundCloudError("SoundCloud authorization failed; reconnect and try again", 502) from exc
    except (OSError, ValueError) as exc:
        raise SoundCloudError("Could not reach SoundCloud authorization", 502) from exc


def finish_auth(state: str, code: str) -> None:
    client = _client()
    if not client:
        raise SoundCloudError("SoundCloud app credentials are not configured", 503)
    with _lock:
        flow = _read_json(FLOW_FILE)
        try:
            os.unlink(FLOW_FILE)
        except OSError:
            pass
        if (not state or not code or not flow.get("state") or
                not secrets.compare_digest(state, str(flow["state"])) or
                time.time() - float(flow.get("created", 0)) > 900):
            raise SoundCloudError("SoundCloud connection expired; start again", 400)
        cfg = auth.load_config()
        tokens = _token_post({"grant_type": "authorization_code", "client_id": client[0],
                              "client_secret": client[1], "code": code,
                              "redirect_uri": (cfg.get("public_url") or "").rstrip("/") + "/soundcloud/callback",
                              "code_verifier": flow["verifier"]})
        _store_tokens(tokens)


def _store_tokens(tokens: dict) -> None:
    if not tokens.get("access_token"):
        raise SoundCloudError("SoundCloud did not return an access token", 502)
    existing = _read_json(TOKEN_FILE)
    data = {"access_token": tokens["access_token"],
            "refresh_token": tokens.get("refresh_token") or existing.get("refresh_token", ""),
            "expires_at": time.time() + int(tokens.get("expires_in") or 3600),
            "scope": tokens.get("scope", "")}
    _write_json(TOKEN_FILE, data)


def _token() -> str:
    with _lock:
        data = _read_json(TOKEN_FILE)
        if data.get("access_token") and float(data.get("expires_at", 0)) > time.time() + 90:
            return str(data["access_token"])
        client = _client()
        refresh = data.get("refresh_token")
        if not client or not refresh:
            raise SoundCloudError("SoundCloud is not connected; connect the account first", 401)
        tokens = _token_post({"grant_type": "refresh_token", "client_id": client[0],
                              "client_secret": client[1], "refresh_token": refresh})
        _store_tokens(tokens)
        return str(tokens["access_token"])


def _request_json(url: str, method: str = "GET", payload: dict | None = None,
                  retry_auth: bool = True, retries_429: int = 2) -> tuple[dict | list, int]:
    token = _token()
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "OAuth " + token, "Accept": "application/json",
        **({"Content-Type": "application/json"} if data is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read()
            return (json.loads(raw.decode("utf-8", "replace")) if raw else {}), resp.status
    except urllib.error.HTTPError as exc:
        if exc.code == 401 and retry_auth:
            with _lock:
                # Force refresh on next call by expiring the currently stored token.
                data = _read_json(TOKEN_FILE)
                data["expires_at"] = 0
                _write_json(TOKEN_FILE, data)
            return _request_json(url, method, payload, retry_auth=False,
                                 retries_429=retries_429)
        if exc.code == 429:
            if retries_429 > 0:
                time.sleep(2 ** (2 - retries_429))
                return _request_json(url, method, payload, retry_auth=False,
                                     retries_429=retries_429 - 1)
            raise SoundCloudError("SoundCloud rate limit reached; wait a little and retry", 429) from exc
        if exc.code in (500, 502, 503, 504):
            raise SoundCloudError("SoundCloud is temporarily unavailable; retry shortly", 503) from exc
        raise SoundCloudError(f"SoundCloud request failed (HTTP {exc.code})", 502) from exc
    except (OSError, ValueError) as exc:
        raise SoundCloudError("Could not reach SoundCloud", 502) from exc


def _safe_profile(raw: dict) -> dict:
    keys = ("username", "full_name", "permalink_url", "avatar_url", "description", "plan",
            "followers_count", "followings_count", "track_count", "playlist_count",
            "likes_count", "reposts_count", "comments_count", "upload_seconds_left",
            "upload_eligibility")
    return {k: raw.get(k) for k in keys if k in raw}


def _safe_track(raw: dict) -> dict:
    keys = ("id", "urn", "title", "description", "genre", "tag_list", "duration",
            "created_at", "sharing", "permalink_url", "artwork_url", "playback_count",
            "download_count", "favoritings_count", "comment_count", "reposts_count",
            "streamable", "downloadable", "access")
    return {k: raw.get(k) for k in keys if k in raw}


def snapshot() -> dict:
    profile, _ = _request_json(API + "/me")
    url = API + "/me/tracks?limit=200&linked_partitioning=true"
    tracks: list[dict] = []
    pages = 0
    while url and pages < 10:  # bounded to avoid unexpectedly huge account scans
        if not url.startswith(API + "/"):
            raise SoundCloudError("SoundCloud returned an unsafe pagination URL", 502)
        data, _ = _request_json(url)
        if isinstance(data, list):
            tracks.extend(_safe_track(t) for t in data if isinstance(t, dict))
            break
        collection = data.get("collection", []) if isinstance(data, dict) else []
        tracks.extend(_safe_track(t) for t in collection if isinstance(t, dict))
        url = data.get("next_href") if isinstance(data, dict) else None
        pages += 1
    return {"ok": True, "connected": True, "profile": _safe_profile(profile),
            "tracks": tracks, "truncated": bool(url), "track_count_loaded": len(tracks)}


def status() -> dict:
    tokens = _read_json(TOKEN_FILE)
    return {"ok": True, "configured": configured(), "connected": bool(tokens.get("refresh_token") or tokens.get("access_token"))}


def disconnect() -> None:
    tokens = _read_json(TOKEN_FILE)
    if tokens.get("access_token"):
        try:
            _request_json(API + "/disconnect", method="POST")
        except SoundCloudError as exc:
            # Revoke locally even when upstream has already expired/revoked it.
            if exc.status not in (401, 502, 503):
                raise
    for path in (TOKEN_FILE, FLOW_FILE):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


def _multipart_field(boundary: bytes, name: str, value: str) -> bytes:
    return (b"--" + boundary + b"\r\nContent-Disposition: form-data; name=\"" +
            name.encode("ascii") + b"\"\r\n\r\n" + value.encode("utf-8") + b"\r\n")


def upload_stream(handler, metadata: dict) -> tuple[dict, int]:
    """Accept a raw audio request body and stream it upstream as multipart.

    Metadata is supplied from the authenticated QG route's query string. The
    request body remains audio bytes (no base64).
    """
    name = str(metadata.get("filename") or "mix.mp3")
    title = str(metadata.get("title") or "").strip()
    ext = os.path.splitext(name)[1].lower()
    size = int(handler.headers.get("Content-Length") or 0)
    if not title or len(title) > 120:
        raise SoundCloudError("Enter a title up to 120 characters", 400)
    if ext not in _AUDIO_EXTS:
        raise SoundCloudError("Use a supported audio file (MP3, WAV, AIFF, FLAC, OGG, AAC, M4A, WMA, AMR or MP2)", 400)
    if size <= 0 or size > MAX_UPLOAD_BYTES:
        raise SoundCloudError("Audio must be between 1 byte and 4 GB", 413)
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="qg-soundcloud-", suffix=ext)
        remaining = size
        with os.fdopen(fd, "wb") as out:
            while remaining:
                chunk = handler.rfile.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise SoundCloudError("Upload ended before the full audio file arrived", 400)
                out.write(chunk)
                remaining -= len(chunk)
        with open(tmp_path, "rb") as fh:
            head = fh.read(16)
        if ext in (".mp3", ".mp2") and not (head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
            raise SoundCloudError("The file does not look like MP3/MP2 audio", 400)
        if ext in (".wav", ".wave") and not (head.startswith(b"RIFF") and head[8:12] == b"WAVE"):
            raise SoundCloudError("The file does not look like WAV audio", 400)
        if ext == ".flac" and not head.startswith(b"fLaC"):
            raise SoundCloudError("The file does not look like FLAC audio", 400)
        if ext in (".aiff", ".aif") and not (head.startswith(b"FORM") and head[8:12] in (b"AIFF", b"AIFC")):
            raise SoundCloudError("The file does not look like AIFF audio", 400)
        if ext in (".ogg", ".oga", ".opus") and not head.startswith(b"OggS"):
            raise SoundCloudError("The file does not look like OGG audio", 400)
        if ext in (".m4a", ".aac") and not (head[4:8] == b"ftyp" or head[:2] in (b"\xff\xf1", b"\xff\xf9")):
            raise SoundCloudError("The file does not look like AAC/M4A audio", 400)
        if ext == ".amr" and not head.startswith(b"#!AMR"):
            raise SoundCloudError("The file does not look like AMR audio", 400)
        if ext == ".wma" and not head.startswith(bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c")):
            raise SoundCloudError("The file does not look like WMA audio", 400)
        fields = {"track[title]": title}
        for field in ("artist", "description", "genre", "tag_list", "sharing", "license"):
            value = str(metadata.get(field) or "").strip()
            if value:
                fields["track[" + field + "]"] = value
        boundary = ("qg" + secrets.token_hex(18)).encode()
        prefix = b"".join(_multipart_field(boundary, k, v) for k, v in fields.items())
        safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(name))[:180] or "mix" + ext
        file_header = (b"--" + boundary + b"\r\nContent-Disposition: form-data; name=\"track[asset_data]\"; filename=\"" +
                       safe_name.encode("ascii", "replace") + b"\"\r\nContent-Type: application/octet-stream\r\n\r\n")
        suffix = b"\r\n--" + boundary + b"--\r\n"
        total = len(prefix) + len(file_header) + size + len(suffix)
        token = _token()
        conn = http.client.HTTPSConnection("api.soundcloud.com", timeout=300)
        try:
            conn.putrequest("POST", "/tracks")
            conn.putheader("Authorization", "OAuth " + token)
            conn.putheader("Accept", "application/json")
            conn.putheader("Content-Type", "multipart/form-data; boundary=" + boundary.decode())
            conn.putheader("Content-Length", str(total))
            conn.endheaders()
            conn.send(prefix)
            conn.send(file_header)
            with open(tmp_path, "rb") as fh:
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    conn.send(chunk)
            conn.send(suffix)
            response = conn.getresponse()
            raw = response.read(1024 * 1024)
            if response.status not in (200, 201):
                if response.status == 429:
                    raise SoundCloudError("SoundCloud upload limit reached; wait and retry", 429)
                if response.status == 401:
                    raise SoundCloudError("SoundCloud authorization expired; reconnect and retry", 401)
                raise SoundCloudError(f"SoundCloud upload failed (HTTP {response.status})", 502)
            result = json.loads(raw.decode("utf-8", "replace"))
            return _safe_track(result), response.status
        finally:
            conn.close()
    except SoundCloudError:
        raise
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise SoundCloudError("Upload failed while communicating with SoundCloud", 502) from exc
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
