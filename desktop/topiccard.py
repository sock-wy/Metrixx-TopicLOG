"""Topic card (Apps → Topic card): one topic from the latest pull as a short HTML card or a full Excel workbook.

card(data_dir, topic)            -> dict with everything known about the topic and the market at this pull
html(c, publish=None)            -> a self-contained one-page card in the Metrixx Market Status look (short)
xlsx(c, data_dir, path, publish) -> workbook: this topic in full (every field, rank history, markets, news, prices)
                                    plus the whole-market sheets of the ranking export (ranking, categories, changes...)
"""
from __future__ import annotations

import datetime as dt
import html as _h
import json
import math
import pathlib

from dashboard import rankhist, report

DISCLAIMER = ("Metrixx provides education and information services exclusively, never advice or trade recommendations. "
              "Topic Log describes what is being watched, not what to trade.")
INPUTS = [("attention_shift", "Attention vs normal", "Mentions on Reddit, X and news vs the topic's own 20-day normal"),
          ("attention_x", "X attention vs normal", "The same, on X only"),
          ("volume_abn", "Trading volume vs normal", "Volume so far today vs the same hours of the last 20 sessions"),
          ("momentum", "Size of the price move", "24h move in typical days (sigma)"),
          ("money_stock", "Prediction-market money", "Kalshi + Polymarket open interest vs its normal")]
LABELS = {"pick_rank": "Rank (of record)", "pick_score": "Score (0-1)", "pick_tier": "Tier", "price": "Price", "chg_24h": "Change 24h",
          "chg_5d": "Change 5 days", "catalyst": "Next catalyst", "catalyst_in_trading_days": "Catalyst in (trading days)",
          "asset_class": "Category", "origin": "Found by", "n_events": "Prediction-market events", "abnormal_move": "Move in sigma (signed)",
          "demand_score": "Demand score (w0)", "rank": "Rank by demand score", "is_new": "New topic", "gate": "Gate (why not scored)"}


def _load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pctile(rows, key, v):
    vals = [r.get(key) for r in rows if r.get("pick_rank") and _num(r.get(key))]
    if not vals or not _num(v):
        return None
    return sum(1 for x in vals if x <= v) / len(vals)


def topics(data_dir: pathlib.Path) -> list:
    rows = _load(data_dir / "topic_log.json", [])
    ranked = sorted((r for r in rows if r.get("pick_rank")), key=lambda r: r["pick_rank"])
    return [{"topic": r["topic"], "name": r.get("name"), "rank": r["pick_rank"]} for r in ranked]


def card(data_dir: pathlib.Path, topic: str) -> dict:
    rows = _load(data_dir / "topic_log.json", [])
    r = next((x for x in rows if x.get("topic") == topic), None)
    if not r:
        raise ValueError(f"{topic} is not in the latest pull.")
    run_ts = r.get("run_ts")
    scored = [x for x in rows if x.get("pick_rank")]
    ranked = sorted(scored, key=lambda x: x["pick_rank"])
    dig = (_load(data_dir / "claude_digest.json", [{}]) or [{}])[0] or {}
    hist = [h for h in _load(data_dir / "score_history.json", []) if h.get("topic") == topic]
    hist.sort(key=lambda h: h.get("run_ts") or "")
    prev = next((h for h in reversed(hist) if h.get("run_ts") != run_ts and h.get("pick_rank")), None)
    events = sorted((e for e in _load(data_dir / "events.json", []) if e.get("topic") == topic),
                    key=lambda e: -(e.get("volume_24h") or 0))
    news = [n for n in _load(data_dir / "news.json", []) if n.get("topic") == topic]
    md = next((m for m in _load(data_dir / "market_data.json", []) if m.get("topic") == topic), None)
    brief = {b.get("section"): b.get("text") for b in _load(data_dir / "briefing.json", [])}
    inputs = [{"key": k, "label": lab, "what": what, "value": r.get(k), "pct": _pctile(rows, k, r.get(k))} for k, lab, what in INPUTS]
    return {"topic": topic, "name": r.get("name") or topic, "row": r, "run_ts": run_ts,
            "run_et": rankhist.to_et(run_ts) if run_ts else "", "run_ct": rankhist.to_ct(run_ts) if run_ts else "",
            "rank": r.get("pick_rank"), "of": len(scored), "prev_rank": prev.get("pick_rank") if prev else None,
            "category": rankhist.CATEGORIES.get(r.get("asset_class"), r.get("asset_class")),
            "inputs": inputs, "history": hist, "events": events, "news": news, "market": md, "briefing": brief,
            "top5": [{"rank": x["pick_rank"], "topic": x["topic"], "name": x.get("name")} for x in ranked[:5]],
            "sectors": dig.get("sectors") or {}, "digest_run": dig.get("run") or {},
            "glossary": dig.get("glossary") or {},
            "digest": next((t for t in dig.get("top") or [] if t.get("topic") == topic), None),
            "mentions": [{"platform": lab, "today": r.get(f"ad_mentions_{k}"), "normal": r.get(f"ad_base_{k}"), "buzz": r.get(f"ad_buzz_{k}"),
                          "chg_3d": r.get(f"ad_ment3_chg_{k}"), "sent_chg": r.get(f"ad_sent_d_{k}")} for k, lab in (("x", "X"), ("reddit", "Reddit"), ("news", "News"))
                         if _num(r.get(f"ad_mentions_{k}")) or _num(r.get(f"ad_base_{k}"))],
            "peers": [{"rank": x["pick_rank"], "topic": x["topic"], "name": x.get("name"), "score": x.get("pick_score"), "chg_24h": x.get("chg_24h")}
                      for x in ranked if x.get("asset_class") == r.get("asset_class")][:8],
            "sector_table": sorted((x for x in _load(data_dir / "sectors.json", []) if x.get("platform") == "news"), key=lambda x: x.get("rank") or 99)[:8]}


# ------------------------------------------------------------------ HTML card
def _e(s):
    return _h.escape("" if s is None else str(s))


def _pn(v, suffix=""):
    return "–" if not _num(v) else f"{v * 100:.0f}{suffix}"


def _fmt(v, spec):
    return "–" if not _num(v) else format(v, spec)


