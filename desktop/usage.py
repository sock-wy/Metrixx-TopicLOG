"""Usage and cost monitor for paid APIs (Support > Tokens & credits).

install() wraps urllib.request.urlopen once, at server start. Every call to a paid API
(Anthropic, ElevenLabs, Shotstack, Adanos, Bigdata.com) is logged to DATA/usage.jsonl with
its units (tokens, characters, rendered minutes, calls) and an estimated cost in USD.
Other hosts pass through untouched. Rates are defaults below; settings.json "usage_rates" overrides them.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import pathlib
import sys
import threading
import time
import urllib.request

DATA: pathlib.Path | None = None
SETTINGS: pathlib.Path | None = None
_lock = threading.Lock()
_orig = None
_seen_renders: set = set()
_state = {"adanos_quota_left": None, "adanos_quota_at": None, "el_sub": None, "el_sub_at": 0.0, "el_sub_err": None}

# USD. Sources (checked 2026-12-19): Anthropic pricing page (Sonnet 5.5 $2 / $10 per MTok, web search $10 per 1,000),
# Shotstack pricing (1 credit = 1 rendered minute; $0.20/min subscription, $0.30/min pay as you go),
# ElevenLabs (1 character = 1 credit with multilingual v2; Creator plan $22 per 100k credits).
RATES = {
    "anthropic_input_per_mtok": 2.0,
    "anthropic_output_per_mtok": 10.0,
    "anthropic_cache_write_per_mtok": 2.5,
    "anthropic_cache_read_per_mtok": 0.2,
    "anthropic_web_search_each": 0.01,
    "elevenlabs_per_1k_chars": 0.22,
    "elevenlabs_per_request_other": 0.0,
    "shotstack_per_minute": 0.20,
    "adanos_per_call": 0.0,
    "bigdata_per_call": 0.0,
}
PLATFORMS = {
    "anthropic": {"name": "Anthropic (Claude)", "unit": "tokens", "bill": "https://console.anthropic.com/settings/billing",
                  "balance": "Not available by API for a normal key. Topic Log adds up its own calls; the Console shows the real balance."},
    "elevenlabs": {"name": "ElevenLabs", "unit": "characters", "bill": "https://elevenlabs.io/app/subscription",
                   "balance": "Read live from ElevenLabs when the key has the User: Read permission."},
    "shotstack": {"name": "Shotstack", "unit": "rendered minutes", "bill": "https://dashboard.shotstack.io/",
                  "balance": "Shotstack has no balance API. Topic Log adds up rendered minutes (1 credit = 1 minute)."},
    "adanos": {"name": "Adanos", "unit": "calls", "bill": "https://adanos.org/",
               "balance": "Monthly quota left, from the header of the last Adanos response."},
    "bigdata": {"name": "Bigdata.com", "unit": "calls", "bill": "https://bigdata.com/",
                "balance": "No balance API. Topic Log counts the calls."},
}
HOSTS = {"api.anthropic.com": "anthropic", "api.elevenlabs.io": "elevenlabs", "api.shotstack.io": "shotstack",
         "api.adanos.org": "adanos", "api.bigdata.com": "bigdata"}
# which feature a call belongs to: first matching function name on the stack, else the module
FUNCS = {"rerank": "Stories rerank", "auto_after_pull": "Stories rerank", "ask": "Ask Claude", "script": "Story script",
         "new": "Script draft", "regenerate": "Script rewrite", "make_audio": "MP3 audio", "make_publish": "Supercast title",
         "_publish_now": "Supercast title", "_publish_quiet": "Supercast title", "meta": "Supercast title", "_ask": "Supercast title",
         "transcribe": "Transcript", "digest": "Pull", "pull": "Pull"}
FIRST = {"plan", "align", "render", "maker"}  # mp4gen steps: the module says it all
MODS = {"stories": "Stories / Ask Claude", "episode": "Script & audio", "publish": "Supercast title", "plan": "Video scene plan",
        "maker": "Video from page", "align": "Video word timings", "render": "Video render", "pipeline": "Pull", "providers": "Pull",
        "server": "Other"}


def rates():
    r = dict(RATES)
    try:
        r.update((json.loads(SETTINGS.read_text()) or {}).get("usage_rates") or {})
    except Exception:
        pass
    return r


def _feature():
    f = sys._getframe(2)
    mod = None
    while f is not None:
        name = f.f_code.co_name
        fn = pathlib.Path(f.f_code.co_filename).stem
        if fn in FIRST:
            return MODS[fn]
        if fn not in ("usage", "request", "client", "util") and name in FUNCS:
            return FUNCS[name]
        if mod is None and fn in MODS:
            mod = MODS[fn]
        f = f.f_back
    return mod or "Other"


def _log(rec):
    if DATA is None:
        return
    rec["at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with _lock:
        DATA.mkdir(parents=True, exist_ok=True)
        with open(DATA / "usage.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")


def _record(platform, path, req_body, status, headers, body, feature):
    r = rates()
    rec = {"platform": platform, "feature": feature, "path": path.split("?")[0][:80], "status": status, "units": {}, "cost": 0.0}
    js = None
    try:
        js = json.loads(body) if body and body[:1] in (b"{", b"[") else None
    except Exception:
        js = None
    if platform == "anthropic":
        u = (js or {}).get("usage") or {}
        if not u:
            return
        inp, out = u.get("input_tokens", 0) or 0, u.get("output_tokens", 0) or 0
        cw, cr = u.get("cache_creation_input_tokens", 0) or 0, u.get("cache_read_input_tokens", 0) or 0
        ws = ((u.get("server_tool_use") or {}).get("web_search_requests") or 0)
        rec["units"] = {"input_tokens": inp, "output_tokens": out, "cache_write": cw, "cache_read": cr, "web_searches": ws, "model": (js or {}).get("model")}
        rec["cost"] = (inp * r["anthropic_input_per_mtok"] + out * r["anthropic_output_per_mtok"] + cw * r["anthropic_cache_write_per_mtok"]
                       + cr * r["anthropic_cache_read_per_mtok"]) / 1e6 + ws * r["anthropic_web_search_each"]
    elif platform == "elevenlabs":
        if "/text-to-speech" in path:
            chars = None
            try:
                chars = len((json.loads(req_body) or {}).get("text") or "")
            except Exception:
                pass
            hc = {k.lower(): v for k, v in headers.items()}.get("character-cost")
            chars = int(hc) if hc and str(hc).isdigit() else chars or 0
            rec["units"] = {"characters": chars}
            rec["cost"] = chars / 1000 * r["elevenlabs_per_1k_chars"]
        elif "/user" in path:
            return
        else:
            rec["units"] = {"requests": 1}
            rec["cost"] = r["elevenlabs_per_request_other"]
    elif platform == "shotstack":
        d = (js or {}).get("response") or {}
        if not (isinstance(d, dict) and d.get("status") == "done" and d.get("id") and d.get("duration") is not None):
            return  # only finished renders cost credits; uploads and polling are free
        if d["id"] in _seen_renders:
            return
        _seen_renders.add(d["id"])
        mins = float(d.get("duration") or 0) / 60
        rec["units"] = {"minutes": round(mins, 3), "render_id": d["id"]}
        rec["cost"] = mins * r["shotstack_per_minute"]
    elif platform in ("adanos", "bigdata"):  # hundreds of calls per pull: one line per minute per feature
        left = {k.lower(): v for k, v in headers.items()}.get("x-ratelimit-remaining-monthly") if platform == "adanos" else None
        if left is not None:
            _state["adanos_quota_left"], _state["adanos_quota_at"] = left, time.time()
        with _lock:
            a = _agg.setdefault((platform, feature), {"platform": platform, "feature": feature, "path": rec["path"], "status": status, "units": {"calls": 0}, "cost": 0.0, "t0": time.time()})
            a["units"]["calls"] += 1
            a["cost"] += r[f"{platform}_per_call"]
            if left is not None:
                a["quota_left"] = left
        flush()
        return
    rec["cost"] = round(rec["cost"], 6)
    _log(rec)


_agg: dict = {}


def flush(force=False):
    for k in list(_agg):
        a = _agg[k]
        if force or time.time() - a["t0"] > 60:
            _agg.pop(k, None)
            a.pop("t0", None)
            a["cost"] = round(a["cost"], 6)
            _log(a)


class _Resp(io.BytesIO):
    """Stands in for the HTTP response after its body was read: read(), headers, status, context manager."""

    def __init__(self, raw, body):
        super().__init__(body)
        self.headers, self.status, self.url, self.code, self.reason = raw.headers, getattr(raw, "status", 200), raw.geturl(), getattr(raw, "status", 200), getattr(raw, "reason", "")

    def getheader(self, k, d=None):
        return self.headers.get(k, d)

    def getheaders(self):
        return list(self.headers.items())

    def info(self):
        return self.headers

    def geturl(self):
        return self.url

    def getcode(self):
        return self.status


def _wrapped(req, *a, **kw):
    url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    host = url.split("/")[2] if "://" in url else ""
    platform = HOSTS.get(host)
    if not platform:
        return _orig(req, *a, **kw)
    feature = _feature()
    raw = _orig(req, *a, **kw)  # HTTP errors raise as before and are not billed
    try:
        body = raw.read()
    finally:
        raw.close()
    try:
        data = req.data if isinstance(req, urllib.request.Request) else kw.get("data") or (a[0] if a else None)
        _record(platform, url.split(host, 1)[1], data if isinstance(data, (bytes, bytearray)) else b"", getattr(raw, "status", 200), raw.headers, body, feature)
    except Exception:
        pass
    return _Resp(raw, body)


def install(data_dir, settings_path):
    global DATA, SETTINGS, _orig
    DATA, SETTINGS = pathlib.Path(data_dir), pathlib.Path(settings_path)
    if _orig is None:
        _orig = urllib.request.urlopen
        urllib.request.urlopen = _wrapped


# ---------------------------------------------------------------- reading it back
def _rows():
    p = DATA / "usage.jsonl" if DATA else None
    if not p or not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def _elevenlabs_sub(keys):
    k = (keys or {}).get("elevenlabs_api_key")
    if not k:
        return None, "No ElevenLabs key."
    if time.time() - _state["el_sub_at"] < 600:
        return _state["el_sub"], _state["el_sub_err"]
    sub, err = None, None
    try:
        req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": k})
        with (_orig or urllib.request.urlopen)(req, timeout=15) as r:
            d = json.loads(r.read())
        sub = {"tier": d.get("tier"), "used": d.get("character_count"), "limit": d.get("character_limit"),
               "resets": d.get("next_character_count_reset_unix")}
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")
        err = ("This key cannot read the balance: in ElevenLabs, give the API key the User: Read permission."
               if "user_read" in msg or e.code == 401 else f"ElevenLabs HTTP {e.code}")
    except Exception as e:
        err = str(e)[:120]
    _state.update(el_sub=sub, el_sub_err=err, el_sub_at=time.time())
    return sub, err


def report(keys=None, adanos_quota=None):
    flush(force=True)
    rows = _rows()
    now = dt.datetime.now(dt.timezone.utc)
    month = now.strftime("%Y-%m")
    today = now.date().isoformat()
    plats = {}
    for p in PLATFORMS:
        plats[p] = {"id": p, **PLATFORMS[p], "month_cost": 0.0, "all_cost": 0.0, "today_cost": 0.0, "month_units": {}, "calls": 0, "last": None}
    feats = {}
    for r in rows:
        p = plats.get(r.get("platform"))
        if not p:
            continue
        c = r.get("cost") or 0
        p["all_cost"] += c
        p["calls"] += 1
        p["last"] = r.get("at")
        if (r.get("at") or "").startswith(month):
            p["month_cost"] += c
            for k, v in (r.get("units") or {}).items():
                if isinstance(v, (int, float)):
                    p["month_units"][k] = p["month_units"].get(k, 0) + v
        if (r.get("at") or "").startswith(today):
            p["today_cost"] += c
    # cost per run of each feature: group calls that belong to the same run (same feature within 15 minutes)
    runs = {}
    for r in rows:
        f = r.get("feature") or "Other"
        t = dt.datetime.fromisoformat(r["at"]) if r.get("at") else now
        lst = runs.setdefault(f, [])
        if lst and (t - lst[-1]["end"]).total_seconds() < 900:
            lst[-1]["cost"] += r.get("cost") or 0
            lst[-1]["end"] = t
            lst[-1]["platforms"].add(r.get("platform"))
        else:
            lst.append({"cost": r.get("cost") or 0, "end": t, "platforms": {r.get("platform")}})
    for f, lst in runs.items():
        cs = [x["cost"] for x in lst]
        feats[f] = {"feature": f, "runs": len(cs), "avg": sum(cs) / len(cs), "last": cs[-1], "max": max(cs),
                    "platforms": sorted({p for x in lst for p in x["platforms"] if p})}
    el, el_err = _elevenlabs_sub(keys)
    left = _state["adanos_quota_left"] if _state["adanos_quota_left"] is not None else adanos_quota
    plats["elevenlabs"]["live"] = el
    plats["elevenlabs"]["live_error"] = el_err
    plats["adanos"]["live"] = {"quota_left": left} if left is not None else None
    for p in plats.values():
        for k in ("month_cost", "all_cost", "today_cost"):
            p[k] = round(p[k], 4)
    recent = [r for r in rows[-60:]][::-1]
    return {"since": rows[0]["at"] if rows else None, "rates": rates(), "platforms": list(plats.values()),
            "features": sorted(feats.values(), key=lambda x: -x["avg"]), "recent": recent,
            "month_total": round(sum(p["month_cost"] for p in plats.values()), 4),
            "estimates": ESTIMATES}


# typical cost per action before Topic Log has logged its own runs (Dec 19 2026 run on a 4:42 episode)
ESTIMATES = [
    {"action": "One pull (05:00 or 17:00 CT)", "how": "about 480 Adanos calls (out of the monthly quota), Bigdata.com prices, a short Claude digest", "usd": "about $0.05 in Claude; Adanos and Bigdata come out of their plans"},
    {"action": "Stories rerank", "how": "Claude reads the whole pull (~40k in, ~6k out tokens)", "usd": "about $0.15"},
    {"action": "Ask Claude (one question)", "how": "~8k in, ~800 out tokens, up to 3 web searches", "usd": "about $0.03 to $0.06"},
    {"action": "Script draft", "how": "~25k in, ~3k out tokens, ~5 web searches", "usd": "about $0.12"},
    {"action": "MP3 audio (4–5 min)", "how": "~4,000 characters of ElevenLabs", "usd": "about $0.90"},
    {"action": "MP4 video (4–5 min)", "how": "word timings, Claude scene plan (~30k in, ~6k out), Shotstack render 4.7 min", "usd": "about $1.10 ($0.94 Shotstack + $0.15 Claude)"},
    {"action": "Supercast title", "how": "~6k in, ~300 out tokens", "usd": "about $0.02"},
]
