#!/usr/bin/env python3
"""QG — coletor de dados.

Monta um snapshot JSON com tudo que o app mostra, reaproveitando o que o Hermes
já tem (nada de reimplementar clima, ciclo ou astro):

  clima + rotas .... /opt/data/daily/sources.py + briefing.wardrobe()
  agenda ........... Google Calendar REST (mesmo token OAuth do Hermes)
  ciclo ............ /opt/data/health/scripts/cycle.py
  astro/lua ........ /opt/data/health/scripts/astro.py
  todo ............. /opt/data/tasks/ana-todo.md
  e-mails .......... himalaya --json (mesmas contas do digest)
  whatsapp ......... /opt/data/whatsapp-inbox/messages.jsonl

Cada seção falha isolada: se o WhatsApp não ler, o resto sai igual.
Grava atômico em data/snapshot.json.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import auth  # noqa: E402  (token do Google que o QG guarda)
DATA_DIR = os.environ.get("QG_DATA_DIR", os.path.join(HERE, "data"))
SNAPSHOT = os.path.join(DATA_DIR, "snapshot.json")
DATA_ROOT = os.environ.get("QG_HERMES_DATA", "/opt/data")
DAILY = os.environ.get("QG_DAILY_DIR", os.path.join(DATA_ROOT, "daily"))
HEALTH_SCRIPTS = os.environ.get("QG_HEALTH_SCRIPTS", os.path.join(DATA_ROOT, "health", "scripts"))
TODO_FILE = os.environ.get("QG_TODO_FILE", os.path.join(DATA_ROOT, "tasks", "ana-todo.md"))
CHECKED_DIR = os.environ.get("QG_CHECKED_DIR", os.path.join(DATA_ROOT, "tasks", "checked"))
WA_FILE = os.environ.get("QG_WA_FILE", os.path.join(DATA_ROOT, "whatsapp-inbox", "messages.jsonl"))

BRT = timezone(timedelta(hours=-3))
WEEKDAY_FULL = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
                "sexta-feira", "sábado", "domingo"]
WEEKDAY_SHORT = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
CAL_DAYS = 62          # janela carregada (mês atual + 2): lista, semana e mês usam isso
EMAIL_HOURS = 24
WA_HOURS = 24
WA_STALE_HOURS = 6     # 1:1 parado há mais que isso = esperando resposta
WA_TAIL_BYTES = 6_000_000

PHASE_LABEL = {"menstrual": "Menstrual", "folicular": "Folicular",
               "ovulatória": "Ovulatória", "lútea": "Lútea"}
PHASE_EMOJI = {"menstrual": "🩸", "folicular": "🌱", "ovulatória": "🥚", "lútea": "🌙"}

errors: list[dict] = []


def fail(section: str, exc: Exception | str) -> None:
    errors.append({"section": section, "error": str(exc)[:300]})


# --------------------------------------------------------------------- módulos
def _load_module(alias: str, path: str):
    spec = importlib.util.spec_from_file_location(alias, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def daily_modules():
    if DAILY not in sys.path:
        sys.path.insert(0, DAILY)
    import sources  # noqa: WPS433
    briefing = _load_module("qg_briefing", os.path.join(DAILY, "briefing.py"))
    return sources, briefing


# ------------------------------------------------------------------------- util
def iso(d: datetime | date | None) -> str | None:
    if d is None:
        return None
    if isinstance(d, datetime):
        return d.astimezone(BRT).isoformat(timespec="seconds")
    return d.isoformat()


def dshort(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}"


def hhmm(s: str | None) -> str:
    return s or ""


def now_brt() -> datetime:
    return datetime.now(BRT)


def greeting_for(hour: int) -> str:
    if hour < 5:
        return "Boa madrugada"
    if hour < 12:
        return "Bom dia"
    if hour < 18:
        return "Boa tarde"
    return "Boa noite"


# ---------------------------------------------------------------------- clima
def build_weather(sources, briefing, cfg: dict) -> dict:
    wx = sources.weather(cfg["home"]["lat"], cfg["home"]["lon"], cfg.get("tz"))
    rain_from, rain_peak, rain_to = sources.rain_window(wx)
    cur = wx.get("current", {})
    daily = wx.get("daily", {})
    hourly = wx.get("hourly", {})

    def first(key):
        arr = daily.get(key) or [None]
        return arr[0]

    hours = []
    now = now_brt()
    times = hourly.get("time") or []
    for i, stamp in enumerate(times):
        try:
            h_dt = datetime.fromisoformat(stamp).replace(tzinfo=BRT)
        except ValueError:
            continue
        if h_dt < now.replace(minute=0, second=0, microsecond=0) or len(hours) >= 14:
            continue
        hours.append({
            "h": h_dt.strftime("%Hh"),
            "t": round((hourly.get("temperature_2m") or [None] * (i + 1))[i] or 0),
            "rain": round((hourly.get("precipitation_probability") or [0] * (i + 1))[i] or 0),
            "code": (hourly.get("weather_code") or [0] * (i + 1))[i],
            "label": sources.wmo_label((hourly.get("weather_code") or [0] * (i + 1))[i]),
        })

    wardrobe = []
    try:
        wardrobe = briefing.wardrobe(wx, cfg, rain_from, rain_peak, rain_to)
    except Exception as exc:  # noqa: BLE001
        fail("wardrobe", exc)

    return {
        "ok": True,
        "place": "São Paulo",
        "now": round(cur.get("temperature_2m") or 0),
        "feels": round(cur.get("apparent_temperature") or 0),
        "label": sources.wmo_label(cur.get("weather_code")),
        "tmax": round(first("temperature_2m_max") or 0),
        "tmin": round(first("temperature_2m_min") or 0),
        "uv": round(first("uv_index_max") or 0),
        "rain": {"from": rain_from, "to": rain_to, "peak": rain_peak,
                 "sum": round(float(first("precipitation_sum") or 0), 1)},
        "sunrise": (first("sunrise") or "")[11:16],
        "sunset": (first("sunset") or "")[11:16],
        "wind": round(cur.get("wind_speed_10m") or 0),
        "humidity": round(cur.get("relative_humidity_2m") or 0),
        "hourly": hours,
        "wardrobe": wardrobe,
    }


# --------------------------------------------------------------------- agenda
def _looks_online(loc: str) -> bool:
    t = (loc or "").lower()
    return any(k in t for k in ("zoom", "meet", "online", "remoto", "google meet", "teams"))


def calendar_range(token: str, start: datetime, end: datetime, sources=None) -> list[dict]:
    """Eventos num intervalo — mesma leitura do sources.calendar_events, só que ampliada."""
    import urllib.parse
    import urllib.request
    if sources is None:                     # sem o módulo, cai num heurístico simples
        try:
            import sources as sources  # noqa: F811
        except Exception:  # noqa: BLE001
            sources = None
    params = {
        "timeMin": start.isoformat(), "timeMax": end.isoformat(),
        "singleEvents": "true", "orderBy": "startTime", "maxResults": "250",
        "timeZone": "America/Sao_Paulo",
    }
    url = ("https://www.googleapis.com/calendar/v3/calendars/primary/events?"
           + urllib.parse.urlencode(params))
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))

    out = []
    for item in data.get("items", []):
        if item.get("status") == "cancelled" or item.get("transparency") == "transparent":
            continue
        s, e = item.get("start", {}), item.get("end", {})
        all_day = "date" in s and "dateTime" not in s
        if all_day:
            sd = datetime.fromisoformat(s["date"] + "T00:00:00").replace(tzinfo=BRT)
            ed = datetime.fromisoformat((e.get("date") or s["date"]) + "T00:00:00").replace(tzinfo=BRT)
        else:
            sd = datetime.fromisoformat(s["dateTime"].replace("Z", "+00:00")).astimezone(BRT)
            ed = datetime.fromisoformat(e["dateTime"].replace("Z", "+00:00")).astimezone(BRT)
        loc = (item.get("location") or "").strip()
        out.append({
            "id": item.get("id") or "",
            "recurring_id": item.get("recurringEventId") or "",
            "title": item.get("summary") or "(sem título)",
            "start": sd, "end": ed, "all_day": all_day,
            "day": sd.date().isoformat(),
            "location": loc,
            "online": (sources.is_online(loc, bool(item.get("hangoutLink")))
                       if sources else _looks_online(loc)),
            "hangout": item.get("hangoutLink") or "",
            "calendar": item.get("organizer", {}).get("email", "") or "",
        })
    return out


def route_for(sources, cfg: dict, ev: dict, key: str) -> dict | None:
    """Rota estruturada (melhor modo + hora de sair) para um evento presencial."""
    if not key:
        return None
    origin = f'{cfg["home"]["lat"]},{cfg["home"]["lon"]}'
    buffer_min = int(cfg.get("leave_buffer_min", 10))
    get_ready = int(cfg.get("get_ready_min", 30))
    results = {}
    for mode in cfg.get("modes", ["driving", "transit", "walking"]):
        r = sources.best_route(origin, ev["location"], mode, key, ev["start"], buffer_min)
        if r.get("ok"):
            results[mode] = r
    if not results:
        return None
    best_mode = min(results, key=lambda m: results[m]["duration_s"])
    best = results[best_mode]
    icon, label = sources.MODE_LABEL[best_mode]
    steps = []
    for s in (best.get("transit") or []):
        if "line" in s:
            steps.append(f"{s['line']} ({s.get('vehicle', '').lower()}) {s['from']} "
                         f"{s.get('depart', '')} → {s['to']} {s.get('arrive', '')}".strip())
        elif (s.get("walk_m") or 0) >= 200:
            steps.append(f"a pé {round(s['walk_m'] / 1000, 1)} km")
    return {
        "mode": best_mode, "icon": icon, "label": label,
        "minutes": max(1, round(best["duration_s"] / 60)),
        "has_traffic": bool(best.get("has_traffic")),
        "leave_at": iso(best["leave_at"]),
        "ready_at": iso(best["leave_at"] - timedelta(minutes=get_ready)),
        "arrive_by": iso(ev["start"]),
        "steps": steps,
        "alternatives": [
            {"mode": m, "icon": sources.MODE_LABEL[m][0], "label": sources.MODE_LABEL[m][1],
             "minutes": max(1, round(r["duration_s"] / 60))}
            for m, r in sorted(results.items(), key=lambda kv: kv[1]["duration_s"])
        ],
    }


def build_agenda(sources, cfg: dict, key: str) -> dict:
    today = now_brt()
    # começa no dia 1º do mês: a view de mês precisa dos dias que já passaram
    start = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=CAL_DAYS)
    token = auth.access_token()
    if not token:
        raise RuntimeError("sem token do Google Calendar (faça login no QG)")
    events = calendar_range(token, start, end, sources)

    routes = {}
    for ev in events:
        if ev["all_day"] or not ev["location"] or ev["online"]:
            continue
        if ev["end"] < today:
            continue
        if ev["start"] > today + timedelta(days=1):
            continue
        try:
            routes[id(ev)] = route_for(sources, cfg, ev, key)
        except Exception as exc:  # noqa: BLE001
            fail("rotas", exc)
        if len(routes) >= 4:   # custo da Directions API
            break

    try:                        # quem da agenda já virou tarefa do Notion
        import calendar_bridge  # noqa: PLC0415
        imported = calendar_bridge.imported_events()
        # eventos que o próprio QG criou a partir de uma tarefa não entram na
        # agenda de novo: a tarefa já aparece como chip (senão vira duplicata)
        own_events = set(calendar_bridge.links().get("tasks", {}).values())
    except Exception:  # noqa: BLE001
        imported = {}
        own_events = set()
        calendar_bridge = None

    def slim(ev: dict) -> dict:
        key = str(ev.get("recurring_id") or ev.get("id") or "")
        kind = "tarefa"
        if calendar_bridge is not None:
            try:
                kind = calendar_bridge.kind_for(ev)
            except Exception:  # noqa: BLE001
                kind = "tarefa"
        return {
            "id": ev.get("id") or "", "recurring_id": ev.get("recurring_id") or "",
            "task_id": (imported.get(key) or {}).get("task_id"),
            "kind": kind,
            "title": ev["title"],
            "start": iso(ev["start"]), "end": iso(ev["end"]),
            "hm": "" if ev["all_day"] else f"{ev['start']:%H:%M}",
            "hm_end": "" if ev["all_day"] else f"{ev['end']:%H:%M}",
            "day": ev["day"], "all_day": ev["all_day"],
            "location": ev["location"], "online": ev["online"], "hangout": ev["hangout"],
            "past": ev["end"] < now_brt(),
            "route": routes.get(id(ev)),
        }

    events = [e for e in events if e.get("id") not in own_events]

    days = []
    for i in range(CAL_DAYS):
        d = (start + timedelta(days=i)).date()
        day_events = [e for e in events if e["day"] == d.isoformat()]
        days.append({
            "date": d.isoformat(), "dow": WEEKDAY_SHORT[d.weekday()], "dm": dshort(d),
            "is_today": d == today.date(), "is_weekend": d.weekday() >= 5,
            "events": [slim(e) for e in day_events],
        })

    today_events = [e for e in events if e["day"] == today.date().isoformat()]
    upcoming = [e for e in today_events if e["end"] >= now_brt()]
    next_ev = upcoming[0] if upcoming else None
    return {
        "ok": True,
        "days": days,
        "today": {"events": [slim(e) for e in today_events], "count": len(today_events)},
        "next": slim(next_ev) if next_ev else None,
        "total": len(events),
    }


# ------------------------------------------------------------------- ciclo
def build_cycle() -> dict:
    mod = _load_module("qg_cycle", os.path.join(HEALTH_SCRIPTS, "cycle.py"))
    d = mod._load()  # noqa: SLF001
    today = date.today()
    c = mod.compute(d, today)
    if c.get("empty"):
        return {"ok": False, "empty": True}

    periods = []
    for p in d.get("periods", []):
        try:
            s = mod.parse_date(p["start"])
            e = mod.parse_date(p["end"]) if p.get("end") else None
        except Exception:  # noqa: BLE001
            continue
        periods.append({"start": s.isoformat(), "end": iso(e) if e else None,
                        "len": ((e - s).days + 1) if e else None,
                        "label": dshort(s)})

    symptoms = []
    for s in d.get("symptoms", [])[-40:]:
        symptoms.append({"date": s.get("date"), "tags": s.get("tags") or [],
                         "raw": (s.get("raw") or "")[:200], "energy": s.get("energy")})

    try:
        report_text = mod.report(d, today)
    except Exception as exc:  # noqa: BLE001
        fail("ciclo_report", exc)
        report_text = ""

    try:
        patterns = mod.symptom_patterns(d)
    except Exception:  # noqa: BLE001
        patterns = []

    phase = c["phase"]

    # subfase hormonal (base do gráfico e do texto do relatório)
    subfase = {}
    try:
        sp_key = mod.subphase(c["day"], c["period_len"], c["ovulation_day"])
        sp = mod.SUBPHASES[sp_key]
        subfase = {
            "key": sp_key, "nome": sp["nome"],
            "hormonios": [{"name": n, "level": lvl, "note": note}
                          for n, lvl, note in sp["hormonios"]],
            "corpo": sp["corpo"], "muco": sp["muco"],
        }
    except Exception as exc:  # noqa: BLE001
        fail("ciclo_subfase", exc)

    # sintomas que ela registrou NA FASE ATUAL (nada das outras fases)
    phase_symptoms = []
    try:
        st = mod.cycle_stats(d)
        by_tag: dict[str, dict] = {}
        for s in d.get("symptoms", []):
            try:
                sd = mod.parse_date(s["date"])
            except Exception:  # noqa: BLE001
                continue
            prev = [x for x in st["starts"] if x <= sd]
            if not prev:
                continue
            cday = (sd - prev[-1]).days + 1
            ph = mod.phase_for(cday, st["period_len"],
                               max(8, st["cycle_len"] - st["luteal_len"]), st["cycle_len"])
            if ph != phase:
                continue
            for tag in (s.get("tags") or []):
                slot = by_tag.setdefault(tag, {"days": set(), "cdays": []})
                if sd in slot["days"]:
                    continue
                slot["days"].add(sd)
                slot["cdays"].append(cday)
        for tag, slot in by_tag.items():
            cdays = slot["cdays"]
            phase_symptoms.append({
                "tag": tag, "count": len(slot["days"]),
                "avg_day": round(sum(cdays) / len(cdays)),
                "days": sorted(slot["days"].isoformat() for _ in [0]) if False else len(cdays),
            })
        phase_symptoms.sort(key=lambda x: (-x["count"], x["tag"]))
    except Exception as exc:  # noqa: BLE001
        fail("ciclo_sintomas_fase", exc)

    return {
        "ok": True, "empty": False,
        "day": c["day"], "phase": phase,
        "subphase": subfase,
        "phase_symptoms": phase_symptoms,
        "phase_label": PHASE_LABEL.get(phase, phase),
        "phase_emoji": PHASE_EMOJI.get(phase, "🌸"),
        "cycle_len": c["cycle_len"], "period_len": c["period_len"],
        "luteal_len": c["luteal_len"], "source": c.get("source"),
        "cycle_start": iso(c["cycle_start"]),
        "next_period": iso(c["next_period"]),
        "next_period_label": dshort(c["next_period"]),
        "days_to_period": c["days_to_period"],
        "ovulation": iso(c["ovulation"]),
        "ovulation_label": dshort(c["ovulation"]),
        "ovulation_day": c["ovulation_day"],
        "days_since_ovulation": c["days_since_ovulation"],
        "fertile": {"from": iso(c["fertile"][0]), "to": iso(c["fertile"][1]),
                    "from_label": dshort(c["fertile"][0]),
                    "to_label": dshort(c["fertile"][1]),
                    "active": c["fertile"][0] <= today <= c["fertile"][1]},
        "pms": {"from": iso(c["pms"][0]), "to": iso(c["pms"][1]),
                "from_label": dshort(c["pms"][0]), "to_label": dshort(c["pms"][1]),
                "active": c["pms"][0] <= today <= c["pms"][1]},
        "overdue": c.get("overdue", 0),
        "periods": periods,
        "intervals": c.get("intervals") or [],
        "symptoms": symptoms,
        "patterns": patterns,
        "report_text": report_text,
        "updated": d.get("updated"),
    }


def cycle_calendar_overlay(cycle: dict) -> dict:
    """Datas previstas para pintar na agenda."""
    if not cycle.get("ok"):
        return {}
    return {
        "period_start": cycle["next_period"][:10],
        "period_days": cycle["period_len"],
        "fertile_from": cycle["fertile"]["from"][:10],
        "fertile_to": cycle["fertile"]["to"][:10],
        "pms_from": cycle["pms"]["from"][:10],
        "pms_to": cycle["pms"]["to"][:10],
        "ovulation": cycle["ovulation"][:10],
    }


# --------------------------------------------------------------------- astro
def build_astro() -> dict:
    mod = _load_module("qg_astro", os.path.join(HEALTH_SCRIPTS, "astro.py"))
    prof = mod.load_profile()
    today = date.today()
    jd0 = mod.jd_from_local(datetime(today.year, today.month, today.day))
    pname, pemoji, elong, illum = mod.phase_info(jd0 + 0.5)
    moon_l, _ = mod.lon(jd0 + 0.5, mod.swe.MOON)
    nf = mod.find_phase(jd0, 0.0)
    nfl = mod.find_phase(jd0, 180.0)
    upcoming = sorted((jd, nm) for jd, nm in ((nf, "Nova"), (nfl, "Cheia")) if jd > 0)

    per_day = []
    first = today.replace(day=1)
    for i in range(CAL_DAYS):
        dt = datetime(first.year, first.month, first.day) + timedelta(days=i)
        jd = mod.jd_from_local(dt.replace(hour=12))
        nm, em, _el, il = mod.phase_info(jd)
        per_day.append({"date": dt.date().isoformat(), "name": nm, "emoji": em,
                        "illum": round(il)})

    eclipses = []
    try:
        for e in mod.next_eclipses(jd0 - 1.5)[:3]:
            dt = mod.local_dt(e["jd"])
            eclipses.append({"kind": e["tipo"], "sub": e["subtipo"],
                             "date": dt.date().isoformat(), "dm": dshort(dt.date()),
                             "time": dt.strftime("%H:%M"),
                             "days": (dt.date() - today).days})
    except Exception as exc:  # noqa: BLE001
        fail("eclipses", exc)

    text = ""
    try:
        text = mod.report(None, prof)
    except Exception as exc:  # noqa: BLE001
        fail("astro_report", exc)

    # Lua e eclipses já aparecem em cartões próprios: o texto começa nos trânsitos.
    body = text
    for marker in ("⭐ **Trânsitos de hoje**", "Trânsitos de hoje"):
        idx = body.find(marker)
        if idx > 0:
            body = body[idx:]
            break

    # o cartão já tem título "Trânsitos de hoje": tira a linha repetida do report
    linhas = body.split("\n", 1)
    if len(linhas) == 2 and "Trânsitos de hoje" in linhas[0]:
        body = linhas[1].lstrip("\n")

    # posições dos planetas agora + o que cada um significa no signo em que está
    planets = []
    try:
        import astro_signs  # noqa: PLC0415
        jd_now = mod.jd_from_local(now_brt().replace(tzinfo=None))
        for name in astro_signs.ORDER:
            corpo = mod.BODY_BY_NAME[name]      # NÃO usar 'body': é o markdown dos trânsitos
            l, speed = mod.lon(jd_now, corpo)
            sign, deg = mod.sign_of(l)
            planets.append(astro_signs.planet_payload(name, sign, deg, speed < 0))
    except Exception as exc:  # noqa: BLE001
        fail("astro_planets", exc)

    return {
        "ok": bool(text),
        "planets": planets,
        "moon": {"name": pname, "emoji": pemoji, "illum": round(illum),
                 "sign": mod.fmt_pos(moon_l), "elong": round(elong, 1)},
        "next": [{"name": nm, "dm": dshort(mod.local_dt(jd).date()),
                  "date": mod.local_dt(jd).date().isoformat()} for jd, nm in upcoming],
        "per_day": per_day,
        "eclipses": eclipses,
        "text": text,
        "text_body": body,
    }


# ---------------------------------------------------------------------- todo
TODO_RE = re.compile(r"^\s*[-*]\s+\[(?P<mark>[ xX])\]\s+(?P<text>.+?)\s*$")


def _done_texts() -> set:
    """O que o Hermes já marcou como feito (checked/done-*.txt), em minusculas.

    O app so escreve `[x]` no .md; o Hermes so escreve no done-*.txt. Ler os dois
    evita o item aparecer aberto aqui depois de marcado no chat.
    """
    out = set()
    try:
        for name in sorted(os.listdir(CHECKED_DIR)):
            if not (name.startswith("done-") and name.endswith(".txt")):
                continue
            with open(os.path.join(CHECKED_DIR, name), encoding="utf-8") as fh:
                out |= {l.strip().lower() for l in fh if l.strip()}
    except OSError:
        pass
    return out


def build_todos_file() -> dict:
    """Leitor antigo do arquivo .md — só como fallback (o Notion é a fonte)."""
    import hashlib

    items = []
    done_txt = _done_texts()
    sections = []
    current = ""
    try:
        with open(TODO_FILE, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return {"ok": False, "items": [], "sections": [], "open": 0, "done": 0}
    for line in lines:
        head = re.match(r"^##\s+(?P<name>.+?)\s*$", line)
        if head:
            current = head.group("name").strip()
            if current not in sections:
                sections.append(current)
            continue
        m = TODO_RE.match(line)
        if not m:
            continue
        raw = m.group("text")
        text = re.sub(r"~~", "", raw).strip()
        done = m.group("mark").lower() == "x" or text.lower() in done_txt
        items.append({
            "id": hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10],
            "text": text, "done": done, "raw": raw, "section": current,
        })
    open_n = sum(1 for i in items if not i["done"])
    return {"ok": True, "items": items, "sections": sections,
            "open": open_n, "done": len(items) - open_n}


def build_todos() -> dict:
    """Tarefas abertas — vêm do Notion (TO DO / Kanban life).

    O `.md` deixou de ser a fonte: serve só de fallback quando o token do Notion
    falta ou a API falha, pra aba Tarefas nunca ficar vazia por engano.
    """
    try:
        import notion_todo  # noqa: PLC0415

        return notion_todo.build()
    except Exception as exc:  # noqa: BLE001
        data = build_todos_file()
        data = dict(data)
        data.setdefault("source", "arquivo")
        data.setdefault("notice", f"Notion indisponível ({exc}); mostrando o .md")
        return data


# ------------------------------------------------------------------- e-mails
def build_email(hours: float = EMAIL_HOURS) -> dict:
    try:
        mod = _load_module("qg_email", os.environ.get(
            "QG_EMAIL_SCRIPT", os.path.join(DATA_ROOT, "scripts", "email_digest_window.py")))
    except Exception as exc:  # noqa: BLE001
        fail("email", exc)
        return {"ok": False, "accounts": [], "items": []}

    exe = mod.resolve_himalaya()
    try:
        emails = mod.account_emails()
    except Exception:  # noqa: BLE001
        emails = {}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    accounts, all_items, errs = [], [], []
    for account in mod.enabled_accounts():
        envelopes, err = mod.fetch(exe, account)
        if err:
            errs.append(err)
            accounts.append({"name": account, "email": emails.get(account, account),
                             "ok": False, "count": 0, "unread": 0})
            continue
        rows = []
        for env in envelopes:
            dt = mod.parse(env.get("date"))
            if dt is None or dt < cutoff:
                continue
            frm = (env.get("from") or [{}])[0]
            # O himalaya v2 nem sempre devolve flags; só afirmamos "não lido"
            # quando existe flag explícita, senão fica desconhecido (None).
            flags = env.get("flags") or []
            names = {str(f.get("name") if isinstance(f, dict) else f).lower() for f in flags}
            names.discard("")
            if not names:
                unread = None
            else:
                unread = not ({"seen", "read", "\seen"} & names)
            subj = (env.get("subject") or "(sem assunto)").replace("\n", " ").strip()
            item = {
                "account": account,
                "account_email": emails.get(account, account),
                "id": str(env.get("id")),
                "from": frm.get("name") or frm.get("email") or "?",
                "addr": frm.get("email") or "",
                "subject": subj[:160],
                "time": dt.astimezone(BRT).isoformat(timespec="minutes"),
                "hm": dt.astimezone(BRT).strftime("%H:%M"),
                "day": dt.astimezone(BRT).strftime("%d/%m"),
                "unread": unread,
                "attach": bool(env.get("has-attachment")),
            }
            rows.append(item)
        rows.sort(key=lambda r: r["time"], reverse=True)
        all_items.extend(rows)
        known = [r for r in rows if r["unread"] is not None]
        accounts.append({"name": account, "email": emails.get(account, account),
                         "ok": True, "count": len(rows),
                         "unread": sum(1 for r in known if r["unread"]) if known else None,
                         "priority": account == "portellolabs"})
    order = {"portellolabs": 0, "gmail": 1, "hotmail": 2}
    accounts.sort(key=lambda a: order.get(a["name"], 9))
    all_items.sort(key=lambda r: r["time"], reverse=True)
    known = [r for r in all_items if r["unread"] is not None]
    return {
        "ok": True, "accounts": accounts, "items": all_items[:60],
        "total": len(all_items),
        "unread": sum(1 for r in known if r["unread"]) if known else None,
        "hours": hours, "errors": errs,
    }


# ------------------------------------------------------------------- whatsapp
def build_whatsapp(hours: float = WA_HOURS) -> dict:
    if not os.path.exists(WA_FILE):
        return {"ok": False, "chats": [], "pending": []}
    size = os.path.getsize(WA_FILE)
    with open(WA_FILE, "rb") as fh:
        if size > WA_TAIL_BYTES:
            fh.seek(size - WA_TAIL_BYTES)
            fh.readline()   # descarta linha partida
        raw = fh.read().decode("utf-8", "replace")

    now = time.time()
    cutoff = now - hours * 3600
    chats: dict[str, dict] = {}
    total = 0
    for line in raw.splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = (rec.get("ts") or 0) / 1000
        if ts < cutoff:
            continue
        total += 1
        key = rec.get("chat_id") or ""
        c = chats.setdefault(key, {
            "id": key, "name": rec.get("chat_name") or rec.get("sender_name") or "?",
            "group": bool(rec.get("is_group")), "count": 0,
            "last": "", "last_ts": 0, "last_from_me": True, "last_sender": "",
        })
        c["count"] += 1
        if ts > c["last_ts"]:
            text = (rec.get("text") or "").replace("\n", " ").strip()
            if rec.get("kind") and rec.get("kind") != "text":
                text = text or "[sem texto]"
            c["last"] = text[:220]
            c["last_ts"] = ts
            c["last_from_me"] = bool(rec.get("from_me"))
            c["last_sender"] = rec.get("sender_name") or ""

    lst = []
    for c in chats.values():
        dt = datetime.fromtimestamp(c["last_ts"], BRT)
        lst.append({
            "id": c["id"], "name": c["name"], "group": c["group"], "count": c["count"],
            "last": c["last"], "sender": c["last_sender"],
            "from_me": c["last_from_me"],
            "hm": dt.strftime("%H:%M") if dt.date() == now_brt().date() else dt.strftime("%d/%m %H:%M"),
            "ts": c["last_ts"],
            "waiting_h": round((now - c["last_ts"]) / 3600, 1),
        })
    lst.sort(key=lambda c: c["ts"], reverse=True)
    # Nome de DM sem chat_name/sender_name: quem resolve é o índice do zap.py
    # (mesma regra: nome > telefone > "contato …1234"), senão a Inbox mostrava "?".
    try:
        import zap as zap_mod
        for c in lst:
            if not c["name"] or c["name"] == "?":
                c["name"] = zap_mod.chat_name(c["id"]) or c["name"]
    except Exception as exc:  # noqa: BLE001
        print(f"[collector] nome do whatsapp falhou: {exc}")
    pending = [c for c in lst
               if not c["group"] and not c["from_me"] and c["waiting_h"] >= WA_STALE_HOURS]
    return {"ok": True, "chats": lst[:24], "pending": pending[:12],
            "total": total, "hours": hours,
            "chats_total": len(lst)}


# ------------------------------------------------------------------ snapshot
def build(hours_email: float = EMAIL_HOURS) -> dict:
    global errors
    errors = []
    t0 = time.time()
    now = now_brt()
    sources, briefing = daily_modules()
    cfg = briefing.load_config()

    snap: dict = {
        "generated_at": iso(now),
        "date": now.date().isoformat(),
        "date_label": f"{WEEKDAY_FULL[now.weekday()]}, {now.day:02d}/{now.month:02d}/{now.year}",
        "date_short": f"{WEEKDAY_SHORT[now.weekday()]}, {now.day:02d}/{now.month:02d}",
        "clock": now.strftime("%H:%M"),
        "greeting": f"{greeting_for(now.hour)}, Ana",
        "month": MONTHS[now.month - 1],
    }

    try:
        snap["weather"] = build_weather(sources, briefing, cfg)
    except Exception as exc:  # noqa: BLE001
        fail("clima", exc)
        snap["weather"] = {"ok": False}

    try:
        key = sources.read_secret(cfg["maps_key_file"])
    except Exception:  # noqa: BLE001
        key = os.environ.get("GOOGLE_MAPS_API_KEY", "")

    try:
        snap["agenda"] = build_agenda(sources, cfg, key)
    except Exception as exc:  # noqa: BLE001
        fail("agenda", exc)
        # Sem token do Google a agenda só existe depois do login: a UI mostra um
        # convite para entrar em vez de um erro feio.
        needs_login = not auth.access_token()
        snap["agenda"] = {"ok": False, "needs_login": needs_login, "days": [],
                          "today": {"events": [], "count": 0}, "next": None}

    try:
        snap["cycle"] = build_cycle()
    except Exception as exc:  # noqa: BLE001
        fail("ciclo", exc)
        snap["cycle"] = {"ok": False}

    try:
        snap["astro"] = build_astro()
    except Exception as exc:  # noqa: BLE001
        fail("astro", exc)
        snap["astro"] = {"ok": False}

    snap["cycle_overlay"] = cycle_calendar_overlay(snap.get("cycle") or {})

    try:
        snap["todos"] = build_todos()
    except Exception as exc:  # noqa: BLE001
        fail("todo", exc)
        snap["todos"] = {"ok": False, "items": [], "open": 0, "done": 0}

    try:
        snap["email"] = build_email(hours_email)
    except Exception as exc:  # noqa: BLE001
        fail("email", exc)
        snap["email"] = {"ok": False, "accounts": [], "items": [], "total": 0, "unread": 0}

    try:
        snap["whatsapp"] = build_whatsapp()
    except Exception as exc:  # noqa: BLE001
        fail("whatsapp", exc)
        snap["whatsapp"] = {"ok": False, "chats": [], "pending": [], "total": 0}

    snap["errors"] = errors
    snap["build_seconds"] = round(time.time() - t0, 1)
    return snap


def save(snap: dict) -> str:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = SNAPSHOT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False)
    os.replace(tmp, SNAPSHOT)
    return SNAPSHOT


def load() -> dict | None:
    try:
        with open(SNAPSHOT, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def refresh() -> dict:
    snap = build()
    save(snap)
    return snap


if __name__ == "__main__":
    s = build()
    path = save(s)
    print(f"snapshot {path} · {s['build_seconds']}s · {len(json.dumps(s))} bytes")
    if s["errors"]:
        for e in s["errors"]:
            print(f"  ! {e['section']}: {e['error']}")
