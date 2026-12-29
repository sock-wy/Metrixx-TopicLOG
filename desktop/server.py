"""Topic Log desktop app: a local server that pulls the data on a timer and serves the dashboard.

Data and settings live in ~/Library/Application Support/TopicLog/ (macOS) or %APPDATA%/TopicLog/ (Windows).
The window is a native pywebview window when available, otherwise a Chrome / Edge app window, otherwise the
default browser. On Windows the app is one TopicLog.exe (PyInstaller, desktop/windows/); an Adanos key can sit
next to it in settings.default.json.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

APP = pathlib.Path(__file__).resolve().parent  # inside TopicLog.exe this is the unpacked bundle
sys.path.insert(0, str(APP))
WINDOWS = sys.platform == "win32"
EXE_DIR = pathlib.Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else APP
SERVER = os.environ.get("TOPICLOG_SERVER") == "1"  # running on a server (Coolify / Docker): no window, password, Drive sync
if SERVER:
    SUP = pathlib.Path(os.environ.get("TOPICLOG_HOME", "/data/app"))
elif WINDOWS:
    SUP = pathlib.Path(os.environ.get("APPDATA") or pathlib.Path.home() / "AppData" / "Roaming") / "TopicLog"
else:
    SUP = pathlib.Path.home() / "Library" / "Application Support" / "TopicLog"
DATA = SUP / "data"
SETTINGS = SUP / "settings.json"
WEB = APP / "web"


def _edition():
    """"customer" when an edition.json saying so sits in the app folder or next to the .exe; else "beta"."""
    for d in (APP, EXE_DIR):
        try:
            e = json.loads((pathlib.Path(d) / "edition.json").read_text()).get("edition")
            if e:
                return str(e)
        except Exception:
            pass
    return "beta"


EDITION = _edition()
DATASETS = ["topic_log", "score_history", "daily_log", "runs", "adanos_daily", "symbol_appendix", "market_data",
            "us_stocks", "earnings_calendar", "us_movers", "polymarket", "crypto_spot", "events",
            "kalshi_perps", "venue_appendix", "sectors", "news", "briefing", "claude_digest", "rank_changes"]
# Pull schedule (v1.0, Nov 8): times of day in Chicago time, set in the app (Schedule…). 17:00 CT (= 18:00 ET; 15:15 CT before Dec 30) is the
# pick of record and cannot be removed. A changed schedule starts from the next time; a time missed while the
# computer slept runs on wake.
TZ_NAME = "America/Chicago"
PICK_SLOT = "17:00"  # 5 PM CT (18:00 ET) since Dec 30; 15:15 CT before
DEFAULT_SCHEDULE = [{"t": "05:00", "on": True}, {"t": PICK_SLOT, "on": True}]
MAX_SLOTS, MIN_GAP_MIN = 6, 30
DEFAULT_SETTINGS = {"adanos_key": "", "schedule": DEFAULT_SCHEDULE, "weekdays_only": False, "schedule_set_at": None}
INTERVAL_V = 4  # v4: the schedule replaces the interval menu; older settings move to the default schedule once

VERSION = "1.5"

DATA.mkdir(parents=True, exist_ok=True)
_ver = SUP / "version"
_old = _ver.read_text().strip() if _ver.exists() else None


def _last_ts(folder):
    try:
        return json.loads((folder / "runs.json").read_text())[-1].get("run_ts") or ""
    except Exception:
        return ""


if (APP / "seed").exists() and (not any(DATA.glob("*.json")) or _last_ts(APP / "seed") > _last_ts(DATA)):
    # first start, or the pull shipped with the app is newer than the data on this Mac: begin from it.
    # Never replace newer local data (and its history) on an update.
    for p in (APP / "seed").glob("*.json"):
        shutil.copy(p, DATA / p.name)
_ver.write_text(VERSION)

import episode  # noqa: E402  (MYCAST episodes: draft -> approve -> MP3)
try:
    from mp4gen import pipeline as mp4  # noqa: E402  (Generating MP4: script + MP3 -> scene images -> Shotstack -> MP4)
    from mp4gen import util as mp4util  # noqa: E402
except Exception:  # an older bundle without the package
    mp4 = mp4util = None
try:
    from mp4gen import maker as mkr  # noqa: E402  (MP4 Maker: HTML / PDF / MP3 + script -> narrated MP4)
except Exception:
    mkr = None
_mp4_busy = {}


def _rj(p):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def _publish_job(d, text, body, keys):
    """Publish info for a video job (Generating MP4): Claude writes it, or a person's edits are saved. Kept in publish.json."""
    if body.get("save"):
        m = publish.check({**(_rj(d / "publish.json") or {}), "title": body.get("title"), "description": body.get("description"),
                           "summary": body.get("summary") if body.get("summary") is not None else (_rj(d / "publish.json") or {}).get("summary")})
    else:
        m = publish.meta(text, keys)
    (d / "publish.json").write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"publish": m}


def _topic_publish(topic):
    """The newest episode of this topic that has publish info (shown on its topic card)."""
    for e in episode.listing():
        if e.get("topic") == topic and (e.get("publish") or {}).get("title"):
            try:
                return episode.load(e["id"]).get("publish")
            except Exception:
                return None
    return None


import supercast as sc  # noqa: E402  (Supercast: check what is not uploaded; upload through a browser window)
import publish  # noqa: E402  (summary + title + description for Supercast, from a script or a transcript)
import topiccard  # noqa: E402  (Apps → Topic card: one topic as an HTML card or an Excel workbook)
episode.init(SUP, DATA, APP, EXE_DIR)
import stories  # noqa: E402  (Stories: Claude reranks the whole pull into story cards; ideas; text-only chat)
stories.init(SUP, DATA, APP)
import watch  # noqa: E402  (viewing page + share link for each finished MP4)
import usage  # noqa: E402  (Support > Tokens & credits: every paid API call, its units and cost)
usage.install(DATA, SETTINGS)


def load_settings():
    s = dict(DEFAULT_SETTINGS)
    for f in (APP / "settings.default.json", EXE_DIR / "settings.default.json"):
        try:  # defaults shipped with the app (the Adanos key the user provided); on Windows, next to the .exe
            s.update(json.loads(f.read_text(encoding="utf-8-sig")))
        except Exception:
            pass
    try:
        saved = json.loads(SETTINGS.read_text())
        if saved.get("interval_v", 1) < INTERVAL_V:
            saved.pop("interval_min", None)
            saved.update(schedule=DEFAULT_SCHEDULE, interval_v=INTERVAL_V)
            save_settings(saved)
        s.update({k: v for k, v in saved.items() if v not in (None, "")})
    except Exception:
        pass
    return s


def save_settings(s):
    SETTINGS.write_text(json.dumps(s, indent=1))
    try:
        os.chmod(SETTINGS, 0o600)
    except OSError:
        pass


watch.init(SETTINGS, {"c": lambda: out_dir("episodes"), "n": lambda: out_dir("videos")})

state = {"running": False, "last_run": None, "last_ok": None, "error": None, "next_run": None, "summary": None}
lock = threading.Lock()
wake = threading.Event()


def last_run_from_disk():
    try:
        runs = json.loads((DATA / "runs.json").read_text())
        return runs[-1]
    except Exception:
        return None


# ------------------------------------------------------------------ the data folder on the Desktop
def _desktop():
    home = pathlib.Path.home()
    for d in (home / "Desktop", home / "OneDrive" / "Desktop"):
        if d.is_dir():
            return d
    return home


OUT = pathlib.Path(os.environ.get("TOPICLOG_OUT", "/data/Topic Log Data")) if SERVER else _desktop() / "Topic Log Data"  # everything Topic Log produces, by kind; never inside the app's folder
SUBDIRS = ("daily", "rank_history", "digests", "audio", "scripts", "exports", "cards")
OLD_DESKTOP = _desktop() / "TopicLog"  # v0.9 copied the daily files to ~/Desktop/TopicLog/daily/


def out_dir(kind):
    d = OUT / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


episode.OUT_DIR = out_dir  # episodes put MP3s in Topic Log Data/audio and scripts in Topic Log Data/scripts


