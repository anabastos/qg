#!/usr/bin/env python3
"""QG — servidor do app (stdlib puro).

Sobe em 127.0.0.1:8792 e o túnel Cloudflare entrega
https://app.portellolabs.co/qg → aqui (regra `^/qg` no config.yml).

Rotas (todas sob base_path):
  GET  /                  app (exige sessão; sem sessão → /login)
  GET  /login             tela de login (Google + chave de acesso)
  GET  /auth/google       começa o OAuth
  GET  /auth/callback     volta do Google, valida e-mail e cria sessão
  POST /auth/token        login pela chave de acesso (plano B)
  POST /logout            limpa o cookie
  GET  /api/state         snapshot JSON (dados do app)
  POST /api/refresh       recompila o snapshot agora
  POST /api/todo/toggle   marca/desmarca item do todo
  GET  /api/health        ok/versão (sem auth, só pra watchdog)
  GET  /static/*          css/js
"""

from __future__ import annotations

import gzip
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import auth  # noqa: E402
import collector  # noqa: E402
import notion_tasks  # noqa: E402
import notion_api  # noqa: E402
import notion_todo  # noqa: E402
import events as events_mod  # noqa: E402
import posts as posts_mod  # noqa: E402
import sheets as sheets_mod  # noqa: E402
import qg_mail as mail_mod
import writer as writer_mod  # noqa: E402
import mediakit as mk_mod  # noqa: E402
import calendar_bridge  # noqa: E402
import whering as wh_mod  # noqa: E402
import zap as zap_mod  # noqa: E402
import soundcloud as soundcloud_mod  # noqa: E402
import routines  # noqa: E402

WEB = os.path.join(HERE, "web")
BRT = timezone(timedelta(hours=-3))
COOKIE = "qg_sid"

CFG = auth.load_config()
BASE = auth.base_path(CFG)
PORT = int(os.environ.get("QG_PORT", CFG.get("port", 8792)))
HOST = os.environ.get("QG_HOST", CFG.get("host", "127.0.0.1"))
TTL_MIN = int(CFG.get("snapshot_ttl_minutes", 15))

_refresh_lock = threading.Lock()
_refreshing = {"running": False, "started": 0, "error": ""}
_login_attempts: dict[str, list[float]] = {}
_attempt_lock = threading.Lock()


# --------------------------------------------------------------------- helpers
def now_brt() -> datetime:
    return datetime.now(BRT)


def log(msg: str) -> None:
    print(f"[{now_brt():%d/%m %H:%M:%S}] {msg}", flush=True)


def snapshot_age_min() -> float:
    try:
        mtime = os.path.getmtime(collector.SNAPSHOT)
        return (time.time() - mtime) / 60
    except OSError:
        return 1e9


def start_refresh(reason: str) -> None:
    """Compila o snapshot em background (um por vez)."""
    if _refresh_lock.locked():
        return
    def run() -> None:
        if not _refresh_lock.acquire(blocking=False):
            return
        _refreshing.update({"running": True, "started": time.time(), "error": ""})
        try:
            snap = collector.refresh()
            log(f"snapshot ok ({reason}) em {snap.get('build_seconds')}s · {len(snap.get('errors') or [])} erro(s)")
        except Exception as exc:  # noqa: BLE001
            _refreshing["error"] = f"{type(exc).__name__}: {exc}"
            log(f"snapshot FALHOU ({reason}): {exc}")
        finally:
            _refreshing["running"] = False
            _refresh_lock.release()
    threading.Thread(target=run, daemon=True).start()


def maybe_refresh() -> None:
    if snapshot_age_min() > TTL_MIN:
        start_refresh("ttl")


def rate_limited(ip: str, limit: int = 8, window: int = 600) -> bool:
    now = time.time()
    with _attempt_lock:
        hits = [t for t in _login_attempts.get(ip, []) if now - t < window]
        _login_attempts[ip] = hits + [now]
        return len(hits) >= limit


