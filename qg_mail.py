#!/usr/bin/env python3
"""QG — leitura, exclusão e cadastro de contas de e-mail (himalaya v2).

Usado pela aba Inbox do QG:
  accounts()                 -> contas configuradas (ordem: portellolabs, gmail, hotmail, extras)
  read(account, mid)         -> {subject, from, date, text, html} de uma mensagem
  delete(account, mid)       -> manda pra lixeira (himalaya message delete)
  add_gmail(email, senha, nome) -> cria conta no config.toml do himalaya + segredo em /opt/data/secrets

Somente stdlib. Nunca imprime senha.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

CONFIG_PATH = os.environ.get(
    "HIMALAYA_CONFIG", "/opt/data/home/.config/himalaya/config.toml")
SECRETS = os.environ.get("QG_SECRETS_DIR", "/opt/data/secrets")
BRT = timezone(timedelta(hours=-3))

ACCOUNTS = ("portellolabs", "gmail", "hotmail")
SECRETS_BY_ACCOUNT = {
    "portellolabs": "/opt/data/secrets/portellolabs-gmail-app-password",
    "gmail": "/opt/data/secrets/gmail-app-password",
    "hotmail": "/opt/data/secrets/hotmail-refresh-token",
}


def resolve_himalaya() -> str:
    for cand in (shutil.which("himalaya"), "/opt/data/home/.local/bin/himalaya",
                 os.path.expanduser("~/.local/bin/himalaya")):
        if cand and os.path.exists(cand):
            return cand
    return "himalaya"


def _run(args: list[str], timeout: int = 120) -> tuple[str, str, int]:
    proc = subprocess.run([resolve_himalaya(), *args], capture_output=True,
                          text=True, timeout=timeout)
    return proc.stdout, proc.stderr, proc.returncode


def accounts() -> list[str]:
    """Contas do himalaya, na ordem de prioridade (extras depois)."""
    try:
        out, _err, rc = _run(["account", "list", "--json"], timeout=60)
        if rc == 0:
            nomes = [a["name"] for a in json.loads(out).get("accounts", [])]
        else:
            nomes = []
    except Exception:  # noqa: BLE001
        nomes = []
    if not nomes:
        nomes = [a for a in ACCOUNTS
                 if not SECRETS_BY_ACCOUNT.get(a) or os.path.exists(SECRETS_BY_ACCOUNT[a])]
    ordenadas = [a for a in ACCOUNTS if a in nomes]
    ordenadas += sorted(n for n in nomes if n not in ACCOUNTS)
    return ordenadas


def _check(account: str, mid: str) -> tuple[str, str]:
    if account not in accounts():
        raise ValueError("conta desconhecida")
    if not re.fullmatch(r"\d{1,10}", str(mid or "")):
        raise ValueError("id inválido")
    return account, str(mid)


def _plain(part: dict) -> str:
    b = part.get("body")
    if isinstance(b, dict):
        if "Plain" in b:
            return str(b["Plain"])
        if "Html" in b:
            return str(b["Html"])
    return ""


def read(account: str, mid: str) -> dict:
    account, mid = _check(account, mid)
    out, err, rc = _run(["-a", account, "message", "read", mid, "--json"], timeout=120)
    if rc != 0:
        raise RuntimeError((err or "").strip().splitlines()[-1] if err else "himalaya falhou")
    data = json.loads(out or "{}")
    html = None
    texto = None
    anexos = []
    for p in data.get("parts") or []:
        body = p.get("body")
        if isinstance(body, dict):
            if "Html" in body and html is None:
                html = body["Html"]
            elif "Plain" in body and texto is None:
                texto = body["Plain"]
        for a in p.get("attachments") or []:
            anexos.append({"name": a.get("name") or a.get("filename") or "anexo"})
    heads = {}
    for p in data.get("parts") or []:
        for h in p.get("headers") or []:
            nome = h.get("name")
            if isinstance(nome, dict):
                nome = nome.get("other") or ""
            nome = str(nome)
            val = h.get("value")
            if isinstance(val, dict):
                val = val.get("Text") if isinstance(val.get("Text"), str) else json.dumps(val)
            if isinstance(val, str):
                heads.setdefault(nome.lower(), val)
    return {
        "ok": True,
        "account": account,
        "id": mid,
        "subject": heads.get("subject", ""),
        "from": _addr(heads.get("from", "")),
        "to": _addr(heads.get("to", "")),
        "date": _date(heads.get("date", "")),
        "text": texto or "",
        "html": html or "",
        "attachments": anexos,
    }


def _addr(val) -> str:
    """Header Address do himalaya (dict) ou string -> "Nome <email>"."""
    if not isinstance(val, str):
        val = json.dumps(val)
    try:
        obj = json.loads(val)
    except (ValueError, TypeError):
        return val[:200]
    try:
        lista = obj["Address"]["List"]
    except (KeyError, TypeError):
        return val[:200]
    out = []
    for a in lista or []:
        nome = a.get("name") or ""
        mail = a.get("address") or ""
        out.append(f"{nome} <{mail}>" if nome else mail)
    return ", ".join(out)[:300]


def _date(val) -> str:
    if not isinstance(val, str):
        val = json.dumps(val)
    try:
        d = json.loads(val)["DateTime"]
        dt = datetime(d["year"], d["month"], d["day"], d["hour"], d["minute"], d["second"])
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:  # noqa: BLE001
        return val[:100]


def delete(account: str, mid: str) -> dict:
    """Manda a mensagem pra lixeira (himalaya message delete)."""
    account, mid = _check(account, mid)
    _out, err, rc = _run(["-a", account, "message", "delete", mid], timeout=120)
    if rc != 0:
        raise RuntimeError((err or "").strip().splitlines()[-1] if err else "himalaya falhou")
    return {"ok": True, "account": account, "id": mid}


def _slug(texto: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")
    return s[:24].strip("-") or "conta"


def add_gmail(email: str, app_password: str, display_name: str = "") -> dict:
    """Adiciona uma conta Gmail (IMAP/SMTP com senha de app) ao himalaya."""
    email = (email or "").strip().lower()
    pw = re.sub(r"\s+", "", app_password or "")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[a-z]{2,}", email):
        raise ValueError("e-mail inválido")
    if not re.fullmatch(r"[a-z]{16}", pw):
        raise ValueError("senha de app inválida — são 16 letras (sem espaços)")
    if not email.endswith("@gmail.com") and not email.endswith("@googlemail.com"):
        raise ValueError("por enquanto só conta @gmail.com")

    existentes = accounts()
    # mesma conta já cadastrada?
    for a in existentes:
        bloco = _account_block(a)
        if bloco and re.search(rf'^email\s*=\s*"{re.escape(email)}"', bloco, re.M):
            raise ValueError("essa conta já está conectada")

    base = _slug(email.split("@")[0])
    nome = base
    n = 2
    while nome in existentes:
        nome = f"{base}-{n}"
        n += 1

    segredo = os.path.join(SECRETS, f"{nome}-gmail-app-password")
    fd = os.open(segredo, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(pw)

    display = (display_name or "").strip() or email.split("@")[0]
    bloco = f"""