def _note(msg):
    try:
        with open(SUP / "last_error.txt", "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except Exception:
        pass


def _stamp(run_ts):
    from dashboard import rankhist
    return rankhist.to_ct(run_ts).replace(" ", "_").replace(":", "") + "CT"


def save_outputs(row):
    """After a pull: the day's Topic Log, this pull's full ranking and its digest go to the data folder."""
    try:
        from dashboard import rankhist
        name = (row or {}).get("daily_file")
        if name and (DATA / "daily" / name).exists():
            shutil.copy(DATA / "daily" / name, out_dir("daily") / name)
        rows = json.loads((DATA / "topic_log.json").read_text())
        run_ts = rows[0]["run_ts"] if rows else (row or {}).get("run_ts")
        if run_ts:
            snap = rankhist.snapshot(run_ts, rows)
            (out_dir("rank_history") / f"rank_{_stamp(run_ts)}.json").write_text(json.dumps(snap, indent=1), encoding="utf-8")
            if (DATA / "claude_digest.json").exists():
                shutil.copy(DATA / "claude_digest.json", out_dir("digests") / f"claude_digest_{_stamp(run_ts)}.json")
    except Exception as e:  # e.g. macOS asked for Desktop access and it was refused
        _note(f"data folder: {type(e).__name__}: {e}")


def _copy_missing(src_files, dest):
    n = 0
    for f in src_files:
        if f.is_file() and not (dest / f.name).exists():
            shutil.copy2(f, dest / f.name)
            n += 1
    return n


def migrate():
    """Every start: fill the data folder with what is already on this computer, and backfill the rank history.

    Copies (never moves or deletes) the daily files, episode MP3s and scripts; rebuilds rank_history.json from
    the history shipped with the app (archive since Oct 23) plus this computer's own 10-day score history."""
    try:
        from dashboard import rankhist
        _copy_missing(list((DATA / "daily").glob("*.json")) + list((OLD_DESKTOP / "daily").glob("*.json")), out_dir("daily"))
        _copy_missing(list((SUP / "episodes").glob("*/*.mp3")), out_dir("audio"))
        hist = []
        try:
            hist = json.loads((DATA / "rank_history.json").read_text())
        except Exception:
            pass
        for f in (APP / "rank_seed.json", APP / "dashboard" / "rank_seed.json"):
            if f.exists():
                hist = rankhist.merge(hist, json.loads(f.read_text()))
                break
        try:
            names = {r["topic"]: (r.get("name"), r.get("asset_class")) for r in hist}
            names.update({r["topic"]: (r.get("name"), r.get("asset_class")) for r in json.loads((DATA / "topic_log.json").read_text())})
            hist = rankhist.merge(hist, rankhist.from_score_history(json.loads((DATA / "score_history.json").read_text()), names))
        except Exception:
            pass
        if hist:
            (DATA / "rank_history.json").write_text(json.dumps(hist, separators=(",", ":")))
            (DATA / "rank_changes.json").write_text(json.dumps([rankhist.analyze(hist)], separators=(",", ":"), default=str))
            have = {p.name for p in out_dir("rank_history").glob("*.json")}
            by = {}
            for h in hist:
                by.setdefault(h["run_ts"], []).append(h)
            for ts, rows in by.items():
                name = f"rank_{_stamp(ts)}.json"
                if name not in have:  # backfilled pulls: the top 50 that was kept
                    snap = rankhist.snapshot(ts, rows)
                    snap["notes"] = "Backfilled from the rank history: top 50 only. " + snap["notes"]
                    (out_dir("rank_history") / name).write_text(json.dumps(snap, indent=1), encoding="utf-8")
        readme = OUT / "README.txt"
        if not readme.exists():
            readme.write_text(README_DATA, encoding="utf-8")
    except Exception as e:
        _note(f"migrate: {type(e).__name__}: {e}")


README_DATA = """Topic Log Data
==============
Everything the Topic Log app produces, written here automatically. Safe to read, copy or back up.
The app only adds files here; it never deletes. You can move this folder's files elsewhere,
but keep the folder name "Topic Log Data" on the Desktop so the app keeps writing to it.

daily/         One file per New York trading day: topic_log_YYYY-MM-DD.json (ranks, prices, sentiment, news).
rank_history/  One file per pull: rank_YYYY-MM-DD_HHMMCT.json, the full ranking with ranks overall and
               within each category. Files marked "Backfilled" (pulls before this folder existed) hold the top 50.
digests/       claude_digest_<time>CT.json for each pull, and every "Export JSON for Claude".
audio/         MYCAST episode MP3s.
scripts/       Episode scripts exported from the Episode tab (.md / .txt).
exports/       Ranking reports (PDF and Excel) from the Export buttons.

Times in file names are Chicago time (CT). Not investment advice.
"""


def _adanos_left():
    """Adanos monthly quota left, as the last pull saw it (runs.json)."""
    q = (state.get("summary") or {}).get("adanos_quota_left")
    if q is None:
        try:
            runs = json.loads((DATA / "runs.json").read_text())
            q = next((r.get("adanos_quota_left") for r in reversed(runs) if r.get("adanos_quota_left") is not None), None)
        except Exception:
            q = None
    return q


def pull():
    if not lock.acquire(blocking=False):
        return
    state.update(running=True, error=None)
    try:
        from dashboard import pipeline
        s = load_settings()
        row = pipeline.run(DATA, DATA, adanos_key=s.get("adanos_key") or None,
                           keys={k: s.get(k) for k in ("benzinga_key", "bigdata_key", "sec_contact") if s.get(k)})
        save_outputs(row)
        state.update(last_ok=dt.datetime.now(dt.timezone.utc).isoformat(), summary=row)
        try:  # Stories: Claude reranks the pull into story cards (default: after the pick of record only)
            hm = dt.datetime.now(_tz()).strftime("%H:%M")
            _pm = int(PICK_SLOT[:2]) * 60 + int(PICK_SLOT[3:]) - 5
            stories.auto_after_pull(hm >= f"{_pm // 60:02d}:{_pm % 60:02d}", s.get("story_auto") or "record")
        except Exception:
            pass
    except Exception as e:
        state["error"] = f"{type(e).__name__}: {e}"
        (SUP / "last_error.txt").write_text(traceback.format_exc())
    finally:
        state["last_run"] = dt.datetime.now(dt.timezone.utc).isoformat()
        state["running"] = False
        lock.release()


def _tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo(TZ_NAME)


def _hm(t):
    h, m = str(t).strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(t)
    return h, m


def clean_schedule(items):
    """Validate a schedule from the app: HH:MM times, the pick slot always present and on, sorted, gaps >= 30 min."""
    out, seen = [], set()
    for it in items or []:
        h, m = _hm(it.get("t") if isinstance(it, dict) else it)
        t = f"{h:02d}:{m:02d}"
        if t in seen:
            continue
        seen.add(t)
        out.append({"t": t, "on": True if t == PICK_SLOT else bool(it.get("on", True)) if isinstance(it, dict) else True})
    if PICK_SLOT not in seen:
        out.append({"t": PICK_SLOT, "on": True})
    out.sort(key=lambda x: x["t"])
    if len(out) > MAX_SLOTS:
        raise ValueError(f"At most {MAX_SLOTS} pull times a day.")
    on = [x for x in out if x["on"]]
    mins = [int(x["t"][:2]) * 60 + int(x["t"][3:]) for x in on]
    for a, b, x in zip(mins, mins[1:] + [mins[0] + 1440], on):
        if len(mins) > 1 and b - a < MIN_GAP_MIN:
            raise ValueError(f"Pull times must be at least {MIN_GAP_MIN} minutes apart ({x['t']}).")
    return out


def slot_times(now=None, s=None):
    """(last scheduled pull at or before now, next one after now), as aware datetimes in Chicago time."""
    s = s or load_settings()
    tz = _tz()
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(tz)
    try:
        sched = clean_schedule(s.get("schedule"))
    except Exception:
        sched = DEFAULT_SCHEDULE
    times = [_hm(x["t"]) for x in sched if x["on"]]
    slots = []
    for d in range(-8, 9):
        day = now.date() + dt.timedelta(days=d)
        if s.get("weekdays_only") and day.weekday() >= 5:
            continue
        slots += [dt.datetime.combine(day, dt.time(h, m), tzinfo=tz) for h, m in times]
    return max(x for x in slots if x <= now), min(x for x in slots if x > now)


def due_in(ref, s, now=None):
    """Seconds until the next pull (0 = pull now). ref = ISO time of the last pull, or None (never pulled: now).

    The last scheduled time is pulled only if it came after both the last pull and the moment the schedule was
    saved, so saving a schedule never starts a pull: it starts from the next time."""
    now = now or dt.datetime.now(dt.timezone.utc)
    prev, nxt = slot_times(now, s)
    marks = [dt.datetime.fromisoformat(x) for x in (ref, s.get("schedule_set_at")) if x]
    if not ref or prev > max(marks):
        return 0
    return (nxt - now).total_seconds()


def scheduler():
    last = last_run_from_disk()
    if last:
        state["last_ok"] = state["last_run"] = last.get("run_ts")
    while True:
        s = load_settings()
        due = due_in(state["last_run"], s)
        state["next_run"] = dt.datetime.fromtimestamp(time.time() + due, dt.timezone.utc).isoformat()
        if due > 0:
            # wake at least once a minute so a slot passed during sleep, or a settings change, is noticed
            if wake.wait(timeout=min(due, 60)):
                wake.clear()
                pull()
                drive_wake.set()
            continue
        pull()
        drive_wake.set()


def sc_scheduler():
    """Supercast daily upload: once a day at the set Chicago time, upload the new MP3s (last 2 days) as set."""
    while True:
        time.sleep(60)
        try:
            s = load_settings()
            now_ct = dt.datetime.now(_tz())
            if not sc.due(s, now_ct) or sc.state["running"]:
                continue
            s["supercast_last_auto"] = now_ct.date().isoformat()
            save_settings(s)
            names = sc.auto_names(OUT, s.get("supercast_token"), publish=s.get("supercast_mode") == "publish")
            if names:
                sc.run_async(OUT, SUP, s, names, auto=True)
            else:
                sc.state["last"] = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "done": [], "failed": [], "auto": True,
                                    "note": "nothing new to upload"}
        except Exception as e:
            sc.state["error"] = f"scheduled upload: {e}"


SC_FIELDS = ("supercast_token", "supercast_site", "supercast_mode", "supercast_email", "supercast_on", "supercast_time")


def sc_view(s):
    return {"token": bool(s.get("supercast_token")), "site": s.get("supercast_site") or "", "mode": s.get("supercast_mode") or "draft",
            "email": bool(s.get("supercast_email")), "on": bool(s.get("supercast_on")), "time": s.get("supercast_time") or "16:00",
            "last_auto": s.get("supercast_last_auto"), "state": sc.state, "folder": str(OUT / "audio"), "tz": TZ_NAME}