def esc(txt: str) -> str:
    return (str(txt).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


# ---------------------------------------------------------------------- handler
class Handler(BaseHTTPRequestHandler):
    server_version = "QG/1.0"
    protocol_version = "HTTP/1.1"

    # ---------------------------------------------------------------- plumbing
    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        if os.environ.get("QG_VERBOSE"):
            log(f"{self.address_string()} {fmt % args}")

    def _send(self, code: int, body: bytes = b"", ctype: str = "text/plain; charset=utf-8",
              headers: dict | None = None, cookie: str | None = None) -> None:
        accepts = self.headers.get("Accept-Encoding", "")
        payload = body
        extra = {}
        if body and "gzip" in accepts and len(body) > 1200:
            payload = gzip.compress(body, 6)
            extra["Content-Encoding"] = "gzip"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if "Cache-Control" not in (headers or {}):
            self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _json(self, obj, code: int = 200, cookie: str | None = None) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8", cookie=cookie)

    def _redirect(self, location: str, cookie: str | None = None) -> None:
        self._send(302, b"", "text/plain", headers={"Location": location}, cookie=cookie)

    def _cookie_value(self, name: str) -> str | None:
        raw = self.headers.get("Cookie", "")
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def _bearer(self) -> str | None:
        raw = self.headers.get("Authorization") or ""
        if not raw.lower().startswith("bearer "):
            return None
        return auth.read_api_token(raw.split(" ", 1)[1].strip())

    def _session_email(self) -> str | None:
        return auth.read_session(self._cookie_value(COOKIE)) or self._bearer()

    def _session_cookie(self, email: str) -> str:
        days = int(CFG.get("session_days", 30))
        secure = (CFG.get("public_url") or "").startswith("https")
        return (f"{COOKIE}={auth.make_session(email)}; Path={BASE or '/'}; Max-Age={days * 86400}; "
                f"HttpOnly; SameSite=Lax" + ("; Secure" if secure else ""))

    def _clear_cookie(self) -> str:
        secure = (CFG.get("public_url") or "").startswith("https")
        return f"{COOKIE}=; Path={BASE or '/'}; Max-Age=0; HttpOnly; SameSite=Lax" + (
            "; Secure" if secure else "")

    def _whoami(self) -> tuple[str | None, str]:
        email = self._session_email()
        if email:
            return email, "session"
        # Login por chave de acesso vira uma sessão normal; aqui só reportamos.
        return None, ""

    def _path(self) -> str:
        path = urlparse(self.path).path
        if BASE and path.startswith(BASE):
            path = path[len(BASE):]
        return path or "/"

    # ------------------------------------------------------------------- verbs
    def do_GET(self) -> None:  # noqa: N802
        try:
            self.route_get()
        except BrokenPipeError:
            pass
        except Exception:  # noqa: BLE001
            log("ERRO GET " + traceback.format_exc())
            self._send(500, b"erro interno")

    def email_refresh(self) -> dict:
        """Recompila só o bloco de e-mail do snapshot (após excluir/cadastrar conta)."""
        try:
            snap = collector.load() or {}
            snap["email"] = collector.build_email()
            collector.save(snap)
            return snap["email"]
        except Exception as exc:  # noqa: BLE001
            log(f"email refresh falhou: {exc}")
            return {}

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        try:
            self.route_post()
        except BrokenPipeError:
            pass
        except Exception:  # noqa: BLE001
            log("ERRO POST " + traceback.format_exc())
            self._send(500, b"erro interno")

    # ------------------------------------------------------------- GET router
    def route_get(self) -> None:
        path = self._path()

        if path == "/api/health":
            return self._json({"ok": True, "app": "qg", "snapshot_age_min": round(snapshot_age_min(), 1),
                               "refreshing": _refreshing})

        if path == "/auth/google":
            try:
                url = auth.authorize_url(auth.state_token())
            except Exception as exc:  # noqa: BLE001
                page = f"""<!doctype html><meta charset="utf-8"><title>QG</title>
<link rel="stylesheet" href="{BASE}/static/style.css">
<div class="shell" style="max-width:520px;padding-top:60px">
  <div class="card">
    <h2>Google ainda não configurado</h2>
    <p class="small muted">Falta criar o cliente OAuth "Web application" no Google Cloud
    e colocar o Client ID/Secret no servidor. Enquanto isso, entre com a chave de acesso.</p>
    <p><a href="{BASE}/login">← voltar para o login</a></p>
    <p class="tiny dim">{esc(str(exc))}</p>
  </div>
</div>"""
                page = page.replace("</div>\n</div>",
                                    f'<p><a href="{BASE}/setup">configurar agora →</a></p></div>\n</div>')
                return self._send(400, page.encode(), "text/html; charset=utf-8")
            return self._redirect(url)

        if path == "/auth/callback":
            return self.auth_callback()

        if path in ("/login", "/login/"):
            return self._send(200, self.login_page().encode(), "text/html; charset=utf-8")

        if path.startswith("/static/"):
            return self.serve_static(path[len("/static/"):])

        # imagem de peça do guarda-roupa: <img> não manda header, aceita ?t=
        if path.startswith("/api/whering/img/"):
            return self.whering_img(path[len("/api/whering/img/"):])
        if path.startswith("/api/whering/thumb/"):
            return self.whering_img(path[len("/api/whering/thumb/"):], thumb=True)

        # mídia do WhatsApp na aba Zap: <img>/<audio>/<video> também não mandam header
        if path == "/api/zap/media":
            return self.zap_media()

        # ------------------------------------------------- mídia kit (público)
        # O site anabastos.me/dj consome daqui: nada disso exige sessão.
        if path == "/mediakit/manifest.json":
            return self.mk_manifest()
        if path.startswith("/mediakit/file/") or path.startswith("/mediakit/thumb/"):
            return self.mk_public_file(path)


        email = self._session_email()
        if not email:
            return self._redirect(f"{BASE}/login")

        if path == "/soundcloud/connect":
            try:
                return self._redirect(soundcloud_mod.begin_auth())
            except soundcloud_mod.SoundCloudError as exc:
                return self._send(exc.status, esc(str(exc)).encode(), "text/plain; charset=utf-8")

        if path == "/soundcloud/callback":
            qs = parse_qs(urlparse(self.path).query)
            if (qs.get("error") or [""])[0]:
                return self._redirect(f"{BASE}/?tab=soundcloud&soundcloud=error")
            try:
                soundcloud_mod.finish_auth((qs.get("state") or [""])[0],
                                           (qs.get("code") or [""])[0])
                return self._redirect(f"{BASE}/?tab=soundcloud&soundcloud=connected")
            except soundcloud_mod.SoundCloudError:
                return self._redirect(f"{BASE}/?tab=soundcloud&soundcloud=error")

        if path == "/api/soundcloud":
            return self._json(soundcloud_mod.status())

        if path == "/api/soundcloud/data":
            try:
                return self._json(soundcloud_mod.snapshot())
            except soundcloud_mod.SoundCloudError as exc:
                return self._json({"ok": False, "error": str(exc)}, exc.status)

        if path in ("/", ""):
            return self.serve_app(email)

        if path == "/api/email/search":
            qs = parse_qs(urlparse(self.path).query)
            q = (qs.get("q") or [""])[0]
            account = (qs.get("account") or [""])[0].strip()
            try:
                return self._json(mail_mod.search(q, account))
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)}, 502)

        if path == "/api/email/message":
            qs = parse_qs(urlparse(self.path).query)
            account = (qs.get("account") or [""])[0].strip()
            mid = (qs.get("id") or [""])[0].strip()
            try:
                return self._json(mail_mod.read(account, mid))
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)}, 502)

        if path == "/api/state":
            maybe_refresh()
            snap = collector.load()
            if not snap:
                start_refresh("primeira carga")
                return self._json({"ok": False, "pending": True, "message": "montando o primeiro snapshot…"}, 503)
            # O todo vive fora do snapshot: o arquivo muda pelo app (add/mover/bloquear)
            # e pelo Hermes, e esperar o refresh de 30 min fazia as tarefas novas
            # "sumirem" no reload. Ler direto do arquivo em toda chamada (é 1 KB).
            try:
                snap["todos"] = collector.build_todos()
            except Exception as exc:  # noqa: BLE001
                log(f"todo live falhou: {exc}")
            # o plano do Notion também é lido do snapshot local a cada chamada
            try:
                snap["notion"] = notion_tasks.build()
            except Exception as exc:  # noqa: BLE001
                log(f"notion live falhou: {exc}")
            # ponte tarefa ↔ agenda (quem está na agenda, quem já virou tarefa)
            try:
                snap["links"] = calendar_bridge.links()
            except Exception as exc:  # noqa: BLE001
                log(f"links live falhou: {exc}")
            # rotinas (manhã/tarde/noite × dias da semana) — lidas frescas, como o todo
            try:
                snap["rotinas"] = routines.build_state()
            except Exception as exc:  # noqa: BLE001
                log(f"rotinas live falhou: {exc}")
                snap["rotinas"] = {"ok": False, "error": str(exc)}
            return self._json(snap)

        if path == "/api/notion":
            return self._json(notion_tasks.build())

        if path == "/api/todo/detail":
            tid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
            try:
                return self._json(notion_todo.detail(tid))
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            except notion_api.NotionError as exc:
                return self._json({"ok": False, "error": str(exc)},
                                  getattr(exc, "status", 502))
            except RuntimeError as exc:
                return self._json({"ok": False, "error": str(exc)}, 502)

        if path == "/api/session":
            return self._json({"email": email, "auth": auth.status(),
                               "token": auth.make_api_token(email)})

        if path == "/api/token":
            return self._json({"ok": True, "token": auth.make_api_token(email)})

        if path in ("/setup", "/setup/"):
            if not (self._session_email() or auth.setup_token_ok(
                    parse_qs(urlparse(self.path).query).get("t", [""])[0])):
                return self._redirect(f"{BASE}/login")
            return self.setup_page()

        # arquivos (imagem de evento/post, PDF de tab): cookie OU token na query
        if path.startswith("/api/posts/media/"):
            pid, _, fname = path[len("/api/posts/media/"):].partition("/")
            return self.post_media(pid, fname)
        if path.startswith("/api/events/media/"):
            eid, _, fname = path[len("/api/events/media/"):].partition("/")
            return self.event_media(eid, fname)
        if path.startswith("/api/sheets/pdf/"):
            return self.sheet_pdf(path[len("/api/sheets/pdf/"):])

        email = self._session_email()
        if not email:
            return self._redirect(f"{BASE}/login")

        if path == "/api/mediakit":
            return self._json({"ok": True, **mk_mod.list_public()})

        if path == "/api/whering":
            return self._json(wh_mod.payload())

        # ---- aba Zap (leitura do log do WhatsApp; nada aqui envia mensagem)
        if path == "/api/zap":
            qs = parse_qs(urlparse(self.path).query)
            try:
                days = int((qs.get("days") or ["30"])[0])
            except ValueError:
                days = 30
            return self._json(zap_mod.chats(
                days=days, q=(qs.get("q") or [""])[0],
                only=(qs.get("only") or ["all"])[0]))

        if path == "/api/zap/chat":
            qs = parse_qs(urlparse(self.path).query)
            cid = (qs.get("id") or [""])[0]
            if not cid:
                return self._json({"ok": False, "error": "faltou id da conversa"}, 400)
            try:
                limit = int((qs.get("limit") or ["120"])[0])
                before = int((qs.get("before") or ["0"])[0])
            except ValueError:
                limit, before = 120, 0
            return self._json(zap_mod.thread(cid, limit=limit, before=before))

        if path == "/api/zap/search":
            qs = parse_qs(urlparse(self.path).query)
            try:
                days = int((qs.get("days") or ["30"])[0])
            except ValueError:
                days = 30
            data = zap_mod.search((qs.get("q") or [""])[0], days=days)
            return self._json(data, 200 if data.get("ok") else 400)

        if path == "/api/events":
            return self._json({"ok": True, "events": events_mod.load_all(),
                               "calendar": events_mod.calendar_state(),
                               "content_tags": events_mod.CONTENT_TAGS,
                               "site": {"repo": CFG.get("site_repo",
                                                        "anabastos/anabastos.github.io"),
                                        "branch": CFG.get("site_branch", "master")}})


        if path == "/api/posts":
            return self._json({"ok": True, "posts": posts_mod.load_all(),
                               "site": posts_mod.site_state(CFG),
                               "content_tags": events_mod.CONTENT_TAGS})

        if path == "/api/sheets":
            return self._json({"ok": True, **sheets_mod.list_all()})

        if path == "/api/writer":
            return self._json({"ok": True, "projects": writer_mod.list_all(),
                               "kinds": writer_mod.KINDS,
                               "model": (CFG.get("writer_model") or writer_mod.DEFAULT_MODEL)})

        if path.startswith("/api/writer/"):
            pid = path[len("/api/writer/"):].split("/")[0]
            try:
                return self._json({"ok": True, "project": writer_mod.get(pid)})
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 404)


        if path == "/logout":
            return self._redirect(f"{BASE}/login", cookie=self._clear_cookie())

        return self._send(404, b"nao encontrado")

    # ------------------------------------------------------------ POST router
    def route_post(self) -> None:
        path = self._path()
        if path == "/api/soundcloud/upload":
            if not self._session_email():
                self.close_connection = True
                return self._json({"ok": False, "error": "sem sessão"}, 401)
            if self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                return self._json({"ok": False, "error": "envie o arquivo com Content-Length"}, 411)
            qs = parse_qs(urlparse(self.path).query)
            metadata = {key: (values[0] if values else "") for key, values in qs.items()}
            try:
                track, status = soundcloud_mod.upload_stream(self, metadata)
                return self._json({"ok": True, "track": track}, status)
            except soundcloud_mod.SoundCloudError as exc:
                self.close_connection = True
                return self._json({"ok": False, "error": str(exc)}, exc.status)

        length = int(self.headers.get("Content-Length") or 0)
        if length > 96 * 1024 * 1024:
            return self._json({"ok": False, "error": "arquivo grande demais (máx. 60 MB)"}, 413)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            body = {}

        if path == "/auth/token":
            ip = self.client_address[0]
            if rate_limited(ip):
                return self._json({"ok": False, "error": "muitas tentativas — espere 10 min"}, 429)
            if not auth.check_access_key(body.get("key", "")):
                return self._json({"ok": False, "error": "chave inválida"}, 401)
            email = (CFG.get("allowed_emails") or ["ana"])[0]
            log(f"login por chave de acesso ({ip})")
            return self._json({"ok": True, "email": email},
                              cookie=self._session_cookie(email))

        if path == "/logout":
            return self._json({"ok": True}, cookie=self._clear_cookie())

        if path == "/api/setup/google":
            return self.setup_google(body)

        email = self._session_email()
        if not email:
            return self._json({"ok": False, "error": "sem sessão"}, 401)

        if path == "/api/refresh":
            start_refresh("manual")
            for _ in range(120):        # até ~90 s esperando o build novo
                if _refreshing["running"]:
                    time.sleep(0.75)
                    continue
                break
            snap = collector.load() or {}
            return self._json({"ok": True, "generated_at": snap.get("generated_at"),
                               "build_seconds": snap.get("build_seconds"),
                               "errors": snap.get("errors")})

        if path == "/api/notion/done":
            payload = body or {}
            pid = str(payload.get("id") or "").strip()
            if not pid and payload.get("text"):
                match = notion_tasks.find_task(payload["text"])
                if not match:
                    # item do .md sem par no Notion: nada a fazer, e não é erro
                    return self._json({"ok": True, "skipped": True})
                pid = str(match.get("id") or "")
            if not pid:
                return self._json({"ok": False, "error": "id da tarefa faltando"}, 400)
            try:
                notion_api.mark_done(pid)
                return self._json({"ok": True, "id": pid})
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            except RuntimeError as exc:
                return self._json({"ok": False, "error": str(exc)}, 502)

        if path == "/api/todo/toggle":
            return self.todo_toggle(body)

        if path == "/api/todo/add":
            return self.todo_add(body)

        if path == "/api/todo/move":
            return self.todo_move(body)

        if path == "/api/todo/update":
            return self.todo_update(body)

        if path == "/api/todo/block":
            return self.todo_block(body)

        if path == "/api/todo/unblock":
            return self.todo_unblock(body)

        if path == "/api/todo/agenda":
            return self.todo_agenda(body)

        if path == "/api/todo/agenda/remove":
            return self.todo_agenda_remove(body)

        if path == "/api/agenda/task":
            return self.agenda_task(body)

        if path == "/api/agenda/kind":
            return self.agenda_kind(body)

        # --------------------------------------------------------------- rotinas
        if path.startswith("/api/rotina/"):
            return self.rotina_post(path, body)

        if path.startswith("/api/events"):
            return self.events_post(path, body)

        if path.startswith("/api/posts"):
            return self.posts_post(path, body)

        if path.startswith("/api/sheets"):
            return self.sheets_post(path, body)

        if path.startswith("/api/writer"):
            return self.writer_post(path, body)

        if path.startswith("/api/mediakit"):
            return self.mk_post(path, body)

        if path == "/api/soundcloud/disconnect":
            try:
                soundcloud_mod.disconnect()
                return self._json({"ok": True, "connected": False})
            except soundcloud_mod.SoundCloudError as exc:
                return self._json({"ok": False, "error": str(exc)}, exc.status)

        if path.startswith("/api/whering"):
            return self.whering_post(path, body)

        if path == "/api/email/delete":
            try:
                out = mail_mod.delete(str(body.get("account") or ""), str(body.get("id") or ""))
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)}, 502)
            return self._json({**out, "email": self.email_refresh()})

        if path == "/api/email/delete_batch":
            try:
                out = mail_mod.delete_many(body.get("items") or [])
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)}, 502)
            return self._json({**out, "email": self.email_refresh()})

        if path == "/api/email/accounts":
            try:
                out = mail_mod.add_gmail(body.get("email") or "", body.get("password") or "",
                                         body.get("name") or "")
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)}, 502)
            return self._json({**out, "email": self.email_refresh()})

        return self._json({"ok": False, "error": "rota desconhecida"}, 404)

    # ------------------------------------------------------------ login/callback
    def login_page(self) -> str:
        st = auth.status()
        template = open(os.path.join(WEB, "login.html"), encoding="utf-8").read()
        google = st["google_configured"]
        google_block = (
            f'<a class="btn btn-google" href="{BASE}/auth/google">'
            '<span class="g">G</span> Entrar com Google</a>'
            if google else
            '<div class="setup"><b>Login com Google ainda não configurado.</b>'
            '<p>Falta criar o cliente OAuth "Web application" no Google Cloud e colar o '
            'Client ID + Secret no <code>qg.config.json</code> / '
            '<code>secrets/qg-google-client-secret</code>. '
            'Enquanto isso, use a chave de acesso abaixo.</p></div>'
        )
        return (template
                .replace("{{GOOGLE_BLOCK}}", google_block)
                .replace("{{BASE}}", BASE)
                .replace("{{ERROR}}", ""))

    def auth_callback(self) -> None:
        qs = parse_qs(urlparse(self.path).query)
        state = (qs.get("state") or [""])[0]
        code = (qs.get("code") or [""])[0]
        err = (qs.get("error") or [""])[0]
        if err:
            return self._send(400, f"Google devolveu erro: {esc(err)}".encode())
        if not auth.state_ok(state):
            return self._send(400, b"state invalido ou expirado (tente de novo)")
        if not code:
            return self._send(400, b"sem code")

        try:
            tokens = auth.exchange_code(code)
            info = auth.userinfo(tokens["access_token"])
        except Exception as exc:  # noqa: BLE001
            log(f"callback falhou: {exc}")
            return self._send(502, f"falha ao falar com o Google: {esc(str(exc))}".encode())

        email = (info.get("email") or "").lower()
        verified = bool(info.get("email_verified") or info.get("verified_email"))
        allowed = [e.lower() for e in CFG.get("allowed_emails", [])]
        if email not in allowed:
            log(f"login NEGADO para {email or '(sem email)'}")
            return self._send(403, (
                f"<h1>QG é privado</h1><p>A conta <b>{esc(email or 'desconhecida')}</b> não tem acesso.</p>"
            ).encode(), "text/html; charset=utf-8")
        if not verified:
            return self._send(403, b"<h1>e-mail do Google nao verificado</h1>",
                              "text/html; charset=utf-8")

        tokens["email"] = email
        auth.save_tokens(tokens)
        log(f"login OK: {email}")
        start_refresh("login")
        return self._redirect(f"{BASE}/", cookie=self._session_cookie(email))

    # ---------------------------------------------------------------- todo edit
    # As tarefas vivem no Notion (TO DO / Kanban life): o app lê e grava lá.
    # Concluir = salvar no NAS (checked/done-*.txt + completed.jsonl) e mandar a
    # página pra lixeira do Notion. Não existe "desmarcar": o item já saiu daqui.

    def _todo_response(self, call, *args) -> None:
        try:
            todos = call(*args)
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except notion_api.NotionError as exc:
            return self._json({"ok": False, "error": str(exc)}, getattr(exc, "status", 502))
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        out = {"ok": True, "todos": todos}
        if isinstance(todos, dict):        # extras do add (evento criado na agenda)
            for key in ("created", "agenda"):
                if key in todos:
                    out[key] = todos[key]
        return self._json(out)

    def todo_toggle(self, body: dict) -> None:
        tid = str(body.get("id") or "")
        if not body.get("done"):
            return self._json({"ok": False, "error": "não dá pra desmarcar: a tarefa já foi salva no NAS e saiu do Notion"}, 409)
        log(f"todo: {tid[:8]} → feito (NAS + lixeira do Notion)")
        return self._todo_response(notion_todo.done, tid)

    def todo_add(self, body: dict) -> None:
        text = re.sub(r"\s+", " ", str(body.get("text") or "")).strip()
        section = str(body.get("section") or "").strip()
        if not text:
            return self._json({"ok": False, "error": "texto vazio"}, 400)
        if len(text) > 200:
            return self._json({"ok": False, "error": "texto longo demais"}, 400)
        hm = str(body.get("hm") or "").strip()[:5]
        inicio = str(body.get("inicio") or "").strip()[:10]
        fast = bool(body.get("fast"))
        agenda = bool(body.get("agenda"))
        parent_id = str(body.get("parent_id") or "").strip()
        log(f"todo: + {text[:40]!r} em {section or '(sem secao)'}"
            + (f" {hm}" if hm else "") + (" [fast]" if fast else "")
            + (" [agenda]" if agenda else "")
            + (f" [inicio {inicio}]" if inicio else "")
            + (f" [pai {parent_id}]" if parent_id else ""))
        return self._todo_response(notion_todo.add, text, section, hm, fast, agenda,
                                   inicio, parent_id)

    def agenda_kind(self, body: dict) -> None:
        """Marca um evento da agenda como `rotina` ou `tarefa` (vale pra série toda)."""
        event = body.get("event") or {}
        if not isinstance(event, dict):
            return self._json({"ok": False, "error": "evento inválido"}, 400)
        try:
            res = calendar_bridge.set_kind(event, str(body.get("kind") or "").strip())
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        log(f"agenda: {str(event.get('title'))[:30]!r} → {res.get('kind')}")
        return self._json({"ok": True, "kind": res.get("kind")})

    def rotina_post(self, path: str, body: dict) -> None:
        """Rotina: add / update / delete / toggle. Devolve o estado inteiro (o app re-renderiza)."""
        try:
            if path == "/api/rotina/add":
                item = routines.add(str(body.get("nome") or ""),
                                    str(body.get("periodo") or "manha"),
                                    body.get("dias"),
                                    str(body.get("modo") or "dias"),
                                    body.get("meta"))
                log(f"rotina: + {item['nome'][:30]!r} ({item['periodo']})")
            elif path == "/api/rotina/update":
                routines.update(str(body.get("id") or ""), body or {})
            elif path == "/api/rotina/delete":
                routines.delete(str(body.get("id") or ""))
            elif path == "/api/rotina/toggle":
                routines.toggle(str(body.get("id") or ""), body.get("dia"))
            else:
                return self._json({"ok": False, "error": "rota desconhecida"}, 404)
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        return self._json({"ok": True, "rotinas": routines.build_state()})

    def todo_agenda(self, body: dict) -> None:
        """Leva a tarefa pro Google Calendar (precisa de data no `Fim`)."""
        tid = str(body.get("id") or "").strip()
        try:
            res = calendar_bridge.push_from_id(tid)
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        log(f"todo: {tid[:8]} → agenda ({res.get('event_id', '')[:12]})")
        return self._json({"ok": True, "agenda": res, "todos": notion_todo.build(force=True)})

    def todo_agenda_remove(self, body: dict) -> None:
        tid = str(body.get("id") or "").strip()
        try:
            res = calendar_bridge.drop_task_event(tid)
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        log(f"todo: {tid[:8]} saiu da agenda")
        return self._json({"ok": True, "agenda": res, "todos": notion_todo.build(force=True)})

    def agenda_task(self, body: dict) -> None:
        """Cria tarefa no Notion a partir de um evento da agenda (1 por série)."""
        event = body.get("event") or {}
        if not isinstance(event, dict):
            return self._json({"ok": False, "error": "evento inválido"}, 400)
        try:
            res = calendar_bridge.import_event(event, str(body.get("parent_id") or ""))
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except notion_api.NotionError as exc:
            return self._json({"ok": False, "error": str(exc)}, getattr(exc, "status", 502))
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        log(f"agenda: evento {str(event.get('id'))[:16]} → tarefa {str(res.get('task_id'))[:8]}")
        notion_todo.invalidate()
        return self._json({"ok": True, "result": res, "todos": notion_todo.build(force=True)})

    def todo_move(self, body: dict) -> None:
        """Mover de seção = trocar o prazo (`Fim`); dentro da seção a ordem é por data."""
        tid = str(body.get("id") or "")
        section = str(body.get("section") or "").strip()
        if not section:
            return self._json({"ok": False, "error": "seção obrigatória"}, 400)
        log(f"todo: move {tid[:8]} → {section}")
        return self._todo_response(notion_todo.move, tid, section)

    def todo_update(self, body: dict) -> None:
        """Editar as propriedades da tarefa (o painel de detalhes da aba)."""
        tid = str(body.get("id") or "")
        fields = body.get("fields") or {}
        try:
            res = notion_todo.update(tid, fields)
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except notion_api.NotionError as exc:
            return self._json({"ok": False, "error": str(exc)}, getattr(exc, "status", 502))
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        changed = ",".join(sorted(fields.keys()))
        log(f"todo: edit {tid[:8]} ({changed})" + (" → done" if res.get("completed") else ""))
        return self._json(res)

    def todo_block(self, body: dict) -> None:
        tid = str(body.get("id") or "")
        reason = re.sub(r"\s+", " ", str(body.get("reason") or "")).strip()
        if not reason:
            return self._json({"ok": False, "error": "motivo obrigatório"}, 400)
        if len(reason) > 160:
            return self._json({"ok": False, "error": "motivo longo demais"}, 400)
        log(f"todo: block {tid[:8]} → {reason[:40]!r}")
        return self._todo_response(notion_todo.block, tid, reason)

    def todo_unblock(self, body: dict) -> None:
        tid = str(body.get("id") or "")
        section = str(body.get("section") or "").strip()
        log(f"todo: unblock {tid[:8]} → {section or '(mantém prazo)'}")
        return self._todo_response(notion_todo.unblock, tid, section)

    # ----------------------------------------------------------------- eventos
    def _query_ok(self) -> bool:
        """Token de API na query (?t=), pros <img>/<a> que não mandam header."""
        token = (parse_qs(urlparse(self.path).query).get("t") or [""])[0]
        return auth.read_api_token(token) is not None

    def _audio_for_ios(self, path: str, ctype: str) -> tuple[str, str]:
        """OGG/Opus não toca no Safari: converte 1x pra m4a e cacheia ao lado do original."""
        if not ctype.startswith("audio/") or not path.lower().endswith((".ogg", ".opus")):
            return path, ctype
        out = path.rsplit(".", 1)[0] + ".m4a"
        if not os.path.exists(out):
            tmp = out + ".tmp"
            try:
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path,
                                "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart",
                                "-f", "mp4", tmp],
                               check=True, timeout=90)
                os.replace(tmp, out)
            except Exception as exc:
                log(f"zap: transcode de áudio falhou ({path}): {exc}")
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                return path, ctype
        return out, "audio/mp4"

    def zap_media(self) -> None:
        """Mídia do WhatsApp (áudio, foto, sticker, vídeo, documento) por id da mensagem."""
        if not (self._session_email() or self._query_ok()):
            return self._json({"ok": False, "error": "sem sessão"}, 401)
        mid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
        found = zap_mod.media_path(mid)
        if not found:
            return self._json({"ok": False, "error": "mídia não encontrada"}, 404)
        path, ctype = self._audio_for_ios(*found)
        self._send_file(path, ctype, cache="private, max-age=86400")

    def event_media(self, eid: str, fname: str) -> None:
        from urllib.parse import unquote
        if not (self._session_email() or self._query_ok()):
            return self._json({"ok": False, "error": "sem sessão"}, 401)
        try:
            path = events_mod.media_path(eid, unquote(fname))
        except ValueError as exc:
            return self._send(404, str(exc).encode())
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as fh:
            data = fh.read()
        self._send(200, data, ctype)

    def post_media(self, pid: str, fname: str) -> None:
        from urllib.parse import unquote
        if not (self._session_email() or self._query_ok()):
            return self._json({"ok": False, "error": "sem sessão"}, 401)
        try:
            path = posts_mod.media_path(pid, unquote(fname))
        except ValueError as exc:
            return self._send(404, str(exc).encode())
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as fh:
            data = fh.read()
        self._send(200, data, ctype)

    def posts_post(self, path: str, body: dict) -> None:
        pid = str(body.get("id") or "")
        try:
            if path == "/api/posts/create":
                post = posts_mod.create(body)
                return self._json({"ok": True, "post": post, "posts": posts_mod.load_all()})
            if path == "/api/posts/update":
                post = posts_mod.update(pid, body)
                return self._json({"ok": True, "post": post, "posts": posts_mod.load_all()})
            if path == "/api/posts/media":
                item = posts_mod.media_save(pid, body.get("filename", ""), body.get("data", ""))
                return self._json({"ok": True, "media": item, "post": posts_mod.load(pid),
                                   "posts": posts_mod.load_all()})
            if path == "/api/posts/media/delete":
                post = posts_mod.media_delete(pid, body.get("filename", ""))
                return self._json({"ok": True, "post": post, "posts": posts_mod.load_all()})
            if path == "/api/posts/publish":
                post = posts_mod.publish(pid, CFG)
                log(f"post {pid}: PR {post.get('publish', {}).get('pr', '')}")
                return self._json({"ok": True, "post": post, "posts": posts_mod.load_all()})
            if path == "/api/posts/delete":
                posts_mod.delete(pid)
                return self._json({"ok": True, "posts": posts_mod.load_all()})
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        return self._json({"ok": False, "error": "rota de posts desconhecida"}, 404)

    def events_post(self, path: str, body: dict) -> None:
        eid = str(body.get("id") or "")
        try:
            if path == "/api/events/create":
                ev = events_mod.create(body)
                return self._json({"ok": True, "event": ev,
                                   "warning": ev.pop("calendar_warning", "")})
            if path == "/api/events/update":
                return self._json({"ok": True, "event": events_mod.update(eid, body)})
            if path == "/api/events/media":
                item = events_mod.media_save(eid, body.get("filename", ""),
                                             body.get("data", ""))
                return self._json({"ok": True, "media": item,
                                   "event": events_mod.load(eid)})
            if path == "/api/events/media/delete":
                out = events_mod.media_delete(eid, body.get("filename", ""))
                return self._json({"ok": True, **out, "event": events_mod.load(eid)})
            if path == "/api/events/notes":
                out = events_mod.notes_save(eid, body.get("text", ""))
                return self._json(out)
            if path == "/api/events/refs":
                refs = events_mod.refs_save(eid, body.get("refs") or [])
                return self._json({"ok": True, "refs": refs})
            if path == "/api/events/calendar":
                ev = events_mod.load(eid)
                err = events_mod.calendar_insert(ev)
                return self._json({"ok": not err, "warning": err,
                                   "event": events_mod.load(eid),
                                   "calendar": events_mod.calendar_state()})
            if path == "/api/events/publish":
                ev = events_mod.publish(eid, CFG)
                log(f"evento {eid}: PR {ev.get('publish', {}).get('pr', '')}")
                return self._json({"ok": True, "event": ev})
            if path == "/api/events/delete":
                events_mod.delete(eid)
                return self._json({"ok": True})
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        return self._json({"ok": False, "error": "rota de evento desconhecida"}, 404)

    # ------------------------------------------------------------------ abas/tabs
    def sheet_pdf(self, eid: str) -> None:
        from urllib.parse import unquote
        if not (self._session_email() or self._query_ok()):
            return self._json({"ok": False, "error": "sem sessão"}, 401)
        try:
            path = sheets_mod.pdf_path(unquote(eid).split("?")[0])
        except ValueError as exc:
            return self._send(404, str(exc).encode())
        with open(path, "rb") as fh:
            data = fh.read()
        self._send(200, data, "application/pdf",
                   headers={"Content-Disposition": f"inline; filename=\"{os.path.basename(path)}\""})

    def sheets_post(self, path: str, body: dict) -> None:
        try:
            if path == "/api/sheets/create":
                entry = sheets_mod.create(body)
                return self._json({"ok": True, "entry": entry, **sheets_mod.list_all()})
            if path == "/api/sheets/update":
                entry = sheets_mod.update(str(body.get("id") or ""), body)
                return self._json({"ok": True, "entry": entry, **sheets_mod.list_all()})
            if path == "/api/sheets/delete":
                sheets_mod.delete(str(body.get("id") or ""))
                return self._json({"ok": True, **sheets_mod.list_all()})
            if path == "/api/sheets/tag":
                out = sheets_mod.add_tag(str(body.get("categoria") or "outras"),
                                         str(body.get("tag") or ""))
                return self._json({"ok": True, **out})
            if path == "/api/sheets/tag/delete":
                out = sheets_mod.remove_tag(str(body.get("tag") or ""))
                return self._json({"ok": True, **out})
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        return self._json({"ok": False, "error": "rota de tabs desconhecida"}, 404)

    # ----------------------------------------------------------------- writer
    def writer_post(self, path: str, body: dict) -> None:
        pid = str(body.get("id") or "")
        try:
            if path == "/api/writer/create":
                project = writer_mod.create(body)
                return self._json({"ok": True, "project": project,
                                   "projects": writer_mod.list_all()})
            if path == "/api/writer/update":
                project = writer_mod.update(pid, body)
                return self._json({"ok": True, "project": project,
                                   "projects": writer_mod.list_all()})
            if path == "/api/writer/delete":
                writer_mod.delete(pid)
                return self._json({"ok": True, "projects": writer_mod.list_all()})
            if path == "/api/writer/chat":
                project = writer_mod.chat(pid, body.get("message") or "")
                log(f"writer {pid}: +1 mensagem ({len(project.get('script') or '')} chars de roteiro)")
                return self._json({"ok": True, "project": project,
                                   "projects": writer_mod.list_all(),
                                   "usage": project.get("last_usage") or {}})
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        return self._json({"ok": False, "error": "rota do writer desconhecida"}, 404)

    # ------------------------------------------------------------------- setup
    def setup_page(self) -> None:
        st = auth.status()
        cfg = CFG
        cid = (cfg.get("google_client_id") or "").strip()
        has_secret = bool(auth.google_client())
        redirect = auth.redirect_uri()
        estado = ("✅ Google configurado — dá pra entrar com Google" if (cid and has_secret)
                  else "⚠️ ainda falta " + ("o Client ID e o Secret" if not (cid or has_secret)
                                           else "o Secret" if not has_secret else "o Client ID"))
        body = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>QG · login Google</title>
