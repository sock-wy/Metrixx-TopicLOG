"""Step 3: prices for the price scenes, the facts the chart shows, and checks of the plan's numbers against the script."""
from __future__ import annotations

import datetime as dt
import re
import statistics
import sys
import urllib.parse

from .util import http

sys.path.insert(0, __import__("pathlib").Path(__file__).resolve().parents[1].as_posix())


def _yahoo_daily(sym, start):
    p1 = int(dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc).timestamp())
    q = urllib.parse.urlencode({"period1": p1, "period2": int(dt.datetime.now(dt.timezone.utc).timestamp()), "interval": "1d"})
    d = http("GET", f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?{q}")
    r = d["chart"]["result"][0]
    q0 = r["indicators"]["quote"][0]
    off = r.get("meta", {}).get("gmtoffset", 0)
    out = []
    for t, o, h, lo, c, v in zip(r.get("timestamp") or [], q0["open"], q0["high"], q0["low"], q0["close"], q0["volume"]):
        if c is None:
            continue
        day = dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date()
        ts = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp() * 1000)
        out.append({"timestamp": ts, "open": round(o, 4), "hi": round(h, 4), "lo": round(lo, 4), "close": round(c, 4), "volume": int(v or 0)})
    return out


def candles(sym, start, keys):
    """Daily candles: Benzinga (US stocks / ETFs, with a key), Binance public data (crypto pairs), else Yahoo."""
    from dashboard import providers
    tried = []
    if sym.upper().endswith("-USD"):
        try:
            c = providers.binance_daily(sym.upper().replace("-USD", "USDT"), 1000)
            c = [x for x in c if x["timestamp"] >= _ms(start)]
            if c:
                return c, "Binance"
        except Exception as e:
            tried.append(f"Binance: {e}")
    if keys.get("bigdata_key") and providers.is_equity_symbol(sym):
        try:
            c = providers.bigdata_daily(sym, start, keys["bigdata_key"])
            if c:
                return c, "Bigdata.com"
        except Exception as e:
            tried.append(f"Bigdata.com: {e}")
    if keys.get("benzinga_key") and providers.is_equity_symbol(sym):
        try:
            c = providers.benzinga_daily(sym, start, keys["benzinga_key"])
            if c:
                return c, "Benzinga"
        except Exception as e:
            tried.append(f"Benzinga: {e}")
    try:
        return _yahoo_daily(sym, start), "Yahoo Finance"
    except Exception as e:
        tried.append(f"Yahoo: {e}")
    raise RuntimeError("; ".join(tried))


def _ms(day):
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


def facts(cs, event_date):
    days = [dt.datetime.fromtimestamp(c["timestamp"] / 1000, dt.timezone.utc).date().isoformat() for c in cs]
    i = max([k for k, d in enumerate(days) if d <= event_date] or [len(cs) - 1])
    closes = [c["close"] for c in cs]
    rets = [closes[k] / closes[k - 1] - 1 for k in range(1, len(closes))]
    f = {"date": days[i], "close": round(closes[i], 2)}
    if i >= 1:
        f["move_pct"] = round(rets[i - 1] * 100, 2)
    if i >= 22:
        sd = statistics.stdev(rets[i - 21:i - 1])
        f["sigma"] = round(abs(rets[i - 1]) / sd, 1) if sd else None
        f["sd_pct"] = round(sd * 100, 3)  # 20-day daily σ, for the ±σ bands on the chart
        f["prev_close"] = round(closes[i - 1], 4)
        vols = [c["volume"] for c in cs[i - 20:i] if c["volume"]]
        f["volume_vs_20d"] = round(cs[i]["volume"] / statistics.mean(vols), 1) if vols and cs[i]["volume"] else None
    prev_year = [c for c, d in zip(closes, days) if d[:4] < days[i][:4]]
    if prev_year:
        f["ytd_pct"] = round((closes[i] / prev_year[-1] - 1) * 100, 1)
    return f, cs[: i + 1 + 3]  # the chart ends a few days after the event


NUM = re.compile(r"[-+−]?\$?\d[\d,]*(?:\.\d+)?")


def _digits(s):
    return {re.sub(r"[^\d.]", "", m).strip(".") for m in NUM.findall(str(s).replace("−", "-")) if re.sub(r"[^\d]", "", m)}


# ---------------------------------------------------------------- indicators (computed here; the chart only draws them)
def _sma(xs, n):
    out, run = [], 0.0
    for i, x in enumerate(xs):
        run += x
        if i >= n:
            run -= xs[i - n]
        out.append(run / n if i >= n - 1 else None)
    return out


def _ema(xs, n):
    k, out, e = 2 / (n + 1), [], None
    for x in xs:
        e = x if e is None else x * k + e * (1 - k)
        out.append(e)
    return out