# ------------------------------------------------------------------------------
# Himalaya — {email} (adicionada pelo QG em {datetime.now(BRT):%d/%m/%Y %H:%M} BRT)
# ------------------------------------------------------------------------------

[accounts.{nome}]
email = "{email}"
display-name = "{display.replace('"', "'")}"

imap.server = "imaps://imap.gmail.com:993"
imap.sasl.plain.username = "{email}"
imap.sasl.plain.password.command = ["cat", "{segredo}"]

smtp.server = "smtp://smtp.gmail.com:587"
smtp.starttls = true
smtp.sasl.plain.username = "{email}"
smtp.sasl.plain.password.command = ["cat", "{segredo}"]

mailbox.alias.inbox = "INBOX"
mailbox.alias.sent = "[Gmail]/Sent Mail"
mailbox.alias.drafts = "[Gmail]/Drafts"
mailbox.alias.trash = "[Gmail]/Trash"
"""
    try:
        original = open(CONFIG_PATH, encoding="utf-8").read()
    except OSError:
        original = ""
    with open(CONFIG_PATH, "a", encoding="utf-8") as fh:
        fh.write(bloco)

    # prova de vida: tenta listar 1 envelope
    out, err, rc = _run(["-a", nome, "envelope", "list", "--json", "-s", "1"], timeout=120)
    if rc != 0:
        # rollback exato: volta o config ao conteúdo anterior e apaga o segredo
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
                fh.write(original)
        except OSError:
            pass
        try:
            os.remove(segredo)
        except OSError:
            pass
        detalhe = (err or "").strip().splitlines()[-1] if err else "himalaya recusou"
        raise ValueError(f"a conta não conectou — confere a senha de app ({detalhe})")
    return {"ok": True, "account": nome, "email": email}


def _account_block(name: str) -> str:
    try:
        texto = open(CONFIG_PATH, encoding="utf-8").read()
    except OSError:
        return ""
    m = re.search(rf"^\[accounts\.{re.escape(name)}\]\s*$.*?(?=^\[accounts\.|\Z)", texto,
                  re.M | re.S)
    return m.group(0) if m else ""