<link rel="stylesheet" href="{BASE}/static/style.css">
<link rel="stylesheet" href="{BASE}/static/login.css"></head><body>
<div class="shell" style="max-width:640px;padding-top:34px">
  <div class="card">
    <h3>🔑 Login com Google do QG</h3>
    <p class="small muted">{estado}</p>
    <ol class="small" style="line-height:1.8;padding-left:20px;color:var(--ink-soft)">
      <li>Abra <a href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noreferrer">Credenciais</a>
          no mesmo projeto do cliente OAuth do Hermes.</li>
      <li><b>Criar credenciais → ID do cliente OAuth → Aplicativo da Web</b>.</li>
      <li>Origens JavaScript autorizadas: <code>https://app.portellolabs.co</code></li>
      <li>URI de redirecionamento: <code>{esc(redirect)}</code></li>
      <li>Copia o <b>Client ID</b> e o <b>Client Secret</b> pra cá:</li>
    </ol>
    <form id="f" style="margin-top:12px">
      <label class="field"><span class="field-label">Client ID</span>
        <input id="cid" autocomplete="off" spellcheck="false"
               placeholder="1234-abc.apps.googleusercontent.com"></label>
      <label class="field" style="margin-top:10px"><span class="field-label">Client Secret</span>
        <input id="csec" type="password" autocomplete="off" placeholder="GOCSPX-…"></label>
      <div class="row wrap ev-actions" style="margin-top:14px">
        <button class="btn-neon" id="b" type="submit">Salvar</button>
        <a class="btn-sm" href="{BASE}/login">voltar ao login</a>
      </div>
      <p id="msg" class="small" style="margin-top:10px"></p>
    </form>
    <p class="tiny dim" style="margin-top:14px">Depois de salvar: <b>Entrar com Google</b> → autorize
       a agenda. O QG pede <code>calendar.readonly</code> + <code>calendar.events</code> (ler e escrever),
       e o mesmo token alimenta a agenda do relatório diário.</p>
  </div>