def indicators(cs, names):
    """MA20/50/200, Bollinger (20, 2σ), RSI 14 (Wilder), MACD 12/26/9. Returns {name: [[ms, value], ...]}."""
    closes, ts, out = [c["close"] for c in cs], [c["timestamp"] for c in cs], {}
    pack = lambda vals: [[t, round(v, 4)] for t, v in zip(ts, vals) if v is not None]  # noqa: E731
    for nm in names or []:
        nm = str(nm).lower().replace(" ", "")
        if nm in ("ma20", "ma50", "ma200"):
            out[nm] = pack(_sma(closes, int(nm[2:])))
        elif nm in ("bollinger", "bb"):
            m = _sma(closes, 20)
            sd = [statistics.pstdev(closes[i - 19:i + 1]) if i >= 19 else None for i in range(len(closes))]
            out["bb_upper"] = pack([a + 2 * b if a is not None and b is not None else None for a, b in zip(m, sd)])
            out["bb_lower"] = pack([a - 2 * b if a is not None and b is not None else None for a, b in zip(m, sd)])
        elif nm in ("rsi", "rsi14"):
            g = l = 0.0
            r = [None]
            for i in range(1, len(closes)):
                d = closes[i] - closes[i - 1]
                up, dn = max(d, 0), max(-d, 0)
                if i <= 14:
                    g += up / 14
                    l += dn / 14
                    r.append(None if i < 14 else (100 - 100 / (1 + g / l) if l else 100.0))
                else:
                    g, l = (g * 13 + up) / 14, (l * 13 + dn) / 14
                    r.append(100 - 100 / (1 + g / l) if l else 100.0)
            out["rsi14"] = pack(r)
        elif nm == "macd":
            m = [a - b for a, b in zip(_ema(closes, 12), _ema(closes, 26))]
            sig = _ema(m, 9)
            out["macd"] = pack([None] * 25 + m[25:])
            out["macd_signal"] = pack([None] * 33 + sig[33:])
            out["macd_hist"] = pack([None] * 33 + [a - b for a, b in zip(m[33:], sig[33:])])
    return out


# ---------------------------------------------------------------- prediction markets (Kalshi, public API)
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _kget(url, tries=4):
    import time
    for i in range(tries):
        try:
            return http("GET", url)
        except Exception as e:
            if "429" not in str(e) or i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def kalshi_history(ticker, markets=None, days=90, top=3):
    """Daily YES probability for a Kalshi event (or one market), its most traded markets unless `markets` names them."""
    try:
        ev = _kget(f"{KALSHI}/events/{urllib.parse.quote(ticker)}?with_nested_markets=true")
    except Exception:
        m = _kget(f"{KALSHI}/markets/{urllib.parse.quote(ticker)}")["market"]
        ev = _kget(f"{KALSHI}/events/{urllib.parse.quote(m['event_ticker'])}?with_nested_markets=true")
        markets = markets or [ticker]
    e = ev.get("event") or {}
    ms = e.get("markets") or ev.get("markets") or []
    if markets:
        ms = [m for m in ms if m["ticker"] in markets]
    else:
        vol = lambda m: _num(m.get("volume_fp")) or _num(m.get("volume")) or 0  # noqa: E731
        ms = sorted([m for m in ms if vol(m) > 0] or ms, key=lambda m: -vol(m))[:top]
    end = int(dt.datetime.now(dt.timezone.utc).timestamp())
    series = []
    for m in ms:
        __import__("time").sleep(0.4)
        try:
            cs = _kget(f"{KALSHI}/series/{e['series_ticker']}/markets/{m['ticker']}/candlesticks"
                         f"?start_ts={end - int(days) * 86400}&end_ts={end}&period_interval=1440").get("candlesticks") or []
        except Exception:
            continue  # one market without history does not stop the chart
        pts = []
        for c in cs:
            v = _num((c.get("price") or {}).get("close_dollars"))
            if v is None:
                b, a = _num((c.get("yes_bid") or {}).get("close_dollars")), _num((c.get("yes_ask") or {}).get("close_dollars"))
                v = (a + b) / 2 if a is not None and b is not None and b > 0 else None
            if v is not None:
                pts.append([int(c["end_period_ts"]) * 1000, round(v * 100, 1)])
        if pts:
            series.append({"market": m["ticker"], "label": m.get("yes_sub_title") or m.get("subtitle") or m["ticker"], "points": pts})
    if not series:
        raise ValueError(f"no price history for {ticker}")
    return {"title": e.get("title"), "event": e.get("event_ticker"), "series": series}


# ---------------------------------------------------------------- US Treasury yield curve (public CSV)
TENORS = {"1 Mo": 1, "1.5 Month": 1.5, "2 Mo": 2, "3 Mo": 3, "4 Mo": 4, "6 Mo": 6, "1 Yr": 12, "2 Yr": 24, "3 Yr": 36,
          "5 Yr": 60, "7 Yr": 84, "10 Yr": 120, "20 Yr": 240, "30 Yr": 360}