def _pc(v, digits=1):
    if not _num(v):
        return "–"
    cls = "neg" if v < 0 else "pos" if v > 0 else ""
    return f'<span class="{cls}">{"+" if v > 0 else ""}{v * 100:.{digits}f}%</span>'


def _ord(n):
    n = int(round(n))
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _news_tone(c):
    d = (c.get("digest") or {}).get("news") or {}
    if d.get("articles_2d"):
        pos, neg = d.get("positive") or 0, d.get("negative") or 0
        return {"n": d["articles_2d"], "pos": pos, "neg": neg, "neu": max(0, d["articles_2d"] - pos - neg)}
    lab = [n.get("label") for n in c["news"]]
    if not lab:
        return None
    return {"n": len(lab), "pos": lab.count("positive"), "neg": lab.count("negative"), "neu": len(lab) - lab.count("positive") - lab.count("negative")}


def _low(s):
    return s if len(s) > 1 and s[1] == " " or s[:2].isupper() else s[:1].lower() + s[1:]


def intro(c: dict) -> list:
    """Plain-English paragraphs about the topic, built only from the numbers on the card."""
    r, out = c["row"], []
    move = ""
    if c["prev_rank"]:
        n = c["prev_rank"] - c["rank"]
        move = f", {'up' if n > 0 else 'down'} {abs(n)} place{'s' if abs(n) != 1 else ''} from #{c['prev_rank']} at the previous pull" if n else ", the same place as at the previous pull"
    out.append(f"{c['name']} ({c['topic']}, {c['category'] or 'topic'}) ranks #{c['rank']} of {c['of']} scored topics at the {c['run_et']} ET pull{move}. "
               f"The rank says how likely the topic is to carry today's MYCAST episode; it is not a view on the price.")
    strong = sorted((i for i in c["inputs"] if _num(i["pct"])), key=lambda i: -i["pct"])
    if strong:
        top = [f"{_low(i['label'])} ({_ord(i['pct'] * 100)} percentile)" for i in strong[:2] if i["pct"] >= 0.6]
        weak = [_low(i["label"]) for i in strong if i["pct"] < 0.3]
        if top:
            out.append("What lifts it most: " + " and ".join(top) + "." + (f" Weaker: {', '.join(weak)}." if weak else ""))
    bits = []
    if _num(r.get("chg_24h")):
        bits.append(f"the price moved {r['chg_24h'] * 100:+.1f}% in 24 hours" + (f" ({abs(r['abnormal_move']):.1f} times a typical day's move)" if _num(r.get("abnormal_move")) else "")
                    + (f" and {r['chg_5d'] * 100:+.1f}% over 5 days" if _num(r.get("chg_5d")) else ""))
    loud = [m for m in c["mentions"] if _num(m["today"]) and _num(m["normal"]) and m["normal"] > 0]
    if loud:
        m = max(loud, key=lambda m: m["today"] / m["normal"])
        bits.append(f"{m['platform']} mentions are {m['today']:,.0f} against a normal {m['normal']:,.0f} a day ({m['today'] / m['normal']:.1f}×)")
    if bits:
        out.append("In numbers: " + "; ".join(bits) + ".")
    tone = _news_tone(c)
    ev = (c.get("digest") or {}).get("events") or [{"title": e.get("title"), "price": e.get("top_price"), "source": e.get("source")} for e in c["events"][:2]]
    extra = []
    if tone:
        extra.append(f"{tone['n']} news articles in two days, {tone['pos']} positive and {tone['neg']} negative")
    if ev and _num(ev[0].get("price")):
        extra.append(f"on {(ev[0].get('source') or 'prediction markets').title()}, \"{ev[0]['title']}\" leads at {ev[0]['price'] * 100:.0f}%")
    if r.get("catalyst"):
        extra.append(f"next catalyst: {r['catalyst']}" + (f" in {r['catalyst_in_trading_days']} trading days" if _num(r.get("catalyst_in_trading_days")) else ""))
    if extra:
        out.append("Around it: " + "; ".join(extra) + ".")
    return out


# --- small SVG charts (dark Metrixx look) --------------------------------------------------
_AX = 'font-family="IBM Plex Mono,monospace" font-size="10" fill="#A9A7B0"'