</div>
<script>
document.getElementById('f').addEventListener('submit', async (ev) => {{
  ev.preventDefault();
  const b = document.getElementById('b'), m = document.getElementById('msg');
  b.disabled = true; m.textContent = 'salvando…'; m.style.color = 'var(--ink-dim)';
  try {{
    const r = await fetch('{BASE}/api/setup/google', {{
      method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{client_id: document.getElementById('cid').value.trim(),
                             client_secret: document.getElementById('csec').value.trim(),
                             t: new URLSearchParams(location.search).get('t') || ''}}),
    }});
    const d = await r.json();
    m.textContent = d.ok ? '✅ salvo (' + d.client_id_tail + ') — agora volta ao login e entra com Google.'
                         : '⚠️ ' + (d.error || 'deu erro');
    m.style.color = d.ok ? 'var(--neon)' : 'var(--pink)';
  }} catch (e) {{ m.textContent = '⚠️ ' + e.message; }}
  b.disabled = false;
}});
</script>
</body></html>"""
        self._send(200, body.encode(), "text/html; charset=utf-8")

    def setup_google(self, body: dict) -> None:
        if not (self._session_email() or auth.setup_token_ok(body.get("t"))):
            return self._json({"ok": False, "error": "sem sessão (abre o link de setup de novo)"}, 401)
        cid = str(body.get("client_id") or "").strip()
        secret = str(body.get("client_secret") or "").strip()
        if not re.fullmatch(r"[0-9A-Za-z_-]+\.apps\.googleusercontent\.com", cid):
            return self._json({"ok": False, "error": "Client ID não parece um ID do Google (…apps.googleusercontent.com)"}, 400)
        if len(secret) < 10:
            return self._json({"ok": False, "error": "Client Secret curto demais"}, 400)
        try:
            CFG["google_client_id"] = cid
            tmp = auth.CONFIG_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(CFG, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp, auth.CONFIG_PATH)
            fd = os.open(auth.CLIENT_SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(secret + "\n")
            os.chmod(auth.CLIENT_SECRET_FILE, 0o600)
            log(f"setup: cliente OAuth web salvo ({cid[-28:]})")
        except OSError as exc:
            return self._json({"ok": False, "error": f"não consegui salvar: {exc}"}, 500)
        return self._json({"ok": True, "client_id_tail": "…" + cid[-22:]})

    def serve_app(self, email: str) -> None:
        """index.html com o token de API injetado (o app guarda no localStorage)."""
        with open(os.path.join(WEB, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        # app.js/style.css com ?v=<mtime>: o navegador não fica preso no JS velho do cache
        # (serve_static ignora a query, então o arquivo servido é sempre o da working tree).
        for asset in ("app.js", "style.css"):
            try:
                v = int(os.stat(os.path.join(WEB, asset)).st_mtime)
            except OSError:
                continue
            html = html.replace(f"/static/{asset}", f"/static/{asset}?v={v}")
        token = auth.make_api_token(email)
        inject = ('<script>window.QG_TOKEN=' + json.dumps(token) + ';</script>\n</head>')
        if "</head>" in html:
            html = html.replace("</head>", inject, 1)
        self._send(200, html.encode(), "text/html; charset=utf-8", headers={
            "Content-Security-Policy":
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self' 'unsafe-inline'; base-uri 'none'; "
                "connect-src 'self' https://identitytoolkit.googleapis.com; "
                "form-action 'self'"})

    # ------------------------------------------------------------------ static
    def serve_static(self, rel: str) -> None:
        rel = rel.split("?")[0]
        safe = os.path.normpath(os.path.join(WEB, rel))
        if not safe.startswith(WEB) or not os.path.isfile(safe):
            return self._send(404, b"nao encontrado")
        ctype = mimetypes.guess_type(safe)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(safe, "rb") as fh:
            data = fh.read()
        headers = {"Content-Security-Policy":
                   "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                   "script-src 'self'; "
                   "connect-src 'self'; base-uri 'none'; form-action 'self'"} \
            if safe.endswith(".html") else None
        self._send(200, data, ctype, headers=headers)


    # ------------------------------------------------------------- mídia kit
    def _send_file(self, path: str, ctype: str, cache: str = "public, max-age=86400",
                   download_name: str | None = None) -> None:
        """Serve arquivo com Range (vídeo grande precisa disso pra dar seek)."""
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            part = rng.split("=", 1)[1].split(",")[0]
            a, _, b = part.partition("-")
            try:
                if a.strip():
                    start = int(a)
                    if b.strip():
                        end = min(int(b), size - 1)
                elif b.strip():
                    start = max(size - int(b), 0)
                if start <= end:
                    code = 206
                else:
                    start, end = 0, size - 1
            except ValueError:
                start, end = 0, size - 1
        length = max(end - start + 1, 0)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", cache)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Content-Type-Options", "nosniff")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download_name:
            self.send_header("Content-Disposition",
                             f'inline; filename="{download_name}"')
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                remaining -= len(chunk)

    def mk_manifest(self) -> None:
        base = (CFG.get("public_url") or "").rstrip("/")
        data = mk_mod.manifest((base + "/mediakit") if base else "/mediakit")
        body = json.dumps(data, ensure_ascii=False).encode()
        self._send(200, body, "application/json; charset=utf-8",
                   headers={"Cache-Control": "public, max-age=60",
                            "Access-Control-Allow-Origin": "*"})

    def mk_public_file(self, path: str) -> None:
        from urllib.parse import unquote
        kind, _, rest = path[len("/mediakit/"):].partition("/")
        item_id = unquote(rest.split("?")[0]).strip("/")
        item = mk_mod.get(item_id) if mk_mod._id_ok(item_id) else None
        if not item:
            return self._send(404, b"nao encontrado")
        target = mk_mod.thumb_path(item) if kind == "thumb" else None
        if not target:
            try:
                target = mk_mod.abs_path(item)
            except ValueError:
                return self._send(404, b"nao encontrado")
        if not os.path.isfile(target):
            return self._send(404, b"nao encontrado")
        ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
        if target.lower().endswith(".svg"):
            ctype = "image/svg+xml"
        self._send_file(target, ctype,
                        cache="public, max-age=604800" if kind == "thumb"
                        else "public, max-age=86400")

    def mk_post(self, path: str, body: dict) -> None:
        try:
            if path == "/api/mediakit/upload":
                out = mk_mod.upload(str(body.get("category") or ""),
                                    str(body.get("filename") or ""),
                                    str(body.get("data") or ""),
                                    title=str(body.get("title") or ""))
                log("mediakit: upload %s (%s)" % (out["item"]["id"],
                                                  "duplicado" if out["duplicate"] else "novo"))
                return self._json({"ok": True, **out, **mk_mod.list_public()})
            if path == "/api/mediakit/update":
                item = mk_mod.update(str(body.get("id") or ""), body)
                return self._json({"ok": True, "item": item, **mk_mod.list_public()})
            if path == "/api/mediakit/delete":
                out = mk_mod.delete(str(body.get("id") or ""))
                log("mediakit: removido %s → %s" % (out["deleted"], out["trash"]))
                return self._json({"ok": True, **out, **mk_mod.list_public()})
            if path == "/api/mediakit/scan":
                out = mk_mod.scan()
                log("mediakit: scan +%d, %d duplicado(s)" % (len(out["added"]),
                                                             len(out["duplicates"])))
                return self._json({"ok": True, **out, **mk_mod.list_public()})
            if path == "/api/mediakit/site":
                ids = body.get("ids") or []
                if isinstance(ids, str):
                    ids = [ids]
                out = mk_mod.set_site(bool(body.get("value", True)), ids=ids,
                                      category=str(body.get("category") or ""))
                return self._json({"ok": True, **out, **mk_mod.list_public()})
            if path == "/api/mediakit/rethumbs":
                out = mk_mod.rethumbs()
                return self._json({"ok": True, **out, **mk_mod.list_public()})
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:  # noqa: BLE001
            log("ERRO mediakit " + traceback.format_exc())
            return self._json({"ok": False, "error": str(exc)}, 500)
        return self._json({"ok": False, "error": "rota de mídia kit desconhecida"}, 404)

    # ------------------------------------------------------------ guarda-roupa
    def whering_img(self, rest: str, thumb: bool = False) -> None:
        if not (self._session_email() or self._query_ok()):
            return self._json({"ok": False, "error": "sem sessão"}, 401)
        pid = rest.split("/")[0].split("?")[0]
        out = wh_mod.thumb_bytes(pid) if thumb else wh_mod.image_bytes(pid)
        if not out:
            return self._send(404, b"sem imagem")
        data, ctype = out
        self._send(200, data, ctype, headers={"Cache-Control": "private, max-age=86400"})

    def whering_post(self, path: str, body: dict) -> None:
        try:
            if path == "/api/whering/sync":
                out = wh_mod.sync()
                log(f"whering: sync ok ({out.get('total')} peças)")
                return self._json({"ok": True, **out, **wh_mod.meta(),
                                   "auth": wh_mod.login_state()})
            if path == "/api/whering/login":
                out = wh_mod.connect_session(str(body.get("refresh_token") or ""))
                log(f"whering: sessão conectada ({out.get('email', '')})")
                return self._json({"ok": True, **out, "auth": wh_mod.login_state()})
            if path == "/api/whering/logout":
                wh_mod.disconnect()
                return self._json({"ok": True, "auth": wh_mod.login_state()})
            if path == "/api/whering/delete":
                pid = str(body.get("id") or "")
                out = wh_mod.delete_piece(pid)
                log(f"whering: peça {pid} apagada")
                return self._json({"ok": True, **out, **wh_mod.meta(),
                                   "auth": wh_mod.login_state()})
            if path == "/api/whering/create":
                fields = body.get("fields") or {}
                if not isinstance(fields, dict):
                    fields = {}
                item = wh_mod.create_piece(str(body.get("data") or ""),
                                           str(body.get("filename") or ""), fields)
                log(f"whering: peça criada {item.get('id')}")
                wh_mod.sync_soon()
                return self._json({"ok": True, "whering": item})
        except PermissionError as exc:
            return self._json({"ok": False, "error": str(exc), "needs_login": True}, 401)
        except ValueError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)
        except RuntimeError as exc:
            return self._json({"ok": False, "error": str(exc)}, 502)
        except Exception as exc:  # noqa: BLE001
            log("ERRO whering " + traceback.format_exc())
            return self._json({"ok": False, "error": str(exc)}, 500)
        return self._json({"ok": False, "error": "rota do guarda-roupa desconhecida"}, 404)


def main() -> None:
    os.makedirs(collector.DATA_DIR, exist_ok=True)
    if snapshot_age_min() > TTL_MIN:
        start_refresh("startup")
    auth.ensure_access_key()
    log(f"QG em http://{HOST}:{PORT}{BASE} (público: {CFG.get('public_url')})")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    srv.serve_forever()


if __name__ == "__main__":
    main()