def _treasury_year(y):
    import csv
    import io
    url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
           f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
    txt = http("GET", url, raw=True)
    rows = {}
    for r in csv.DictReader(io.StringIO(txt if isinstance(txt, str) else txt.decode())):
        d = dt.datetime.strptime(r["Date"], "%m/%d/%Y").date()
        rows[d] = [[TENORS[k], float(v)] for k, v in r.items() if k in TENORS and v not in ("", None)]
    return rows


def yield_curve(on=None, compare=("1m", "1y")):
    on = dt.date.fromisoformat(on) if on else dt.date.today()
    rows = {}
    for y in (on.year, on.year - 1):
        try:
            rows.update(_treasury_year(y))
        except Exception:
            pass
    days = sorted(d for d in rows if d <= on)
    if not days:
        raise ValueError("no Treasury yield data")
    pick = lambda target: max((d for d in days if d <= target), default=None)  # noqa: E731
    want = [("latest", days[-1])] + [(c, pick(days[-1] - dt.timedelta(days={"1w": 7, "1m": 30, "3m": 91, "6m": 182, "1y": 365}[c])))
                                     for c in compare if c in ("1w", "1m", "3m", "6m", "1y")]
    return {"curves": [{"key": k, "date": d.isoformat(), "points": rows[d]} for k, d in want if d],
            "source": "U.S. Treasury daily par yield curve"}


def run(plan: dict, script: str, keys: dict, digest: dict | None = None) -> tuple[dict, list]:
    data, checks = {"prices": {}}, []
    for s in plan["scenes"]:
        if s["type"] == "compare":  # several instruments, rebased to 0% at the start of the window
            for t in (s.get("tickers") or [])[:5]:
                if t in data["prices"]:
                    continue
                ev = s.get("event_date") or plan.get("date") or dt.date.today().isoformat()
                try:
                    cs, src = candles(t, (dt.date.fromisoformat(ev) - dt.timedelta(days=int(s.get("days") or 60) * 1.6 + 20)).isoformat(), keys)
                    f, cs = facts(cs, ev)
                    data["prices"][t] = {"candles": cs, "facts": f}
                    s.setdefault("source", f"{src} daily closes")
                except Exception as e:
                    checks.append({"level": "error", "scene": s.get("kicker") or "compare", "msg": f"No prices for {t}: {e}"})
            continue
        if s["type"] == "probability":
            try:
                h = kalshi_history(s.get("market") or s.get("event") or "", s.get("markets"), int(s.get("days") or 90))
                data.setdefault("prob", {})[s.get("market") or s.get("event")] = h
                s.setdefault("source", "Kalshi, daily YES price")
            except Exception as e:
                checks.append({"level": "error", "scene": s.get("kicker") or "probability", "msg": f"No Kalshi history for {s.get('market') or s.get('event')}: {e}"})
            continue
        if s["type"] == "yieldcurve":
            try:
                data["curve"] = yield_curve(s.get("date") or plan.get("date"), tuple(s.get("compare") or ("1m", "1y")))
                s.setdefault("source", data["curve"]["source"])
            except Exception as e:
                checks.append({"level": "error", "scene": s.get("kicker") or "yield curve", "msg": f"No Treasury yields: {e}"})
            continue
        if s["type"] != "price" or not s.get("ticker"):
            continue
        ev = s.get("event_date") or plan.get("date") or dt.date.today().isoformat()
        start = (dt.date.fromisoformat(ev) - dt.timedelta(days=int(s.get("days") or 130) * 1.6 + 45)).isoformat()
        try:
            cs, src = candles(s["ticker"], start, keys)
        except Exception as e:
            checks.append({"level": "error", "scene": s.get("kicker") or "price", "msg": f"No prices for {s['ticker']}: {e}"})
            continue
        f, cs = facts(cs, ev)
        f["source"] = src
        data["prices"][s["ticker"]] = {"candles": cs, "facts": f, "ind": indicators(cs, s.get("indicators"))}
        s.setdefault("source", f"{src} daily prices, to {f['date']}")
        said = {abs(float(x)) for x in _digits(script) if x.replace(".", "").isdigit() and "." in x}
        if "move_pct" in f and not any(abs(abs(f["move_pct"]) - v) < 0.06 for v in said):
            near = [v for v in said if abs(abs(f["move_pct"]) - v) < 3]
            if near:
                checks.append({"level": "warn", "scene": "price", "msg": f"{s['ticker']} moved {f['move_pct']}% on {f['date']} (data); the script says {sorted(near)[0]}%."})
    # every number on screen should be in the script or the digest
    pool = _digits(script) | (_digits(__import__("json").dumps(digest)) if digest else set())
    for n in plan.get("numbers", []):
        ds = _digits(n.get("value"))
        if ds and not ds & pool:
            checks.append({"level": "warn", "scene": n.get("what", ""), "msg": f"{n.get('value')} ({n.get('what')}) is not in the script or the digest."})
    return data, checks