def _rank_chart(hist):
    pts = [(h["run_ts"], h["pick_rank"], h.get("pick_score")) for h in hist if h.get("pick_rank")][-30:]
    if len(pts) < 2:
        return ""
    w, ht, l, rpad, t, b = 640, 210, 44, 14, 14, 30
    worst = max(p[1] for p in pts)
    top = max(5, worst)
    X = lambda i: l + i * (w - l - rpad) / (len(pts) - 1)
    Y = lambda rk: t + (rk - 1) / max(1, top - 1) * (ht - t - b)
    ticks = sorted({1, max(1, round(top / 4)), max(1, round(top / 2)), max(1, round(3 * top / 4)), top})
    g = "".join(f'<line x1="{l}" x2="{w - rpad}" y1="{Y(k):.1f}" y2="{Y(k):.1f}" stroke="#2C2D31"/><text x="{l - 8}" y="{Y(k) + 3:.1f}" text-anchor="end" {_AX}>#{k}</text>' for k in ticks)
    step = max(1, len(pts) // 6)
    xl = "".join(f'<text x="{X(i):.1f}" y="{ht - 10}" text-anchor="middle" {_AX}>{rankhist.to_et(p[0])[5:10].replace("-", "/")}</text>' for i, p in enumerate(pts) if i % step == 0 or i == len(pts) - 1)
    d = " ".join(f"{'M' if i == 0 else 'L'}{X(i):.1f},{Y(p[1]):.1f}" for i, p in enumerate(pts))
    area = d + f" L{X(len(pts) - 1):.1f},{ht - b} L{X(0):.1f},{ht - b} Z"
    dots = "".join(f'<circle cx="{X(i):.1f}" cy="{Y(p[1]):.1f}" r="{4 if i == len(pts) - 1 else 2.2}" fill="{"#CE98D5" if i == len(pts) - 1 else "#96519E"}"><title>{rankhist.to_et(p[0])} ET · #{p[1]}{f" · score {p[2]:.2f}" if _num(p[2]) else ""}</title></circle>' for i, p in enumerate(pts))
    return (f'<svg viewBox="0 0 {w} {ht}" class="chart" role="img" aria-label="Rank at the last {len(pts)} pulls">'
            f'<defs><linearGradient id="ga" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#96519E" stop-opacity=".35"/><stop offset="1" stop-color="#96519E" stop-opacity="0"/></linearGradient></defs>'
            f'{g}<path d="{area}" fill="url(#ga)"/><path d="{d}" fill="none" stroke="#96519E" stroke-width="2.2" stroke-linejoin="round"/>{dots}{xl}</svg>'
            f'<p class="note">Rank at each of the last {len(pts)} pulls (higher on the chart = better). From #{pts[0][1]} to #{pts[-1][1]}; best #{min(p[1] for p in pts)}, worst #{worst}.</p>')


def _hbars(rows, fmt=lambda v: f"{v * 100:.0f}%", vmax=1.0):
    """rows: (label, value, note)"""
    out = []
    for lab, v, note in rows:
        wv = 0 if not _num(v) else max(0, min(1, v / vmax)) * 100
        out.append(f'<div class="bar"><span title="{_e(note)}">{_e(lab)}</span><div class="track"><i style="width:{wv:.0f}%"></i></div><b>{"–" if not _num(v) else fmt(v)}</b></div>'
                   + (f'<div class="bar-note">{_e(note)}</div>' if note else ""))
    return "".join(out)


def _mentions_chart(ms):
    ms = [m for m in ms if _num(m["today"]) or _num(m["normal"])]
    if not ms:
        return ""
    w, ht, l, b, t = 760, 200, 60, 34, 16
    vmax = max([m["today"] or 0 for m in ms] + [m["normal"] or 0 for m in ms] + [1])
    gw = (w - l - 10) / len(ms)
    bw = min(46, gw / 3.2)
    H = lambda v: (v or 0) / vmax * (ht - t - b)
    parts = [f'<line x1="{l}" x2="{w - 10}" y1="{ht - b}" y2="{ht - b}" stroke="#36373C"/>']
    for k in (0.5, 1):
        y = ht - b - k * (ht - t - b)
        parts.append(f'<line x1="{l}" x2="{w - 10}" y1="{y:.1f}" y2="{y:.1f}" stroke="#2C2D31"/><text x="{l - 8}" y="{y + 3:.1f}" text-anchor="end" {_AX}>{vmax * k:,.0f}</text>')
    for i, m in enumerate(ms):
        cx = l + gw * i + gw / 2
        for j, (v, col, lab) in enumerate(((m["normal"], "#4A4B52", "normal day"), (m["today"], "#96519E", "latest day"))):
            x = cx - bw - 3 + j * (bw + 6)
            parts.append(f'<rect x="{x:.1f}" y="{ht - b - H(v):.1f}" width="{bw:.1f}" height="{max(1, H(v)):.1f}" rx="3" fill="{col}"><title>{m["platform"]} {lab}: {0 if not _num(v) else v:,.0f}</title></rect>'
                         f'<text x="{x + bw / 2:.1f}" y="{ht - b - H(v) - 5:.1f}" text-anchor="middle" {_AX}>{0 if not _num(v) else v:,.0f}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{ht - 12}" text-anchor="middle" font-family="system-ui" font-size="12" fill="#F3F0F5">{_e(m["platform"])}</text>')
    return (f'<svg viewBox="0 0 {w} {ht}" class="chart" role="img" aria-label="Mentions on the latest day vs a normal day">{"".join(parts)}</svg>'
            '<p class="note"><span class="key" style="background:#4A4B52"></span>normal day (19-day average) <span class="key"></span>latest day. Mentions counted by Adanos.</p>')


def _move_chart(r, md):
    vals = [("24 hours", r.get("chg_24h")), ("5 days", r.get("chg_5d"))]
    vol = (md or {}).get("vol_daily")
    vals = [v for v in vals if _num(v[1])]
    if not vals:
        return ""
    w, ht, mid = 760, 30 + 34 * (len(vals) + (1 if _num(vol) else 0)), 380
    vmax = max([abs(v) for _, v in vals] + ([vol] if _num(vol) else []) + [0.01]) * 1.15
    X = lambda v: mid + v / vmax * (w / 2 - 70)
    parts = [f'<line x1="{mid}" x2="{mid}" y1="6" y2="{ht - 6}" stroke="#55565C"/>']
    if _num(vol):
        parts.append(f'<rect x="{X(-vol):.1f}" y="6" width="{X(vol) - X(-vol):.1f}" height="{ht - 12}" fill="#96519E" opacity=".10"/>'
                     f'<text x="{X(vol) + 4:.1f}" y="18" {_AX}>±{vol * 100:.1f}% a typical day</text>')
    for i, (lab, v) in enumerate(vals):
        y = 26 + i * 34
        col = "#6FD9A2" if v >= 0 else "#F08A80"
        x0, x1 = sorted((X(0), X(v)))
        parts.append(f'<text x="10" y="{y + 13}" font-family="system-ui" font-size="12" fill="#F3F0F5">{lab}</text>'
                     f'<rect x="{x0:.1f}" y="{y}" width="{max(1.5, x1 - x0):.1f}" height="18" rx="3" fill="{col}"/>'
                     f'<text x="{(x1 + 6) if v >= 0 else (x0 - 6):.1f}" y="{y + 13}" text-anchor="{"start" if v >= 0 else "end"}" font-family="IBM Plex Mono,monospace" font-size="12" fill="{col}">{v * 100:+.1f}%</text>')
    return f'<svg viewBox="0 0 {w} {ht}" class="chart" role="img" aria-label="Price change">{"".join(parts)}</svg>'


def _tone_bar(tone):
    if not tone or not tone["n"]:
        return ""
    seg = "".join(f'<i style="width:{v / tone["n"] * 100:.1f}%;background:{col}" title="{lab}: {v}"></i>' for v, col, lab in
                  ((tone["pos"], "#2FCB80", "positive"), (tone["neu"], "#55565C", "neutral"), (tone["neg"], "#EE7B70", "negative")) if v)
    return (f'<div class="stack">{seg}</div><p class="note"><span class="key" style="background:#2FCB80"></span>{tone["pos"]} positive '
            f'<span class="key" style="background:#55565C"></span>{tone["neu"]} neutral <span class="key" style="background:#EE7B70"></span>{tone["neg"]} negative · {tone["n"]} articles</p>')


def html(c: dict, publish: dict | None = None) -> str:
    r, md = c["row"], c["market"] or {}
    move = ""
    if c["prev_rank"]:
        n = c["prev_rank"] - c["rank"]
        move = f"{'▲' if n > 0 else '▼'} {abs(n)} from #{c['prev_rank']}" if n else f"= unchanged from #{c['prev_rank']}"
    inputs = _hbars([(i["label"], i["pct"], i["what"]) for i in c["inputs"]])
    ev_rows = (c.get("digest") or {}).get("events") or [{"title": e.get("title"), "price": e.get("top_price"), "source": e.get("source"),
                                                          "volume_24h": e.get("volume_24h"), "open_interest": e.get("open_interest")} for e in c["events"][:6]]
    odds = "".join(f'<div class="odds"><div class="odds-t"><b>{_e(e.get("title"))}</b><span class="note">{_e((e.get("source") or "").title())} · volume 24h {_fmt(e.get("volume_24h"), ",.0f")} · open interest {_fmt(e.get("open_interest"), ",.0f")}</span></div>'
                   f'<div class="track big"><i style="width:{(e.get("price") or 0) * 100:.0f}%"></i></div><b class="pct">{_pn(e.get("price"), "%")}</b></div>' for e in ev_rows[:6])
    tone = _news_tone(c)
    heads = ((c.get("digest") or {}).get("news") or {}).get("headlines") or [{"text": n.get("headline"), "sentiment": n.get("sentiment"), "source": n.get("source"), "time_utc": n.get("time")} for n in c["news"]]
    nw = "".join(f'<li><span class="sdot" style="background:{"#2FCB80" if (n.get("sentiment") or 0) > .2 else "#EE7B70" if (n.get("sentiment") or 0) < -.2 else "#55565C"}"></span>'
                 f'{_e(n.get("text"))} <span class="note">· {_e(n.get("source"))}{" · " + _e((n.get("time_utc") or "")[:10]) if n.get("time_utc") else ""}</span></li>' for n in heads[:6])
    peers = "".join(f'<tr{" class=me" if p["topic"] == c["topic"] else ""}><td class="n">#{p["rank"]}</td><td><b>{_e(p["topic"])}</b> <span class="note">{_e(p["name"])}</span></td>'
                    f'<td><div class="track"><i style="width:{(p["score"] or 0) * 100:.0f}%"></i></div></td><td class="n">{_fmt(p["score"], ".2f")}</td><td class="n">{_pc(p["chg_24h"])}</td></tr>' for p in c["peers"])
    smax = max([x.get("buzz") or 0 for x in c["sector_table"]] + [1])
    sectors = _hbars([(x.get("sector"), x.get("buzz"), f"top tickers {x.get('top_tickers')}" if x.get("top_tickers") else "") for x in c["sector_table"]],
                     fmt=lambda v: f"{v:.0f}", vmax=smax)
    pub = ""
    if publish and publish.get("title"):
        pub = (f'<section><h2>MYCAST episode</h2><div class="ep"><b>{_e(publish["title"])}</b><br>{_e(publish.get("description"))}'
               + (f'<p>{_e(publish.get("summary"))}</p>' if publish.get("summary") else "") + '</div></section>')
    cat_line = _e(r.get("catalyst")) + (f' · in {r["catalyst_in_trading_days"]} trading days' if _num(r.get("catalyst_in_trading_days")) else "")
    gl = (c.get("glossary") or {})
    rank_chart = _rank_chart(c["history"])
    paras = "".join(f"<p>{_e(x)}</p>" for x in intro(c))
    sec = lambda title, sub, body: f'<section><h2>{title}</h2>{f"<p class=sub>{sub}</p>" if sub else ""}{body}</section>' if body else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(c['topic'])} · Topic card · {_e(c['run_et'][:10])}</title>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:dark;--cover:#1D1E20;--paper:#18191B;--panel:#222326;--ink:#F3F0F5;--muted:#A9A7B0;--rule:#36373C;--desk:#2C2D31;