PASSWORD = os.environ.get("TOPICLOG_PASSWORD", "") if SERVER else ""
# Public (user) version, Dec 24: a second password opens a read-only Topic Log on the same server.
# It sees Workbench (ranking only), Market (with Ask Claude) and part of Support; no Listening to Market, keys, pulls or costs.
PUBLIC_PASSWORD = os.environ.get("TOPICLOG_PUBLIC_PASSWORD", "") if SERVER else ""
PUBLIC_GET_DENY = ("/api/usage", "/api/watch/", "/api/mp4/", "/api/mkr/", "/api/pub/", "/api/lib/", "/api/sc/", "/api/ep/", "/api/story/",
                   "/api/files/", "/api/card/")
SHOWCASE_DEFAULT = ["2026-12-07_TSLA", "2026-12-11_UAL", "2026-12-10_GME", "2026-12-01_NCLH_2", "2026-12-07_TOL_2"]
PUBLIC_POST_ALLOW = ("/api/chat", "/api/export-table", "/api/export")
PUBLIC_ASK = {"per_ip": {}, "day": "", "n": 0}
PUBLIC_ASK_PER_IP, PUBLIC_ASK_WINDOW, PUBLIC_ASK_DAY = 20, 600, 400


class Handler(SimpleHTTPRequestHandler):
    role = "admin"

    def _public(self):
        return self.role == "public"

    def _cust(self):
        return EDITION == "customer" or self.role == "public"

    def _authed(self):
        """Server mode: HTTP Basic auth (any user name). TOPICLOG_PASSWORD opens everything; TOPICLOG_PUBLIC_PASSWORD opens the public version."""
        self.role, self.preview = "admin", False
        if not PASSWORD or self.path == "/api/health":
            return True
        import base64
        import hmac
        h = self.headers.get("Authorization") or ""
        try:
            pw = base64.b64decode(h.split(" ", 1)[1]).decode().split(":", 1)[1] if h.startswith("Basic ") else ""
        except Exception:
            pw = ""
        if hmac.compare_digest(pw.encode(), PASSWORD.encode()):
            # full version previewing the public one (cookie set by /?view=public): same rules as the public password
            if "tl_view=public" in (self.headers.get("Cookie") or "") and not self.path.startswith("/?view="):
                self.role, self.preview = "public", True
            return True
        if PUBLIC_PASSWORD and hmac.compare_digest(pw.encode(), PUBLIC_PASSWORD.encode()):
            self.role = "public"
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Topic Log"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def _public_ask_ok(self):
        """Ask Claude in the public version: 20 questions per visitor per 10 minutes, 400 a day in all."""
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        now, day = time.time(), dt.date.today().isoformat()
        if PUBLIC_ASK["day"] != day:
            PUBLIC_ASK.update(day=day, n=0, per_ip={})
        if PUBLIC_ASK["n"] >= PUBLIC_ASK_DAY:
            return False, "Ask Claude has reached today's limit. Please try again tomorrow."
        hits = [t for t in PUBLIC_ASK["per_ip"].get(ip, []) if now - t < PUBLIC_ASK_WINDOW]
        if len(hits) >= PUBLIC_ASK_PER_IP:
            return False, "Too many questions in a short time. Please wait a few minutes."
        PUBLIC_ASK["per_ip"][ip] = hits + [now]
        PUBLIC_ASK["n"] += 1
        return True, ""

    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(WEB), **k)

    def end_headers(self):
        # page files (html / js / css): always re-check, so an update shows without a hard refresh
        if self.command in ("GET", "HEAD") and self.path.split("?")[0].rsplit(".", 1)[-1] in ("html", "js", "css", "/") or self.path.split("?")[0] == "/":
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    # ---------------------------------------------------------------- Supercast
    CTYPES = {".png": "image/png", ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav",
              ".mov": "video/quicktime", ".html": "text/html; charset=utf-8", ".pdf": "application/pdf", ".json": "application/json",
              ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".srt": "text/plain; charset=utf-8",
              ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}

    def _file(self, f, download=False, ctype=None):
        """Send a file. Honours Range requests so audio and video players get the length and can seek."""
        f = pathlib.Path(f)
        size = f.stat().st_size
        start, end, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        if m and size:
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            elif m.group(2):
                start = max(0, size - int(m.group(2)))
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", ctype or self.CTYPES.get(f.suffix.lower(), "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{f.name}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        if self.command == "HEAD":
            return None
        with f.open("rb") as fh:
            fh.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = fh.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the player closed the connection (normal when it seeks)
        return None

    def _sc_post(self, what, body):
        s = load_settings()
        try:
            if what == "settings":
                for f in SC_FIELDS:
                    if f not in body:
                        continue
                    v = body[f]
                    if f == "supercast_token" and not str(v).strip():
                        continue  # empty = keep the saved token
                    if f == "supercast_time":
                        v = str(v).strip()
                        if v and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", v):
                            return self._json({"error": "Upload time: use HH:MM (24-hour, Chicago), e.g. 16:00."}, 400)
                    if f == "supercast_mode":
                        v = "publish" if v == "publish" else "draft"
                    s[f] = v.strip() if isinstance(v, str) else bool(v)
                if body.get("supercast_on") and not body.get("keep_last"):
                    now_ct = dt.datetime.now(_tz())  # turning it on never uploads right away for a time already passed today
                    h, m = map(int, (s.get("supercast_time") or "16:00").split(":"))
                    if (now_ct.hour, now_ct.minute) >= (h, m):
                        s["supercast_last_auto"] = now_ct.date().isoformat()
                save_settings(s)
                return self._json(sc_view(s))
            if what == "check":
                if not s.get("supercast_token"):
                    return self._json({"error": "Add the Supercast API token first (Supercast: Settings > API)."}, 400)
                return self._json(sc.check(OUT, s["supercast_token"]))
            if what == "upload":
                names = [str(n) for n in body.get("files") or []]
                if not names:
                    return self._json({"error": "Choose at least one MP3."}, 400)
                if not sc.run_async(OUT, SUP, s, names):
                    return self._json({"error": "An upload is already running."}, 409)
                return self._json(sc_view(s))
            if what in ("skip", "unskip"):
                sc.mark(OUT, [str(n) for n in body.get("files") or []], "skip" if what == "skip" else None)
                return self._json({"ok": True})
            if what == "open":
                reveal(OUT / "supercast" if (OUT / "supercast").exists() else OUT / "audio", inside=True)
                return self._json({"ok": True})
        except Exception as e:
            return self._json({"error": str(e)}, 400)
        return self._json({"error": "not found"}, 404)

    # ---------------------------------------------------------------- Generating MP4
    def _base_url(self):
        proto = (self.headers.get("X-Forwarded-Proto") or "http").split(",")[0].strip()
        return f"{proto}://{self.headers.get('X-Forwarded-Host') or self.headers.get('Host') or 'localhost'}"

    def _watch_urls(self, kind, name):
        tok = watch.token(kind, name)
        q = urllib.parse.quote(name)
        return f"{self._base_url()}/watch/{kind}/{q}?k={tok}", f"{self._base_url()}/watch/{kind}/{q}/video?k={tok}"

    def _watch(self):
        u = urllib.parse.urlsplit(self.path)
        parts = [urllib.parse.unquote(x) for x in u.path.split("/")[2:]]
        tok = (urllib.parse.parse_qs(u.query).get("k") or [""])[0]
        try:
            kind, name = parts[0], parts[1]
            if not watch.ok(kind, name, tok):
                raise ValueError("bad link")
            i = watch.info(kind, name)
        except (ValueError, IndexError):
            b = b"<!DOCTYPE html><title>Not found</title><p style='font:16px system-ui;padding:40px'>This video link is not valid.</p>"
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if len(parts) > 2 and parts[2] == "video":
            return self._file(i["file"])
        page_url, video_url = self._watch_urls(kind, name)
        b = watch.page(i, f"/watch/{kind}/{urllib.parse.quote(name)}/video?k={tok}", page_url).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _watch_api(self, rest):
        """/api/watch/link?key=c:<folder> -> share URL; /api/watch/html?key=... -> the page as a file (plays the shared MP4)."""
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        key = (q.get("key") or [""])[0]
        kind, _, name = key.partition(":")
        try:
            i = watch.info(kind, name)
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        page_url, video_url = self._watch_urls(kind, i["name"])
        if rest == "link":
            return self._json({"url": page_url, "video": video_url})
        if rest == "html":
            b = watch.page(i, video_url, page_url).encode()
            fn = re.sub(r"[^A-Za-z0-9_.-]+", "_", i["name"]) + ".html"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{fn}"')
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        return self._json({"error": "unknown"}, 404)

    def _mp4_keys(self):
        k = dict(episode.load_keys())
        s = load_settings()
        for f in ("bigdata_key", "benzinga_key"):
            if s.get(f):
                k[f] = s[f]
        if not k.get("shotstack_api_key"):  # the Shotstack CLI's saved key, if this computer has one
            k.update({a: b for a, b in mp4util.load_keys().items() if a.startswith("shotstack")})
        k["shotstack_env"] = k.get("shotstack_env") or "stage"
        return k

    def _showcase(self):
        """Featured videos: settings["showcase"] (job folders, in order), else the default five. Each item: title, date, video url."""
        js = {j.get("folder"): j for j in (mp4.jobs(out_dir("episodes")) if mp4 else []) if j.get("video") and j.get("status") == "done"}
        ids = load_settings().get("showcase")
        if ids is None:
            ids = [i for i in SHOWCASE_DEFAULT if i in js]
        items = []
        for i in ids:
            j = js.get(i)
            if not j:
                continue
            pub = _rj(out_dir("episodes") / i / "publish.json") or {}
            q = urllib.parse.quote
            items.append({"id": i, "title": pub.get("title") or j.get("title") or i, "date": i[:10] if re.match(r"\d{4}-\d\d-\d\d", i) else "", "topic": (j.get("slug") or "").split("_")[-1],
                          "file": j["video"], "url": f"/api/showcase/file/{q(i)}/{q(j['video'])}",
                          "poster": f"/api/showcase/file/{q(i)}/charts/scene_01.png" if (out_dir("episodes") / i / "charts/scene_01.png").exists() else None})
        avail = [] if self._public() else [{"id": f, "title": (_rj(out_dir("episodes") / f / "publish.json") or {}).get("title") or j.get("title") or f,
                                              "date": f[:10] if re.match(r"\d{4}-\d\d-\d\d", f) else ""} for f, j in js.items()]
        return {"items": items, "ids": [x["id"] for x in items], "available": avail}

    def _mp4_job(self, name):
        name = pathlib.Path(str(name or "")).name
        d = out_dir("episodes") / name
        if not name or not (d / "job.json").exists():
            raise ValueError("No such job")
        return d

    def _mp4_run(self, key, fn):
        if _mp4_busy.get(key):
            return False

        def go():
            try:
                fn()
            finally:
                _mp4_busy.pop(key, None)
        _mp4_busy[key] = True
        threading.Thread(target=go, daemon=True).start()
        return True

    def _mp4_get(self, rest):
        rest = urllib.parse.unquote(rest)  # folder names can hold spaces
        if mp4 is None:
            return self._json({"error": "Generating MP4 is not in this build"}, 404)
        if rest == "jobs":
            js = mp4.jobs(out_dir("episodes"))
            for j in js:
                j["publish"] = _rj(out_dir("episodes") / j.get("folder", "") / "publish.json")
                if j.get("status") in ("queued", "running", "rendering") and not _mp4_busy.get(j.get("folder")):
                    j["status"], j["error"] = "error", j.get("error") or "Interrupted (Topic Log restarted). Press Retry."
            k = self._mp4_keys()
            return self._json({"jobs": js[:40], "busy": list(_mp4_busy), "root": str(out_dir("episodes")),
                               "keys": {"anthropic": bool(k.get("anthropic_api_key")), "elevenlabs": bool(k.get("elevenlabs_api_key")),
                                        "shotstack": bool(k.get("shotstack_api_key")), "shotstack_env": k.get("shotstack_env"),
                                        "prices": "Bigdata.com" if k.get("bigdata_key") else "Benzinga" if k.get("benzinga_key") else "Yahoo"},
                               "episodes": [e for e in episode.listing() if e.get("has_audio")][:30]})
        if rest.startswith("file/"):  # /api/mp4/file/<job>/<path>: images and the video for the page
            _, job, *path = rest.split("/")
            try:
                d = self._mp4_job(job)
            except ValueError:
                return self._json({"error": "no job"}, 404)
            f = (d / "/".join(path)).resolve()
            if d.resolve() not in f.parents or not f.is_file():
                return self._json({"error": "no file"}, 404)
            return self._file(f)
        return self._json({"error": "unknown"}, 404)

    def _mp4_post(self, rest, body):
        rest = urllib.parse.unquote(rest)
        if mp4 is None:
            return self._json({"error": "Generating MP4 is not in this build"}, 404)
        keys = self._mp4_keys()
        digest = None
        try:
            digest = json.loads((DATA / "claude_digest.json").read_text())
        except Exception:
            pass
        try:
            if rest == "start":  # from an episode (its approved script + MP3) or from uploaded files
                if body.get("episode"):
                    ep = episode.load(body["episode"])
                    v = ep["versions"][-1]
                    audio = episode.audio_path(body["episode"])
                    if not (audio and audio.exists()):
                        raise ValueError("That episode has no audio yet.")
                    script, mp3, name = v["script"], audio.read_bytes(), f"Episode {ep.get('topic') or ''} {ep.get('date') or ''}".strip()
                else:
                    import base64
                    script, name = str(body.get("script") or ""), str(body.get("script_name") or "script")
                    mp3 = base64.b64decode(str(body.get("audio_b64") or "").split(",")[-1] or b"")
                    if len(script.strip()) < 40 or len(mp3) < 1000:
                        raise ValueError("Choose the MP3 and the script (.md or .txt) first.")
                ch = body.get("charts")
                job = mp4.create(out_dir("episodes"), script, mp3, name, charts=[str(c) for c in ch] if isinstance(ch, list) else None)
                if body.get("episode"):
                    st = json.loads((job / "job.json").read_text(encoding="utf-8"))
                    st["from_episode"] = body["episode"]
                    (job / "job.json").write_text(json.dumps(st, indent=1), encoding="utf-8")
                if body.get("episode") and ep.get("publish", {}).get("title"):
                    (job / "publish.json").write_text(json.dumps(ep["publish"], indent=1), encoding="utf-8")
                self._mp4_run(job.name, lambda: mp4.prepare(job, keys, digest))
                return self._json({"job": job.name})
            d = self._mp4_job(body.get("job"))
            if rest == "publish":  # Claude writes summary + title + description from the job's script
                return self._json(_publish_job(d, (d / "script.md").read_text(encoding="utf-8"), body, keys))
            if rest == "revise":
                ok = self._mp4_run(d.name, lambda: mp4.prepare(d, keys, digest, note=str(body.get("note") or "").strip()))
                return self._json({"ok": ok})
            if rest == "retry":
                ok = self._mp4_run(d.name, lambda: mp4.prepare(d, keys, digest))
                return self._json({"ok": ok})
            if rest == "render":
                if not keys.get("shotstack_api_key"):
                    raise ValueError("No Shotstack key: add it with Episode keys… in the app bar.")
                ok = self._mp4_run(d.name, lambda: mp4.finish(d, keys))
                return self._json({"ok": ok})
            if rest == "delete":
                if _mp4_busy.get(d.name):
                    raise ValueError("This video is still working. Wait for the current step to finish.")
                shutil.rmtree(d)
                return self._json({"ok": True})
            if rest == "open":
                st = json.loads((d / "job.json").read_text())
                reveal(d / st["video"] if body.get("what") == "video" and st.get("video") else d, inside=body.get("what") != "video")
                return self._json({"ok": True})
        except (ValueError, KeyError, IndexError) as e:
            return self._json({"error": str(e)}, 400)
        return self._json({"error": "unknown"}, 404)

    # ---------------------------------------------------------------- MP4 Maker (Source: HTML / PDF / MP3)
    def _mkr_dir(self, jid):
        jid = pathlib.Path(str(jid or "")).name
        d = (out_dir("videos") / jid).resolve()
        if not jid or out_dir("videos").resolve() not in d.parents or not (d / "job.json").exists():
            raise ValueError("No such video")
        return d

    def _mkr_ready(self):
        if mkr is None:
            raise ValueError("MP4 Maker is not in this build")
        mkr.configure(out_dir("videos"), self._mp4_keys)

    def _mkr_get(self, rest):
        try:
            self._mkr_ready()
            if rest == "jobs":
                out = []
                for d in sorted(out_dir("videos").iterdir(), reverse=True):
                    st = mkr.rj(d / "job.json") if d.is_dir() else None
                    if st:
                        busy = _mp4_busy.get("mkr:" + d.name, False)
                        if st.get("status") in ("capturing", "writing", "rendering") and not busy:
                            st["status"] = "error"  # interrupted (server restarted)
                        out.append({k: st.get(k) for k in ("id", "title", "mode", "status", "created", "video")} | {"busy": busy})
                return self._json({"jobs": out[:60], "root": str(out_dir("videos"))})
            if rest.startswith("job/"):
                d = self._mkr_dir(rest.split("/")[1])
                st = mkr.rj(d / "job.json")
                busy = bool(_mp4_busy.get("mkr:" + d.name))
                if st.get("status") in ("capturing", "writing", "rendering") and not busy:
                    st["status"], st["error"] = "error", st.get("error") or "Interrupted (Topic Log restarted). Make the video again."
                st.update(busy=busy, script=mkr.rj(d / "script.json"), publish=_rj(d / "publish.json"),
                          shots=mkr.rj(d / "shots.json", []), timing=mkr.rj(d / "timing.json"))
                st.pop("trace", None)
                return self._json(st)
            if rest.startswith("file/"):
                _, jid, *path = rest.split("/")
                d = self._mkr_dir(jid)
                f = (d / "/".join(urllib.parse.unquote(x) for x in path)).resolve()
                if d not in f.parents or not f.is_file():
                    return self._json({"error": "no file"}, 404)
                return self._file(f)
        except ValueError as e:
            return self._json({"error": str(e)}, 404)
        return self._json({"error": "unknown"}, 404)

    def _mkr_post(self, rest, body):
        import base64
        import re as _re
        try:
            self._mkr_ready()
            safe = lambda n: _re.sub(r"[^A-Za-z0-9._-]+", "_", str(n))[-80:] or "file"
            if rest == "new":
                main = body.get("main") or {}
                ext = pathlib.Path(str(main.get("name") or "")).suffix.lower()
                if ext not in (".html", ".htm", ".pdf", ".mp3"):
                    raise ValueError("Choose an .html, .pdf or .mp3 file.")
                script = str(body.get("script") or "")
                if ext == ".mp3" and len(script.strip()) < 40:
                    raise ValueError("MP3 needs the script it reads (paste it or choose the .md/.txt).")
                mode = "mp3" if ext == ".mp3" else ("pdf" if ext == ".pdf" else "html")
                title = (str(body.get("title") or "").strip() or pathlib.Path(main["name"]).stem)[:80]
                d = mkr.new_job(title, mode, title)
                (d / "source" / safe(main["name"])).write_bytes(base64.b64decode(str(main.get("b64") or "").split(",")[-1]))
                if script.strip():
                    (d / "source" / "script.txt").write_text(script, encoding="utf-8")
                vis = body.get("visual") or {}
                vext = pathlib.Path(str(vis.get("name") or "")).suffix.lower()
                if vis.get("b64") and vext in (".html", ".htm", ".pdf"):
                    (d / "source" / ("visual" + vext)).write_bytes(base64.b64decode(str(vis["b64"]).split(",")[-1]))
                minutes = min(10.0, max(0.5, float(body.get("minutes") or 3)))
                self._mp4_run("mkr:" + d.name, lambda: mkr.prepare(d, minutes, str(body.get("notes") or ""), bool(body.get("web", True))))
                return self._json({"id": d.name})
            if rest.startswith("job/"):
                _, jid, action = (rest.split("/") + ["", ""])[:3]
                d = self._mkr_dir(jid)
                if action == "publish":
                    sc_ = mkr.rj(d / "script.json") or {}
                    text = " ".join(x.get("text", "") for x in sc_.get("segments") or [])
                    if not text.strip() and (d / "source" / "script.txt").exists():
                        text = (d / "source" / "script.txt").read_text(encoding="utf-8")
                    return self._json(_publish_job(d, text, body, self._mp4_keys()))
                if action == "open":
                    st = mkr.rj(d / "job.json")
                    reveal(d / st["video"] if body.get("what") == "video" and st.get("video") else d, inside=body.get("what") != "video")
                    return self._json({"ok": True})
                if _mp4_busy.get("mkr:" + d.name):
                    raise ValueError("This video is still working. Wait for the current step to finish.")
                if action == "delete":
                    shutil.rmtree(d)
                    return self._json({"ok": True})
                if action == "script":
                    segs = [{"shot": str(x.get("shot")), "text": str(x.get("text") or "").strip()} for x in body.get("segments") or [] if str(x.get("text") or "").strip()]
                    if not segs:
                        raise ValueError("The script is empty.")
                    mkr.wj(d / "script.json", {"title": str(body.get("title") or ""), "segments": segs})
                    mp3 = mkr.rj(d / "job.json").get("mode") == "mp3"
                    for f in (("timing.json", "captions.json") if mp3 else ("words.json", "timing.json", "captions.json")):
                        (d / f).unlink(missing_ok=True)
                    mkr.log(d, f"script saved ({sum(len(x['text'].split()) for x in segs)} words)", status="review")
                    return self._json({"ok": True})
                if action == "rewrite":
                    minutes, notes, web = float(body.get("minutes") or 3), str(body.get("notes") or ""), bool(body.get("web", True))

                    def rw():
                        try:
                            mkr.log(d, "Claude is rewriting the script", status="writing")
                            mkr.write_script(d, minutes, notes, web)
                            mkr.log(d, "script ready", status="review")
                        except Exception as e:
                            mkr.log(d, "ERROR: " + str(e), status="error", error=str(e))
                    self._mp4_run("mkr:" + d.name, rw)
                    return self._json({"ok": True})
                if action == "render":
                    if not self._mp4_keys().get("shotstack_api_key"):
                        raise ValueError("No Shotstack key: add it with Episode keys... in the app bar.")
                    self._mp4_run("mkr:" + d.name, lambda: mkr.make_video(d))
                    return self._json({"ok": True})
        except (ValueError, KeyError, IndexError) as e:
            return self._json({"error": str(e)}, 400)
        return self._json({"error": "unknown"}, 404)

    # ---------------------------------------------------------------- Library: every MP3 and MP4 in one list
    def _lib_list(self):
        def size(p):
            try:
                return sum(f.stat().st_size for f in pathlib.Path(p).rglob("*") if f.is_file()) if pathlib.Path(p).is_dir() else pathlib.Path(p).stat().st_size
            except OSError:
                return 0
        rec = sc._record(OUT) if hasattr(sc, "_record") else {}
        charts = mp4.jobs(out_dir("episodes")) if mp4 else []
        by_ep = {}
        for j in charts:
            if j.get("from_episode"):
                by_ep.setdefault(j["from_episode"], []).append("c:" + j["folder"])
        items = []
        for e in episode.listing():
            if not e.get("has_audio"):
                continue
            ep = episode.load(e["id"])
            f = (ep.get("audio") or {}).get("file")
            sup = (rec.get(f) or {}).get("status") if f else None
            items.append({"key": "a:" + e["id"], "kind": "audio", "id": e["id"], "title": (e.get("publish") or {}).get("title") or e.get("title") or e["id"],
                          "subtitle": e.get("title"), "date": e.get("date") or (e.get("created") or "")[:10], "created": e.get("created"),
                          "source": {"claude": "Topic draft", "own": "Own script", "file": "Uploaded", "doc": "HTML / PDF"}.get(e.get("source"), e.get("source")),
                          "topic": e.get("topic"), "status": e.get("status"), "published": sup in ("uploaded", "published"), "supercast": sup,
                          "file": f, "bytes": size(episode._path(e["id"])), "url": f"/api/ep/{e['id']}/audio.mp3", "links": by_ep.get(e["id"], []),
                          "open": {"tab": "episode", "id": e["id"]}})
        for j in charts:
            items.append({"key": "c:" + j["folder"], "kind": "video", "id": j["folder"], "title": (j.get("publish") or {}).get("title") or j.get("title") or j["folder"],
                          "subtitle": j.get("title"), "date": j["folder"][:10], "created": j.get("created"), "source": "Charts from audio",
                          "topic": j.get("slug"), "status": j.get("status"), "published": False, "supercast": None, "file": j.get("video"),
                          "bytes": size(out_dir("episodes") / j["folder"]),
                          "url": f"/api/mp4/file/{urllib.parse.quote(j['folder'])}/{urllib.parse.quote(j['video'])}" if j.get("video") else None,
                          "links": ["a:" + j["from_episode"]] if j.get("from_episode") else [], "open": {"tab": "mp4", "id": "c:" + j["folder"]}})
        if mkr is not None:
            root = out_dir("videos")
            for d in sorted(root.iterdir(), reverse=True) if root.exists() else []:
                st = mkr.rj(d / "job.json") if d.is_dir() else None
                if not st:
                    continue
                items.append({"key": "n:" + d.name, "kind": "video", "id": d.name, "title": st.get("title") or d.name, "subtitle": None,
                              "date": d.name[:10], "created": st.get("created"), "source": {"html": "HTML page", "pdf": "PDF", "mp3": "MP3 over a page"}.get(st.get("mode"), st.get("mode")),
                              "topic": None, "status": st.get("status"), "published": False, "supercast": None, "file": st.get("video"),
                              "bytes": size(d), "url": f"/api/mkr/file/{urllib.parse.quote(d.name)}/{urllib.parse.quote(st['video'])}" if st.get("video") else None,
                              "links": [], "open": {"tab": "mp4", "id": "n:" + d.name}})
        items.sort(key=lambda x: (x.get("created") or x.get("date") or ""), reverse=True)
        return {"items": items, "bytes": sum(i["bytes"] for i in items),
                "disk": dict(zip(("total", "used", "free"), shutil.disk_usage(str(OUT)))) if OUT.exists() else None}

    # ---------------------------------------------------------------- Supercast: title + description for any finished piece
    def _pub_list(self):
        """Every finished audio and video (and recordings uploaded here) with its Supercast title, description and summary."""
        items = [i for i in self._lib_list()["items"] if i["url"] and i["status"] in ("audio", "done", "approved")]
        for i in items:
            kind, _, ident = i["key"].partition(":")
            try:
                i["publish"] = episode.load(ident).get("publish") if kind == "a" else _rj(
                    (out_dir("episodes") / ident if kind == "c" else out_dir("videos") / ident) / "publish.json")
            except Exception:
                i["publish"] = None
            i["busy"] = episode.view(episode.load(ident)).get("busy") if kind == "a" else None
        for e in episode.listing():  # an MP4 uploaded here has no MP3, so the Library does not list it
            if e.get("source") == "file" and not e.get("has_audio"):
                ep = episode.view(episode.load(e["id"]))
                if ep.get("has_video"):
                    items.append({"key": "a:" + e["id"], "kind": "video", "id": e["id"], "title": (ep.get("publish") or {}).get("title") or e.get("title") or e["id"],
                                  "created": e.get("created"), "date": e.get("date"), "source": "Uploaded", "url": f"/api/ep/{e['id']}/media",
                                  "publish": ep.get("publish"), "busy": ep.get("busy")})
        for e in episode.listing():  # uploads still being transcribed
            if e.get("source") == "file" and e.get("busy") and not any(i["key"] == "a:" + e["id"] for i in items):
                items.append({"key": "a:" + e["id"], "kind": "audio", "id": e["id"], "title": e.get("title") or e["id"], "created": e.get("created"),
                              "date": e.get("date"), "source": "Uploaded", "url": None, "publish": None, "busy": e.get("busy")})
        items.sort(key=lambda x: (x.get("created") or x.get("date") or ""), reverse=True)
        return {"items": items}

    def _pub_post(self, what, body):
        try:
            kind, _, ident = str(body.get("key") or "").partition(":")
            keys = self._mp4_keys()
            if kind == "a":
                if what == "write":
                    episode.make_publish(ident)
                else:
                    episode.save_publish(ident, body.get("title"), body.get("description"), body.get("summary"))
                return self._json({"publish": episode.load(ident).get("publish"), "busy": episode.view(episode.load(ident)).get("busy")})
            if kind == "c":
                d = self._mp4_job(ident)
                return self._json(_publish_job(d, (d / "script.md").read_text(encoding="utf-8"), {**body, "save": what == "save"}, keys))
            if kind == "n":
                self._mkr_ready()
                d = self._mkr_dir(ident)
                sc_ = mkr.rj(d / "script.json") or {}
                text = " ".join(x.get("text", "") for x in sc_.get("segments") or [])
                if not text.strip() and (d / "source" / "script.txt").exists():
                    text = (d / "source" / "script.txt").read_text(encoding="utf-8")
                return self._json(_publish_job(d, text, {**body, "save": what == "save"}, keys))
            raise ValueError("Pick an audio or a video first.")
        except Exception as e:
            return self._json({"error": f"{e}"}, 400)

    def _lib_delete(self, keys):
        done, failed = [], []
        for k in keys or []:
            kind, _, ident = str(k).partition(":")
            try:
                if kind == "a":
                    episode.delete(ident)
                elif kind == "c":
                    d = self._mp4_job(ident)
                    if _mp4_busy.get(d.name):
                        raise ValueError("still working")
                    shutil.rmtree(d)
                elif kind == "n":
                    self._mkr_ready()
                    d = self._mkr_dir(ident)
                    if _mp4_busy.get("mkr:" + d.name):
                        raise ValueError("still working")
                    shutil.rmtree(d)
                else:
                    raise ValueError("unknown item")
                done.append(k)
            except Exception as e:
                failed.append({"key": k, "error": str(e)})
        return {"deleted": done, "failed": failed}

    # ---------------------------------------------------------------- Stories (Listening to Market)
    def _story_status(self, items):
        """Where each story stands, from its episode and the Library: new / scripted / approved / audio / video / published."""
        lib = {}
        try:
            for i in self._lib_list().get("items", []):
                lib[i["key"]] = i
        except Exception:
            pass
        for s in items:
            eid = s.get("episode_id")
            if not eid or s.get("status") == "dismissed":
                continue
            try:
                ep = episode.load(eid)
            except Exception:
                continue
            st = {"draft": "scripted", "approved": "approved", "audio": "audio", "discarded": "scripted"}.get(ep.get("status"), "scripted")
            a = lib.get("a:" + eid) or {}
            vids = [lib.get(k) or {} for k in a.get("links") or []]
            if any(v.get("status") == "done" for v in vids):
                st = "video"
            if a.get("published"):
                st = "published"
            s["status"] = st
            s["video_key"] = next((k for k in a.get("links") or []), None)
        return items

    def _story_get(self, rest):
        try:
            if rest == "list":
                d = stories.listing()
                d["stories"] = self._story_status(d["stories"])
                d["has_key"] = bool(episode.load_keys().get("anthropic_api_key"))
                d["auto"] = load_settings().get("story_auto") or "record"
                return self._json(d)
            if rest == "moves":
                return self._json({"moves": stories.moves()})
            s = stories.get(rest)
            return self._json(self._story_status([s])[0]) if s else self._json({"error": "not found"}, 404)
        except Exception as e:
            return self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def _story_post(self, rest, body):
        try:
            if rest == "chat":
                return self._json(stories.ask(body.get("messages"), body.get("story_id"), body.get("topic"), body.get("web", True), body.get("section")))
            if rest == "rerank":
                return self._json({"run": stories.rerank({"asset_classes": body.get("asset_classes") or [], "types": body.get("types") or []})})
            if rest == "idea":
                return self._json({"run": stories.idea(body.get("text"), body.get("ref"))})
            if rest == "preset":
                return self._json({"presets": stories.save_preset(body.get("name"), body.get("asset_classes"), body.get("types"))})
            if rest == "preset-delete":
                return self._json({"presets": stories.delete_preset(body.get("name"))})
            if rest == "auto":
                s = load_settings()
                s["story_auto"] = body.get("mode") if body.get("mode") in ("record", "all", "off") else "record"
                save_settings(s)
                return self._json({"auto": s["story_auto"]})
            sid, _, act = rest.partition("/")
            if act == "script":
                return self._json({"episode": stories.script(sid, body.get("style"), body.get("minutes"))})
            if act == "status":
                return self._json(stories.update(sid, status=body.get("status") if body.get("status") in ("new", "dismissed") else None))
            if act == "pdf":
                p = stories.pdf(sid, out_dir("cards"))
                if not SERVER:
                    reveal(p, inside=True)
                return self._json({"path": str(p), "url": f"/api/files/cards/{urllib.parse.quote(p.name)}"})
            return self._json({"error": "unknown"}, 404)
        except Exception as e:
            return self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def _ep_get(self, rest):
        try:
            if rest == "list":
                return self._json({"episodes": episode.listing(), "candidates": episode.candidates(), "keys": episode.keys_status()})
            if rest == "keys":
                return self._json(episode.keys_status())
            eid, _, what = rest.partition("/")
            if what == "media":
                p = episode.media_path(eid)
                if not p or not p.exists():
                    return self._json({"error": "no file"}, 404)
                return self._file(p)
            if what == "audio.mp3":
                p = episode.audio_path(eid)
                if not p or not p.exists():
                    return self._json({"error": "no audio"}, 404)
                return self._file(p, ctype="audio/mpeg")
            ep = episode.load(eid)
            ep.pop("messages", None)
            return self._json(episode.view(ep))
        except Exception as e:
            return self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def _ep_post(self, rest, body):
        try:
            if rest == "new":
                return self._json({"id": episode.new(body.get("topic") or None, body.get("style") or "market", minutes=body.get("minutes"))})
            if rest == "paste":  # a script written elsewhere (e.g. Jim's): no Claude draft, straight to review -> audio
                eid = episode.new_pasted(body.get("title"), body.get("script"), body.get("topic") or None)
                ep = episode.load(eid)
                ep.pop("messages", None)
                return self._json(episode.view(ep))
            if rest == "keys":
                episode.save_keys(body)
                return self._json(episode.keys_status())
            if rest == "fromdoc":  # an HTML page or PDF: Claude drafts a spoken script that describes it -> review -> MP3
                import base64
                f = body.get("file") or {}
                return self._json({"id": episode.new_from_doc(f.get("name"), base64.b64decode(str(f.get("b64") or "").split(",")[-1]),
                                                              body.get("title"), body.get("minutes") or 4, body.get("notes") or "",
                                                              bool(body.get("web")))})
            if rest == "upload":  # an MP3 / MP4 from elsewhere: transcribe -> publish info (and usable in Generating MP4)
                import base64
                f = body.get("file") or {}
                return self._json({"id": episode.new_upload(f.get("name"), base64.b64decode(str(f.get("b64") or "").split(",")[-1]),
                                                            body.get("title"), body.get("topic"))})
            eid, _, act = rest.partition("/")
            if act == "save":
                episode.edit(eid, body.get("title"), body.get("script"))
            elif act == "regen":
                episode.regenerate(eid, body.get("note") or "", body.get("style"))
            elif act == "restore":
                episode.restore(eid, body.get("n"))
            elif act == "approve":
                episode.edit(eid, body.get("title"), body.get("script")) if body.get("script") else None
                episode.set_status(eid, "approved")
            elif act == "unapprove":
                episode.set_status(eid, "draft")
            elif act == "discard":
                episode.set_status(eid, "discarded")
            elif act == "audio":
                episode.make_audio(eid)
            elif act == "publish":
                episode.make_publish(eid)
            elif act == "publish-save":
                episode.save_publish(eid, body.get("title"), body.get("description"), body.get("summary"))
            elif act == "export":
                path, _ = episode.export(eid, body.get("format") or "md")
                return self._json({"path": path, "url": f"/api/files/scripts/{pathlib.Path(path).name}" if SERVER else None})
            elif act == "reveal":
                p = episode.audio_path(eid)
                if p and p.exists():
                    reveal(p)
            else:
                return self._json({"error": "unknown action"}, 404)
            ep = episode.load(eid)
            ep.pop("messages", None)
            return self._json(episode.view(ep))
        except Exception as e:
            return self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def do_GET(self):
        if self.path == "/api/health":
            return self._json({"ok": True})
        if self.path.startswith("/watch/"):  # share links: no password, the token is the key
            return self._watch()
        if not self._authed():
            return
        if self.path in ("/?view=public", "/?view=full") and self.role == "admin":  # switch the full version's view, then reload
            self.send_response(302)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "tl_view=public; Path=/; SameSite=Lax" if self.path.endswith("public") else "tl_view=; Path=/; Max-Age=0; SameSite=Lax")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self._public() and self.path.split("?")[0].startswith(PUBLIC_GET_DENY):
            return self._json({"error": "not in the public version"}, 403)
        if self.path.split("?")[0] == "/api/showcase":  # Featured videos: the MP4s chosen in the full version (both versions read this)
            return self._json(self._showcase())
        if self.path.startswith("/api/showcase/file/"):  # only a featured job's video and its first scene image
            _, _, _, _, job, *rest = urllib.parse.unquote(self.path.split("?")[0]).split("/")
            it = next((i for i in self._showcase()["items"] if i["id"] == job), None)
            if not it or "/".join(rest) not in (it["file"], "charts/scene_01.png"):
                return self._json({"error": "no file"}, 404)
            f = out_dir("episodes") / job / "/".join(rest)
            return self._file(f) if f.is_file() else self._json({"error": "no file"}, 404)
        if self.path.startswith("/api/data/"):
            name = self.path.split("/")[-1].split("?")[0]
            if name not in DATASETS:
                return self._json({"error": "unknown dataset"}, 404)
            p = DATA / f"{name}.json"
            b = p.read_bytes() if p.exists() else b"[]"
            if name == "daily_log" and len(b) > 200_000:  # the page shows each day's top 5 only: send the top 10 (40k rows -> a few hundred)
                try:
                    rk = lambda r: r.get("pick_rank") if "pick_rank" in r else r.get("w1_rank") if "w1_rank" in r else r.get("rank")
                    b = json.dumps([r for r in json.loads(b) if (rk(r) or 999) <= 10]).encode()
                except Exception:
                    pass
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if self.path.startswith("/api/exports/"):  # server: download an exported file
            f = out_dir("exports") / pathlib.Path(urllib.parse.unquote(self.path.split("?")[0][len("/api/exports/"):])).name
            if not f.is_file():
                return self._json({"error": "not found"}, 404)
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf" if f.suffix == ".pdf" else "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{f.name}"')
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if self.path.startswith("/api/files/"):  # download a file Topic Log made: /api/files/<cards|exports|scripts|audio>/<name>
            parts = urllib.parse.unquote(self.path.split("?")[0][len("/api/files/"):]).split("/")
            if len(parts) != 2 or parts[0] not in ("cards", "exports", "scripts", "audio"):
                return self._json({"error": "not found"}, 404)
            f = out_dir(parts[0]) / pathlib.Path(parts[1]).name
            return self._file(f, download=True) if f.is_file() else self._json({"error": "not found"}, 404)
        if self.path.startswith("/api/card/"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            what = self.path.split("?")[0][len("/api/card/"):]
            try:
                if what == "topics":
                    return self._json({"topics": topiccard.topics(DATA), "run_et": (state.get("summary") or {}).get("run_et")})
                if what == "preview":
                    t = (q.get("topic") or [""])[0]
                    b = topiccard.html(topiccard.card(DATA, t), _topic_publish(t)).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return None
            except ValueError as e:
                return self._json({"error": str(e)}, 404)
            return self._json({"error": "unknown"}, 404)
        if self.path.split("?")[0] == "/api/usage":
            try:
                return self._json(usage.report(self._mp4_keys(), adanos_quota=_adanos_left()))
            except Exception as e:
                return self._json({"error": f"{type(e).__name__}: {e}"}, 500)
        if self.path.startswith("/api/watch/"):
            return self._watch_api(self.path.split("?")[0][len("/api/watch/"):])
        if self.path.startswith("/api/mp4/"):
            return self._mp4_get(self.path.split("?")[0][len("/api/mp4/"):])
        if self.path.startswith("/api/mkr/"):
            return self._mkr_get(self.path.split("?")[0][len("/api/mkr/"):])
        if self.path.split("?")[0] == "/api/pub/list":
            return self._json(self._pub_list())
        if self.path.split("?")[0] == "/api/lib/list":
            try:
                return self._json(self._lib_list())
            except Exception as e:
                return self._json({"error": f"{type(e).__name__}: {e}"}, 500)
        if self.path.startswith("/api/sc/"):
            if self._cust():
                return self._json({"error": "not in this edition"}, 404)
            return self._json(sc_view(load_settings()))
        if self.path.startswith("/api/ep/"):
            return self._ep_get(self.path.split("?")[0][len("/api/ep/"):])
        if self.path.startswith("/api/story/"):
            if self._cust():
                return self._json({"error": "not in this edition"}, 404)
            return self._story_get(self.path.split("?")[0][len("/api/story/"):])
        if self.path.split("?")[0] in ("/", "/index.html") and self._public():
            b = (WEB / "index.html").read_text(encoding="utf-8").replace('<html lang="en">', '<html lang="en" data-edition="customer" data-public="1"' + (' data-preview="1"' if self.preview else '') + '>', 1).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if self.path.split("?")[0] in ("/", "/index.html") and EDITION == "customer":
            b = (WEB / "index.html").read_text(encoding="utf-8").replace('<html lang="en">', '<html lang="en" data-edition="customer">', 1).replace("<title>Topic Log</title>", "<title>Topic Log Pro</title>", 1).replace('Topic Log</span>', 'Topic Log Pro</span>', 1).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if self.path.startswith("/api/status"):
            s = load_settings()
            try:
                nxt = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=due_in(state["last_run"], s))
            except Exception:
                nxt = None
            return self._json({**state, "next_run": nxt.isoformat() if nxt else state["next_run"],
                               "schedule": clean_schedule(s.get("schedule")), "weekdays_only": bool(s.get("weekdays_only")),
                               "pick_slot": PICK_SLOT, "tz": TZ_NAME, "max_slots": MAX_SLOTS, "min_gap": MIN_GAP_MIN,
                               "has_key": bool(s.get("adanos_key")),
                               "keys": {k: bool(s.get(k)) for k in ("adanos_key", "bigdata_key", "benzinga_key", "helius_key")}, "data_dir": str(DATA), "out_dir": str(OUT),
                               "version": VERSION, "edition": EDITION, "server": SERVER}
                              if not self._public() else
                              {k: v for k, v in state.items() if k in ("running", "last_run", "summary", "error")} | {
                               "next_run": nxt.isoformat() if nxt else state["next_run"], "schedule": clean_schedule(s.get("schedule")),
                               "tz": TZ_NAME, "version": VERSION, "edition": "customer", "public": True, "server": SERVER})
        return super().do_GET()

    def do_POST(self):
        if not self._authed():
            return
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self._public():
            if self.path not in PUBLIC_POST_ALLOW:
                return self._json({"error": "not in the public version"}, 403)
            if self.path == "/api/chat":
                ok, why = self._public_ask_ok()
                if not ok:
                    return self._json({"error": why}, 429)
                msgs = (body.get("messages") or [])[-8:]
                if sum(len(str(m.get("content", ""))) for m in msgs if isinstance(m, dict)) > 6000:
                    return self._json({"error": "That question is too long."}, 400)
                try:
                    return self._json(stories.ask(msgs, None, body.get("topic"), body.get("web", True), body.get("section")))
                except Exception as e:
                    return self._json({"error": f"{type(e).__name__}: {e}"}, 500)
        if self.path == "/api/showcase":  # full version: choose which finished MP4s the public version features
            ids = [str(i) for i in (body.get("ids") or []) if isinstance(i, (str, int))][:12]
            done = {j.get("folder") for j in (mp4.jobs(out_dir("episodes")) if mp4 else []) if j.get("video")}
            s = load_settings()
            s["showcase"] = [i for i in ids if i in done]
            save_settings(s)
            return self._json(self._showcase())
        if self.path == "/api/usage/rates":
            s = load_settings()
            s["usage_rates"] = {k: float(v) for k, v in (body.get("rates") or {}).items() if k in usage.RATES}
            save_settings(s)
            return self._json(usage.report(self._mp4_keys(), adanos_quota=_adanos_left()))
        if self.path.startswith("/api/mp4/"):
            return self._mp4_post(self.path[len("/api/mp4/"):], body)
        if self.path.startswith("/api/mkr/"):
            return self._mkr_post(self.path[len("/api/mkr/"):], body)
        if self.path in ("/api/pub/write", "/api/pub/save"):
            return self._pub_post(self.path.rsplit("/", 1)[1], body)
        if self.path == "/api/lib/delete":
            return self._json(self._lib_delete(body.get("keys")))
        if self.path.startswith("/api/sc/"):
            if EDITION == "customer":
                return self._json({"error": "not in this edition"}, 404)
            return self._sc_post(self.path[len("/api/sc/"):], body)
        if self.path.startswith("/api/ep/"):
            return self._ep_post(self.path[len("/api/ep/"):], body)
        if self.path.startswith("/api/story/") or self.path == "/api/chat":
            if self._cust():
                return self._json({"error": "not in this edition"}, 404)
            return self._story_post(self.path[len("/api/story/"):] if self.path.startswith("/api/story/") else "chat", body)
        if self.path == "/api/refresh":
            wake.set()
            return self._json({"ok": True})
        if self.path == "/api/settings":
            s = load_settings()
            s["interval_v"] = INTERVAL_V
            for f in ("adanos_key", "benzinga_key", "bigdata_key", "helius_key", "sec_contact"):
                if body.get(f):
                    s[f] = str(body[f]).strip()
            save_settings(s)
            wake.set() if body.get("refresh") else None
            return self._json({"ok": True})
        if self.path == "/api/schedule":  # Schedule…: new pull times; they start from the next time, no pull now
            s = load_settings()
            try:
                s["schedule"] = clean_schedule(body.get("schedule"))
            except Exception as e:
                return self._json({"error": str(e) if isinstance(e, ValueError) and " " in str(e) else f"Not a time: {e}. Use HH:MM, e.g. 06:30."}, 400)
            s["weekdays_only"] = bool(body.get("weekdays_only"))
            s["schedule_set_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
            s["interval_v"] = INTERVAL_V
            save_settings(s)
            return self._json({"ok": True, "schedule": s["schedule"]})
        if self.path == "/api/card/export":  # Apps → Topic card: one topic as an HTML card or a full Excel workbook, into Topic Log Data/cards/
            try:
                t = str(body.get("topic") or "")
                c = topiccard.card(DATA, t)
                pub = _topic_publish(t)
                fmt = "xlsx" if body.get("format") == "xlsx" else "html"
                path = out_dir("cards") / topiccard.filename(c, fmt)
                if fmt == "xlsx":
                    topiccard.xlsx(c, DATA, path, pub)
                else:
                    path.write_text(topiccard.html(c, pub), encoding="utf-8")
            except ImportError:
                return self._json({"error": "Excel export needs openpyxl."}, 400)
            except Exception as e:
                return self._json({"error": f"{e}"}, 400)
            reveal(path)
            return self._json({"path": str(path), "url": f"/api/files/cards/{urllib.parse.quote(path.name)}" if SERVER else None})
        if self.path == "/api/export":  # ranking + rank changes as PDF or Excel, into Topic Log Data/exports/
            try:
                from dashboard import report
                path = report.export(DATA, out_dir("exports"), "xlsx" if body.get("format") == "xlsx" else "pdf")
            except Exception as e:
                return self._json({"error": f"{e}"}, 400)
            reveal(path)
            return self._json({"path": str(path)})
        if self.path == "/api/export-table":  # any table on the page as a PDF, into Topic Log Data/exports/
            try:
                from dashboard import report
                path = report.table_pdf(str(body.get("title") or "Table"), str(body.get("note") or ""), body.get("header") or [],
                                        body.get("rows") or [], out_dir("exports"))
            except Exception as e:
                return self._json({"error": f"{e}"}, 400)
            reveal(path)
            return self._json({"path": str(path), "url": f"/api/exports/{path.name}" if SERVER else None})
        if self.path == "/api/open-folder":
            reveal(out_dir(body.get("kind")) if body.get("kind") in SUBDIRS else OUT, inside=True)
            return self._json({"ok": True, "path": str(OUT)})
        if self.path == "/api/save":  # "Export JSON for Claude": save to Topic Log Data/digests and copy to the clipboard
            name = pathlib.Path(str(body.get("name") or "topiclog.json")).name
            text = str(body.get("text") or "")
            try:
                folder = out_dir("digests")
            except Exception:
                folder = SUP
            (folder / name).write_text(text, encoding="utf-8")
            copied = False
            try:
                cmd = ["clip"] if WINDOWS else ["pbcopy"] if sys.platform == "darwin" else None
                if cmd:
                    subprocess.run(cmd, input=text.encode("utf-8"), check=True, timeout=10)
                    copied = True
            except Exception:
                pass
            return self._json({"path": str(folder / name), "copied": copied})
        if self.path == "/api/quit":
            if SERVER:
                return self._json({"error": "The server keeps running; close the browser tab instead."}, 400)
            self._json({"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            return
        self._json({"error": "not found"}, 404)


def reveal(path, inside=False):
    """Show a file (or open a folder) in Finder / Explorer."""
    if SERVER:
        return  # nothing to show on a server; the files are in the TopicLog shared drive
    try:
        path = pathlib.Path(path)
        if inside or path.is_dir():
            subprocess.Popen(["explorer", str(path)] if WINDOWS else ["open", str(path)])
        else:
            subprocess.Popen(["explorer", "/select,", str(path)] if WINDOWS else ["open", "-R", str(path)])
    except Exception:
        pass


def free_port(start=8765):
    for p in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit("no free port")


ENV_SETTINGS = {"ADANOS_KEY": "adanos_key", "BIGDATA_KEY": "bigdata_key", "BENZINGA_KEY": "benzinga_key", "HELIUS_KEY": "helius_key",
                "SEC_CONTACT": "sec_contact", "SUPERCAST_TOKEN": "supercast_token", "SUPERCAST_SITE": "supercast_site"}
ENV_KEYS = {"ANTHROPIC_API_KEY": "anthropic_api_key", "ELEVENLABS_API_KEY": "elevenlabs_api_key", "ELEVENLABS_VOICE_ID": "elevenlabs_voice_id",
            "SHOTSTACK_API_KEY": "shotstack_api_key", "SHOTSTACK_ENV": "shotstack_env"}


def seed_from_env():
    """Server mode: keys come from the environment (Coolify variables); a key set in the app later wins."""
    s = load_settings()
    new = {a: os.environ[e] for e, a in ENV_SETTINGS.items() if os.environ.get(e) and not s.get(a)}
    if new:
        s.update(new)
        save_settings(s)
    k = episode.load_keys()
    newk = {a: os.environ[e] for e, a in ENV_KEYS.items() if os.environ.get(e) and not k.get(a)}
    if newk:
        episode.save_keys({**k, **newk})


DRIVE_TEAM = "0AP4jreJP2ZohUk9PVA"  # the TopicLog shared drive
drive_wake = threading.Event()  # set after each pull: sync then


def _rclone():
    for c in (shutil.which("rclone"), "/opt/homebrew/bin/rclone", "/usr/local/bin/rclone", "/usr/bin/rclone",
              str(pathlib.Path.home() / "bin" / "rclone")):
        if c and pathlib.Path(c).is_file():
            return c
    return None


def drive_sync():
    """Copy Topic Log Data to the TopicLog Google shared drive every few minutes with rclone. The Google token comes from
    RCLONE_CONFIG_GDRIVE_TOKEN (server) or the drive_token setting (desktop). Copy only: nothing on the drive is deleted."""
    every = max(5, int(os.environ.get("DRIVE_SYNC_MIN", "360"))) * 60  # after every pull, and every 6 hours
    time.sleep(20)
    while True:
        s = load_settings()
        token = os.environ.get("RCLONE_CONFIG_GDRIVE_TOKEN") or s.get("drive_token")
        rc = _rclone()
        if token and rc and not s.get("drive_off"):
            token = token if isinstance(token, str) else json.dumps(token)
            env = {**os.environ, "RCLONE_CONFIG_GDRIVE_TYPE": "drive", "RCLONE_CONFIG_GDRIVE_SCOPE": "drive",
                   "RCLONE_CONFIG_GDRIVE_TOKEN": token,
                   "RCLONE_CONFIG_GDRIVE_TEAM_DRIVE": os.environ.get("DRIVE_TEAM") or s.get("drive_team") or DRIVE_TEAM}
            dest = "gdrive:" + (os.environ.get("DRIVE_FOLDER") or s.get("drive_folder") or "Topic Log Data")
            try:
                r = subprocess.run([rc, "copy", str(OUT), dest, "--update", "--transfers", "4", "--exclude", ".DS_Store",
                                    "--retries", "5", "--low-level-retries", "20"], capture_output=True, text=True, timeout=1800, env=env)
                state["drive_sync"] = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "ok": r.returncode == 0,
                                       "error": (r.stderr or "").strip()[-300:] if r.returncode else ""}
            except Exception as e:
                state["drive_sync"] = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "ok": False, "error": str(e)}
        elif token and not rc:
            state["drive_sync"] = {"at": None, "ok": False, "error": "rclone not found (Mac: brew install rclone)"}
        drive_wake.wait(timeout=every)
        drive_wake.clear()


def serve():
    """Server mode: listen on all interfaces, no window, run until the container stops."""
    OUT.mkdir(parents=True, exist_ok=True)
    for k in SUBDIRS:
        out_dir(k)
    seed_from_env()
    port = int(os.environ.get("PORT", "8765"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=lambda: (migrate(), scheduler()), daemon=True).start()
    threading.Thread(target=drive_sync, daemon=True).start()
    print(f"Topic Log server on :{port} (password {'on' if PASSWORD else 'OFF'}), data in {OUT}", flush=True)
    srv.serve_forever()


def main():
    if SERVER:
        return serve()
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=lambda: (migrate(), scheduler()), daemon=True).start()
    threading.Thread(target=drive_sync, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    (SUP / "port").write_text(str(port))
    try:
        import webview  # pywebview: a real app window
        webview.create_window("Topic Log", url, width=1520, height=960, min_size=(900, 600))
        webview.start()
        os._exit(0)
    except Exception:
        pass
    if WINDOWS:
        edges = [pathlib.Path(os.environ.get(v, "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
                 for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        edge = next((e for e in edges if e.is_file()), None)
        if edge:
            subprocess.Popen([str(edge), f"--app={url}", f"--user-data-dir={SUP / 'edge'}", "--window-size=1520,960"])
        else:
            webbrowser.open(url)
    elif os.path.exists(chrome := "/Applications/Google Chrome.app"):
        subprocess.Popen(["open", "-na", chrome, "--args", f"--app={url}", f"--user-data-dir={SUP / 'chrome'}",
                          "--window-size=1520,960"])
    else:
        webbrowser.open(url)
    while True:  # keep serving until Quit is pressed in the page
        time.sleep(3600)


if __name__ == "__main__":
    main()
