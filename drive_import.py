#!/usr/bin/env python3
"""QG — importa fotos do Google Drive pro mídia kit.

Uso (depois de autorizar o escopo drive.readonly no login do QG):

    python drive_import.py pastas            # só lista pastas e contagens
    python drive_import.py listar [--pasta ID]
    python drive_import.py importar [--pasta ID] [--limite 400] [--sem-site]

Dedupe por sha256: foto que já está no kit não entra de novo.
Só stdlib.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import auth  # noqa: E402
import mediakit  # noqa: E402

DRIVE = "https://www.googleapis.com/drive/v3"
FOLDER_MIME = "application/vnd.google-apps.folder"
IMAGE_MIME_PREFIX = "image/"
MAX_BYTES = 40 * 1024 * 1024


def token() -> str:
    tok = auth.access_token()
    if not tok:
        raise SystemExit("sem token do Google — entre no QG com Google primeiro")
    return tok


def _get(url: str, tok: str, raw: bool = False):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = resp.read()
    return data if raw else json.loads(data or b"{}")


def listar(q: str, tok: str, limit: int = 1000) -> list[dict]:
    out, page = [], None
    while True:
        params = {"q": q, "fields": "nextPageToken,files(id,name,mimeType,size,modifiedTime,parents)",
                  "pageSize": "200"}
        if page:
            params["pageToken"] = page
        try:
            data = _get(f"{DRIVE}/files?" + urllib.parse.urlencode(params), tok)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:300]
            raise SystemExit(f"Drive recusou ({exc.code}): {body}") from exc
        out.extend(data.get("files") or [])
        page = data.get("nextPageToken")
        if not page or len(out) >= limit:
            break
    return out[:limit]


def pastas(tok: str) -> None:
    folders = listar(f"mimeType = '{FOLDER_MIME}' and trashed = false", tok, 400)
    print(f"{len(folders)} pasta(s):")
    for f in sorted(folders, key=lambda x: x["name"].lower()):
        try:
            n = len(listar(f"'{f['id']}' in parents and trashed = false", tok, 1000))
        except SystemExit:
            n = -1
        print(f"  {n:4d} itens  {f['name']}  ({f['id']})")


def listar_imagens(tok: str, folder: str = "") -> list[dict]:
    q = f"mimeType contains '{IMAGE_MIME_PREFIX}' and trashed = false"
    if folder:
        q += f" and '{folder}' in parents"
    files = listar(q, tok, 3000)
    files = [f for f in files if not f["name"].lower().endswith((".gif",))]
    files.sort(key=lambda f: f.get("modifiedTime") or "", reverse=True)
    return files


def importar(tok: str, folder: str, limite: int, com_site: bool) -> None:
    files = listar_imagens(tok, folder)[:limite]
    print(f"{len(files)} imagem(ns) candidata(s)")
    dest = os.path.join(mediakit.MEDIAKIT_DIR, "fotos")
    os.makedirs(dest, exist_ok=True)
    salvos = pulados = erros = 0
    for f in files:
        size = int(f.get("size") or 0)
        if size and size > MAX_BYTES:
            pulados += 1
            continue
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", f["name"]).strip("-").lower() or (f["id"] + ".jpg")
        if not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".avif")):
            name += ".jpg"
        path = os.path.join(dest, name)
        if os.path.exists(path):
            pulados += 1
            continue
        try:
            raw = _get(f"{DRIVE}/files/{f['id']}?alt=media", tok, raw=True)
        except Exception as exc:  # noqa: BLE001
            erros += 1
            print("  erro", f["name"], exc)
            continue
        with open(path + ".part", "wb") as fh:
            fh.write(raw)
        os.replace(path + ".part", path)
        salvos += 1
    print(f"baixadas {salvos} · puladas {pulados} · erros {erros}")

    out = mediakit.scan()
    print(f"registrados no kit: {len(out['added'])} novo(s), {len(out['duplicates'])} duplicado(s)")
    if not com_site and out["added"]:
        ids = [i["id"] for i in out["added"]]
        mediakit.set_site(False, ids=ids)
        print(f"{len(ids)} item(ns) marcados como 'fora do site'")
    for it in out["added"][:15]:
        print("  +", it["id"], it["file"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pastas", "listar", "importar"])
    ap.add_argument("--pasta", default="")
    ap.add_argument("--limite", type=int, default=400)
    ap.add_argument("--sem-site", action="store_true")
    args = ap.parse_args()
    tok = token()
    if args.cmd == "pastas":
        pastas(tok)
    elif args.cmd == "listar":
        for f in listar_imagens(tok, args.pasta)[:60]:
            print(f"{int(f.get('size') or 0)//1024:6d} KB  {f['name']}")
    else:
        importar(tok, args.pasta, args.limite, not args.sem_site)


if __name__ == "__main__":
    main()