--plum:#96519E;--plumink:#CE98D5;--plumsoft:#3A2A3D;--neg:#F08A80;--pos:#6FD9A2;--green:#0BC26C}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--paper);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}}
.band{{padding:clamp(22px,4vw,44px) max(5vw,16px)}}.wrap{{max-width:900px;margin:0 auto}}
header{{background:var(--cover);border-bottom:1px solid var(--rule)}}
.brand{{display:flex;align-items:center;gap:10px;font:12px "IBM Plex Mono",monospace;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}}
.brand b{{color:var(--plumink);font:600 19px Newsreader,serif;letter-spacing:0;text-transform:none}}.dot{{width:8px;height:8px;border-radius:50%;background:var(--green)}}
h1{{font:500 clamp(30px,4.5vw,46px)/1.05 Newsreader,Georgia,serif;margin:14px 0 8px;letter-spacing:-.01em}}
.lede{{color:var(--muted);margin:0;font-size:14px}}.lede .mv{{color:var(--plumink);font-family:"IBM Plex Mono",monospace}}
.tiles{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:22px}}
.tile{{background:var(--panel);border:1px solid var(--rule);border-radius:14px;padding:13px 15px}}
.tile h3{{margin:0;font:500 11px "IBM Plex Mono",monospace;color:var(--muted);text-transform:uppercase;letter-spacing:.08em}}
.tile .v{{font:500 24px "IBM Plex Mono",monospace;margin:6px 0 2px}}.tile .s{{font-size:12.5px;color:var(--muted)}}
.intro{{background:var(--panel);border:1px solid var(--rule);border-left:3px solid var(--plum);border-radius:14px;padding:16px 20px;margin-top:4px}}
.intro p{{margin:6px 0;font:17px/1.55 Newsreader,Georgia,serif}}
h2{{font:500 25px Newsreader,Georgia,serif;margin:34px 0 4px}}.sub{{margin:0 0 12px;color:var(--muted);font-size:13.5px}}
.bar{{display:grid;grid-template-columns:minmax(0,14em) minmax(0,1fr) 3.4em;gap:12px;align-items:center;padding:6px 0 0}}
.bar span{{font-size:14px}}.bar b{{font:500 13px "IBM Plex Mono",monospace;text-align:right}}
.bar-note{{font-size:12px;color:var(--muted);padding:0 0 6px;border-bottom:1px solid var(--desk)}}
.track{{height:10px;background:var(--desk);border-radius:5px;overflow:hidden}}.track i{{display:block;height:100%;background:linear-gradient(90deg,#6E3A75,var(--plum))}}
.track.big{{height:14px;border-radius:7px}}
.chart{{width:100%;height:auto;background:var(--panel);border:1px solid var(--rule);border-radius:14px;padding:6px}}
.grid2{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}}
.odds{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,12em) 3.5em;gap:12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--desk)}}
.odds-t b{{display:block;font-weight:500;font-size:14px}}.odds .pct{{font:500 15px "IBM Plex Mono",monospace;text-align:right;color:var(--plumink)}}
table{{width:100%;border-collapse:collapse;font-size:14px;background:var(--panel);border:1px solid var(--rule);border-radius:14px;overflow:hidden}}
th{{text-align:left;padding:9px 12px;font:500 11px "IBM Plex Mono",monospace;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);background:var(--cover)}}
td{{padding:8px 12px;border-top:1px solid var(--desk);vertical-align:middle}}td.n{{text-align:right;font-family:"IBM Plex Mono",monospace;white-space:nowrap}}
tr.me td{{background:var(--plumsoft)}}
.neg{{color:var(--neg)}}.pos{{color:var(--pos)}}
ul.news{{list-style:none;margin:0;padding:0}}ul.news li{{padding:8px 0;border-bottom:1px solid var(--desk)}}
.sdot{{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:8px}}
.stack{{display:flex;height:14px;border-radius:7px;overflow:hidden;background:var(--desk);margin:4px 0 6px}}.stack i{{display:block;height:100%}}
.key{{display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--plum);margin:0 5px 0 10px;vertical-align:-1px}}.key:first-child{{margin-left:0}}
.note{{font-size:12.5px;color:var(--muted)}}
.ep{{background:var(--plumsoft);border-radius:14px;padding:14px 18px}}
dl{{display:grid;grid-template-columns:minmax(0,13em) minmax(0,1fr);gap:6px 16px;font-size:13.5px;margin:0}}dt{{color:var(--plumink)}}dd{{margin:0;color:var(--muted)}}
footer{{background:var(--cover);color:var(--muted);font-size:12.5px;border-top:1px solid var(--rule)}}footer b{{color:var(--ink)}}
@media(max-width:720px){{.tiles{{grid-template-columns:repeat(2,minmax(0,1fr))}}.grid2{{grid-template-columns:1fr}}.bar{{grid-template-columns:minmax(0,9em) minmax(0,1fr) 3em}}.odds{{grid-template-columns:minmax(0,1fr) 3.5em}}.odds .track{{display:none}}dl{{grid-template-columns:1fr}}}}
@media print{{body{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}section{{break-inside:avoid}}}}
</style></head><body>
<header class="band"><div class="wrap">
  <div class="brand"><span class="dot"></span><b>metrixx</b> Topic Log · Topic card</div>
  <h1>{_e(c['topic'])} · {_e(c['name'])}</h1>
  <p class="lede">{_e(c['category'])} · pull {_e(c['run_et'])} ET · rank #{c['rank']} of {c['of']}{f' · <span class=mv>{_e(move)}</span>' if move else ''}</p>
  <div class="tiles">
    <div class="tile"><h3>Rank</h3><div class="v">#{c['rank']}</div><div class="s">of {c['of']} · tier {_e(r.get('pick_tier') or '–')}</div></div>
    <div class="tile"><h3>Score</h3><div class="v">{_fmt(r.get('pick_score'), '.2f')}</div><div class="s">0 to 1, higher = stronger</div></div>
    <div class="tile"><h3>Price</h3><div class="v">{_fmt(r.get('price'), ',.2f')}</div><div class="s">24h {_pc(r.get('chg_24h'))} · 5d {_pc(r.get('chg_5d'))}</div></div>
    <div class="tile"><h3>Next catalyst</h3><div class="s" style="margin-top:8px;color:var(--ink)">{cat_line or '–'}</div></div>
  </div>
</div></header>
<main class="band"><div class="wrap">
<section><h2>The story in brief</h2><div class="intro">{paras}</div></section>
{sec('Rank over time', 'Where the topic stood at each pull. Hover a point for the time and score.', rank_chart)}
{sec('Why it ranks here', 'Each input as a percentile among all scored topics this pull (100% = the highest of any topic). The score is a weighted mix of these.', inputs)}
{sec('Who is talking', 'Mentions on the latest day against a normal day.', _mentions_chart(c['mentions']))}
{sec('How the price moved', 'Shaded band = a typical day’s move for this asset.', _move_chart(r, md))}
{sec('Prediction markets', 'Leading price = the market’s implied chance of the leading outcome.', odds)}
{sec('In the news', 'Tone of recent articles, then the latest headlines.', (_tone_bar(tone) + (f'<ul class="news">{nw}</ul>' if nw else '')) if (tone or nw) else '')}
{sec('Same category', f'How other {_e(c["category"] or "topics")} rank at this pull.', f'<table><thead><tr><th style="text-align:right">Rank</th><th>Topic</th><th>Score</th><th></th><th style="text-align:right">24h</th></tr></thead><tbody>{peers}</tbody></table>' if len(c['peers']) > 1 else '')}
{sec('Market backdrop', 'News buzz by sector across the market (0–100). Top of the ranking: ' + ' · '.join(f'#{t["rank"]} {_e(t["topic"])}' for t in c['top5']) + '.', sectors)}
{pub}
<section><h2>How to read this card</h2><dl>
<dt>Rank and score</dt><dd>{_e(gl.get('score') or 'A weighted mean of the topic’s percentiles this pull; rank 1 is the strongest candidate for the day’s episode.')}</dd>
<dt>Attention vs normal</dt><dd>{_e(gl.get('attention_vs_normal') or INPUTS[0][2])}</dd>
<dt>Move in typical days</dt><dd>{_e(gl.get('move_in_sigmas') or INPUTS[3][2])}</dd>
<dt>Pick of record</dt><dd>The afternoon pull (16:15 ET) is the pick of record; earlier pulls are previews.</dd>
</dl></section>
</div></main>
<footer class="band"><div class="wrap"><b>Topic card · {_e(c['topic'])} · {_e(c['run_et'])} ET</b><br>{_e(DISCLAIMER)} Not a registered investment adviser or broker-dealer.<br>
Make your own play · metrixx.com</div></footer>
</body></html>"""


# ------------------------------------------------------------------ Excel (Metrixx black / plum, with native charts)
def xlsx(c: dict, data_dir: pathlib.Path, path: pathlib.Path, publish: dict | None = None):
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    # the dark Metrixx look of the card: near-black paper, plum headers, light ink
    COVER, PAPER, PANEL, PLUM, PLUMINK, PLUMSOFT, STRIPE, RULE, INK, MUTED = (
        "1D1E20", "18191B", "222326", "96519E", "CE98D5", "3A2A3D", "26272B", "36373C", "F3F0F5", "A9A7B0")
    F = lambda **k: Font(name="Arial", **({"color": INK} | k))
    fill = lambda col: PatternFill("solid", fgColor=col)
    thin = Border(bottom=Side(style="thin", color=RULE))
    r = c["row"]
    wb = Workbook()

    def band(ws, title, sub, ncols):
        for row in (1, 2, 3):
            for j in range(1, max(ncols, 8) + 1):
                ws.cell(row=row, column=j).fill = fill(COVER)
        ws.cell(row=1, column=1, value="metrixx · Topic Log").font = F(bold=True, size=10, color=PLUMINK)
        ws.cell(row=2, column=1, value=title).font = F(bold=True, size=16, color="FFFFFF")
        ws.cell(row=3, column=1, value=sub).font = F(size=10, color="B9B7BF")
        ws.row_dimensions[2].height = 26
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.tabColor = PLUM

    def table(ws, top, header, rows, widths=None, pct_cols=(), num_fmt=None):
        for j, h in enumerate(header, 1):
            cell = ws.cell(row=top, column=j, value=h)
            cell.font, cell.fill, cell.alignment = F(bold=True, color="FFFFFF", size=10), fill(PLUM), Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[top].height = 22
        for i, row in enumerate(rows, top + 1):
            for j, v in enumerate(row, 1):
                cell = ws.cell(row=i, column=j, value=v if not isinstance(v, (list, dict)) else json.dumps(v, ensure_ascii=False))
                cell.font, cell.border = F(size=10), thin
                cell.alignment = Alignment(wrap_text=isinstance(v, str) and len(v) > 40, vertical="top")
                cell.fill = fill(STRIPE if (i - top) % 2 == 0 else PANEL)
                if j in pct_cols and _num(v):
                    cell.number_format = "0.0%"
                elif (num_fmt or {}).get(j) and _num(v):
                    cell.number_format = num_fmt[j]
        for j in range(1, len(header) + 1):
            ws.column_dimensions[get_column_letter(j)].width = (widths or {}).get(j, 16)
        ws.freeze_panes = ws.cell(row=top + 1, column=1)
        return top + len(rows)

    def sheet(name, title, sub, header, rows, widths=None, **kw):
        ws = wb.create_sheet(name[:31])
        band(ws, title, sub, len(header))
        last = table(ws, 5, header, rows, widths, **kw)
        return ws, last

    from openpyxl.chart.text import RichText
    from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties, RichTextProperties, Font as DFont
    from openpyxl.drawing.line import LineProperties
    from openpyxl.chart.axis import ChartLines

    def _txt(color, size=900, bold=False):
        cp = CharacterProperties(sz=size, b=bold, solidFill=color, latin=DFont(typeface="Arial"))
        return RichText(bodyPr=RichTextProperties(), p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])

    def style_chart(ch, title, ytitle=None):
        from openpyxl.chart.title import Title
        from openpyxl.chart.text import Text
        ch.style, ch.height, ch.width = 10, 7.5, 16
        cp = CharacterProperties(sz=1200, b=True, solidFill=INK, latin=DFont(typeface="Arial"))
        from openpyxl.drawing.text import RegularTextRun
        ch.title = Title(tx=Text(rich=RichText(bodyPr=RichTextProperties(), p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), r=[RegularTextRun(rPr=cp, t=title)])])), overlay=False)
        ch.graphical_properties = GraphicalProperties(solidFill=PANEL, ln=LineProperties(solidFill=RULE))
        ch.plot_area.graphicalProperties = GraphicalProperties(solidFill=PANEL, ln=LineProperties(noFill=True))
        for ax in (ch.x_axis, ch.y_axis):
            ax.txPr = _txt(MUTED)
            ax.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill=RULE))
        ch.y_axis.majorGridlines = ChartLines(spPr=GraphicalProperties(ln=LineProperties(solidFill="2C2D31")))
        if ytitle:
            ch.y_axis.title = ytitle
            ch.y_axis.title.tx.rich.p[0].pPr = ParagraphProperties(defRPr=CharacterProperties(sz=900, solidFill=MUTED))
        ch.legend = None
        ch.x_axis.delete = ch.y_axis.delete = False  # newer openpyxl hides axes unless told
        return ch

    # ---- 1 · Overview: KPIs, the story, and four charts
    ws = wb.active
    ws.title = "Overview"
    band(ws, f"{c['topic']} · {c['name']}", f"Topic card · pull {c['run_et']} ET ({c['run_ct']} CT) · {c['category'] or ''}", 12)
    kpis = [("Rank", f"#{c['rank']} of {c['of']}"), ("Score (0–1)", r.get("pick_score")), ("Tier", r.get("pick_tier") or "–"),
            ("Previous rank", f"#{c['prev_rank']}" if c["prev_rank"] else "–"), ("Price", r.get("price")), ("Change 24h", r.get("chg_24h")),
            ("Change 5 days", r.get("chg_5d")), ("Next catalyst", r.get("catalyst") or "–")]
    for i, (k, v) in enumerate(kpis):
        col = 1 + (i % 4) * 3
        row = 5 + (i // 4) * 3
        ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col + 1)
        ws.merge_cells(start_row=row + 1, start_column=col, end_row=row + 1, end_column=col + 1)
        a, b = ws.cell(row=row, column=col, value=k.upper()), ws.cell(row=row + 1, column=col, value=v)
        a.font, b.font = F(size=8, bold=True, color=PLUMINK), F(size=15, bold=True, color="FFFFFF")
        for rr in (row, row + 1):
            for cc in (col, col + 1):
                ws.cell(row=rr, column=cc).fill = fill(PLUMSOFT)
        if k.startswith("Change") and _num(v):
            b.number_format = "+0.0%;-0.0%"
            b.font = F(size=15, bold=True, color="6FD9A2" if v >= 0 else "F08A80")
        elif k == "Price" and _num(v):
            b.number_format = "#,##0.00"
        elif k.startswith("Score") and _num(v):
            b.number_format = "0.00"
        b.alignment = Alignment(horizontal="left", shrink_to_fit=True)
    ws.cell(row=11, column=1, value="THE STORY IN BRIEF").font = F(bold=True, size=9, color=PLUMINK)
    row = 12
    for p in intro(c):
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=11)
        cell = ws.cell(row=row, column=1, value=p)
        cell.font, cell.alignment = F(size=10.5), Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = 15 * max(1, math.ceil(len(p) / 120))
        row += 1
    ws.cell(row=row + 1, column=1, value=DISCLAIMER).font = F(size=8, italic=True, color=MUTED)
    for j in range(1, 13):
        ws.column_dimensions[get_column_letter(j)].width = 11.5
    chart_top = row + 3

    # data sheets (charts point at them)
    hist = [h for h in c["history"] if h.get("pick_rank")]
    wsH, lastH = sheet("Rank history", "Rank history", "Rank of record and score at every pull of this topic",
                       ["Pull (ET)", "Rank (of record)", "Score", "Rank by demand", "Demand score", "Tier", "Gate"],
                       [[rankhist.to_et(h["run_ts"])[5:].replace("-", "/"), h.get("pick_rank"), h.get("pick_score"), h.get("rank"), h.get("demand_score"), h.get("tier"), h.get("gate")] for h in c["history"]],
                       {1: 20}, num_fmt={3: "0.00", 5: "0.00"})
    wsI, lastI = sheet("Score inputs", "Why it ranks here", "Each input as a percentile among all scored topics this pull",
                       ["Input", "What it measures", "Value", "Percentile"], [[i["label"], i["what"], i["value"], i["pct"]] for i in c["inputs"]],
                       {1: 28, 2: 62, 3: 12, 4: 12}, pct_cols=(4,), num_fmt={3: "0.00"})
    wsM, lastM = sheet("Mentions", "Who is talking", "Mentions on the latest day vs the 19-day normal (Adanos)",
                       ["Platform", "Latest day", "Normal day", "× normal", "Buzz (0–100)", "Change vs 3 days (%)", "Sentiment change"],
                       [[m["platform"], m["today"], m["normal"], (m["today"] / m["normal"]) if _num(m["today"]) and _num(m["normal"]) and m["normal"] else None,
                         m["buzz"], m["chg_3d"], m["sent_chg"]] for m in c["mentions"]], {1: 14}, num_fmt={2: "#,##0", 3: "#,##0.0", 4: "0.0\"×\"", 6: "0.0", 7: "0.00"})
    evs = c["events"]
    ek = ["source", "title", "top_price", "volume_24h", "open_interest", "n_markets", "move_1d", "end_date", "event_id", "series"]
    wsE, lastE = sheet("Prediction markets", "Prediction markets", "Kalshi and Polymarket events matched to this topic, by 24h volume",
                       ["Venue", "Market", "Leading price", "Volume 24h", "Open interest", "Markets", "Move 1d", "Ends", "Event id", "Series"],
                       [[e.get(k) for k in ek] for e in evs], {2: 56, 9: 24}, pct_cols=(3,), num_fmt={4: "#,##0", 5: "#,##0"})
    nk = ["time", "headline", "source", "label", "sentiment", "topic_sentiment"]
    sheet("News", "In the news", "Articles matched to this topic", ["Time", "Headline", "Source", "Tone", "Sentiment", "Topic sentiment"],
          [[n.get(k) for k in nk] for n in c["news"]], {1: 20, 2: 80, 3: 24}, num_fmt={5: "0.00", 6: "0.00"})
    sheet("Same category", "Same category", f"Other {c['category'] or 'topics'} at this pull", ["Rank", "Topic", "Name", "Score", "Change 24h"],
          [[p["rank"], p["topic"], p["name"], p["score"], p["chg_24h"]] for p in c["peers"]], {3: 30}, pct_cols=(5,), num_fmt={4: "0.00"})

    # charts on the overview
    if len(hist) > 1:
        ch = style_chart(LineChart(), "Rank at each pull (1 = best)", "Rank")
        ch.add_data(Reference(wsH, min_col=2, min_row=5, max_row=lastH), titles_from_data=True)
        ch.set_categories(Reference(wsH, min_col=1, min_row=6, max_row=lastH))
        ch.y_axis.scaling.orientation = "maxMin"
        ch.x_axis.tickLblPos = "low"
        s = ch.series[0]
        s.graphicalProperties.line.solidFill, s.graphicalProperties.line.width, s.smooth = PLUM, 28000, False
        ch.x_axis.tickLblSkip = max(1, len(hist) // 6)
        ws.add_chart(ch, f"A{chart_top}")
    ch = style_chart(BarChart(), "Score inputs · percentile this pull")
    ch.type = "bar"
    ch.add_data(Reference(wsI, min_col=4, min_row=5, max_row=lastI), titles_from_data=True)
    ch.set_categories(Reference(wsI, min_col=1, min_row=6, max_row=lastI))
    ch.series[0].graphicalProperties = GraphicalProperties(solidFill=PLUM, ln=LineProperties(noFill=True))
    ch.y_axis.scaling.min, ch.y_axis.scaling.max, ch.y_axis.numFmt = 0, 1, "0%"
    ch.x_axis.scaling.orientation = "maxMin"
    ws.add_chart(ch, f"G{chart_top}")
    if c["mentions"]:
        ch = style_chart(BarChart(), "Mentions · latest day vs normal")
        ch.add_data(Reference(wsM, min_col=2, max_col=3, min_row=5, max_row=lastM), titles_from_data=True)
        ch.set_categories(Reference(wsM, min_col=1, min_row=6, max_row=lastM))
        ch.series[0].graphicalProperties = GraphicalProperties(solidFill=PLUM, ln=LineProperties(noFill=True))
        ch.series[1].graphicalProperties = GraphicalProperties(solidFill="6B6C73", ln=LineProperties(noFill=True))
        from openpyxl.chart.legend import Legend
        ch.legend = Legend()
        ch.legend.position = "b"
        ch.legend.txPr = _txt(INK)
        ws.add_chart(ch, f"A{chart_top + 16}")
    if evs:
        n = min(6, len(evs))
        ch = style_chart(BarChart(), "Prediction markets · leading price")
        ch.type = "bar"
        ch.add_data(Reference(wsE, min_col=3, min_row=5, max_row=5 + n), titles_from_data=True)
        ch.set_categories(Reference(wsE, min_col=2, min_row=6, max_row=5 + n))
        ch.series[0].graphicalProperties = GraphicalProperties(solidFill=PLUMINK, ln=LineProperties(noFill=True))
        ch.y_axis.scaling.min, ch.y_axis.scaling.max, ch.y_axis.numFmt = 0, 1, "0%"
        ch.x_axis.scaling.orientation = "maxMin"
        ws.add_chart(ch, f"G{chart_top + 16}")

    # the rest of this topic
    summ = [[LABELS.get(k, k), r.get(k)] for k in ("pick_rank", "pick_score", "pick_tier", "price", "chg_24h", "chg_5d", "catalyst",
                                                   "catalyst_in_trading_days", "asset_class", "origin", "n_events", "abnormal_move")]
    summ.insert(1, ["Previous rank", c["prev_rank"]])
    if publish and publish.get("title"):
        summ += [["Episode title", publish.get("title")], ["Episode description", publish.get("description")], ["Episode summary", publish.get("summary")]]
    sheet("Topic summary", "Topic summary", "The headline fields", ["Field", "Value"], summ, {1: 34, 2: 70})
    sheet("Topic prices", "Prices", "Market data at this pull", ["Field", "Value"], [[k, v] for k, v in (c["market"] or {}).items()], {1: 26, 2: 30})
    sheet("Topic all fields", "Every field", "Everything Topic Log holds on this topic at this pull", ["Field", "Value"], [[k, v] for k, v in r.items()], {1: 30, 2: 44})

    # the whole market
    def market(name, hdr, rows, widths=None):
        ws2, _ = sheet("Market " + name, "Market · " + name, f"The whole market at the {c['run_et']} ET pull", hdr, rows, widths)
        ws2.sheet_properties.tabColor = "55565C"
        return ws2
    market("briefing", ["Section", "Text"], [[k, v] for k, v in c["briefing"].items()], {1: 16, 2: 140})
    t = report.tables(data_dir)
    for name, hdr, rows, *rest in t["sheets"]:
        if hdr is None:  # rank diffs: three blocks in one sheet
            d = rest[0] or {}
            s = wb.create_sheet(("Market " + name)[:31])
            band(s, "Market · " + name, f"{d.get('from_et', '–')} ET → {d.get('to_et', '–')} ET", 6)
            s.sheet_properties.tabColor = "55565C"
            row = 5
            for title, h, rr in zip(report.DIFF_TITLE, report.DIFF_HEAD, rows or ([], [], [])):
                s.cell(row=row, column=1, value=title).font = F(bold=True, size=11, color=PLUMINK)
                row = table(s, row + 1, h, rr or [["none"]], {2: 16, 3: 28}) + 2
            s.freeze_panes = None
            from openpyxl.worksheet.views import Selection
            s.sheet_view.selection = [Selection(activeCell="A1", sqref="A1")]  # a frozen-pane selection without a pane makes Excel "repair" the file
        else:
            market(name, hdr, rows, {2: 14, 3: 26})
    mk = ["topic", "name", "asset_class", "symbol", "price", "chg_24h", "chg_5d", "vol_daily", "abnormal_move", "kalshi_volume_24h", "polymarket_volume_24h", "price_ts"]
    market("prices (all)", mk, [[m.get(k) for k in mk] for m in _load(data_dir / "market_data.json", [])], {2: 28})
    sk = ["date", "platform", "sector", "rank", "rank_prev", "buzz", "buzz_chg", "mentions", "mentions_chg_pct", "sentiment", "bullish_pct", "bearish_pct", "top_tickers", "trend"]
    market("sectors", sk, [[x.get(k) for k in sk] for x in _load(data_dir / "sectors.json", [])], {3: 26, 13: 34})
    runs = _load(data_dir / "runs.json", [])
    market("pull info", ["Field", "Value"], [[k, v] for k, v in (runs[-1] if runs else {}).items()], {1: 28, 2: 40})
    for w in wb.worksheets:  # dark paper everywhere the eye goes, including empty cells around the tables
        for row in w.iter_rows(min_row=1, max_row=max(w.max_row + 40, 80), max_col=max(w.max_column + 6, 16)):
            for cell in row:
                if cell.fill.fgColor.rgb in ("00000000", None) or cell.fill.fill_type is None:
                    cell.fill = fill(PAPER)
                    if cell.font.color is None:
                        cell.font = F(size=cell.font.sz or 10)
    wb.save(path)



def filename(c: dict, ext: str) -> str:
    stamp = c["run_ct"].replace(" ", "_").replace(":", "") + "CT"
    safe = "".join(ch for ch in c["topic"] if ch.isalnum() or ch in "-_")[:20]
    return f"topic_card_{safe}_{stamp}.{ext}"
