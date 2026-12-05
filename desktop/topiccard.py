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
            "sectors": dig.get("sectors") or {}, "digest_run": dig.get("run") or {}}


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


def _spark(hist, run_ts):
    pts = [(h["run_ts"], h["pick_rank"]) for h in hist if h.get("pick_rank")][-24:]
    if len(pts) < 2:
        return ""
    w, ht, pad = 300, 64, 6
    worst = max(p[1] for p in pts)
    xs = [pad + i * (w - 2 * pad) / (len(pts) - 1) for i in range(len(pts))]
    ys = [pad + (p[1] - 1) / max(1, worst - 1) * (ht - 2 * pad) for p in pts]
    d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(zip(xs, ys)))
    first, last = pts[0], pts[-1]
    return (f'<svg viewBox="0 0 {w} {ht}" class="spark" role="img" aria-label="Rank over the last {len(pts)} pulls, from #{first[1]} to #{last[1]}">'
            f'<path d="{d}" fill="none" stroke="var(--plum)" stroke-width="2"/>'
            f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="3.5" fill="var(--plum)"/></svg>'
            f'<p class="note">Rank over the last {len(pts)} pulls (top of the box = #1): #{first[1]} on {rankhist.to_et(first[0])[:10]} → #{last[1]} now. '
            f'Best #{min(p[1] for p in pts)}.</p>')


def html(c: dict, publish: dict | None = None) -> str:
    r = c["row"]
    move = ""
    if c["prev_rank"]:
        n = c["prev_rank"] - c["rank"]
        move = f"{'up' if n > 0 else 'down'} {abs(n)} from #{c['prev_rank']}" if n else f"unchanged from #{c['prev_rank']}"
    bars = "".join(
        f'<div class="bar"><span>{_e(i["label"])}</span><div class="track" title="{_e(i["what"])}"><i style="width:{(i["pct"] or 0) * 100:.0f}%"></i></div>'
        f'<b>{_pn(i["pct"])}</b></div>' for i in c["inputs"])
    ev = "".join(f'<tr><td>{_e(e.get("title"))}</td><td>{_e((e.get("source") or "").title())}</td>'
                 f'<td class="n">{_pn(e.get("top_price"), "%")}</td>'
                 f'<td class="n">{_fmt(e.get("volume_24h"), ",.0f")}</td></tr>' for e in c["events"][:3])
    nw = "".join(f'<li>{_e(n.get("headline"))} <span class="note">· {_e(n.get("source"))}</span></li>' for n in c["news"][:3])
    pub = ""
    if publish and publish.get("title"):
        pub = (f'<section><h2>MYCAST episode</h2><p class="ep"><b>{_e(publish["title"])}</b><br>{_e(publish.get("description"))}</p>'
               + (f'<p>{_e(publish.get("summary"))}</p>' if publish.get("summary") else "") + '</section>')
    sec = (c["sectors"].get("news") or {}).get("top") or {}
    backdrop = " · ".join(f'#{t["rank"]} {_e(t["topic"])}' for t in c["top5"])
    cat_line = f'{_e(r.get("catalyst"))}' + (f' · in {r["catalyst_in_trading_days"]} trading days' if _num(r.get("catalyst_in_trading_days")) else "")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(c['topic'])} · Topic card · {_e(c['run_et'][:10])}</title>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,600&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light dark;--cover:#292A2C;--deep:#1D1E20;--ctext:#F3F0F5;--cmuted:#B9B7BF;
--bg:light-dark(#FBFAF8,#18191B);--card:light-dark(#FFFFFF,#222326);--ink:light-dark(#292A2C,#ECEAF0);--muted:light-dark(#5E5E63,#A9A7B0);
--rule:light-dark(#D9D6DE,#3A3A40);--desk:light-dark(#E7E5EB,#2A2B2F);--plum:#96519E;--plumink:light-dark(#7A3F82,#D7A6DD);--plumsoft:light-dark(#F0E6F2,#3A2A3D);
--neg:light-dark(#A2332B,#F08A80);--pos:light-dark(#077A45,#6FD9A2);--green:#22FF8C}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Newsreader,Georgia,serif}}
.band{{padding:clamp(22px,4vw,40px) max(5vw,16px)}}.wrap{{max-width:860px;margin:0 auto}}
header{{background:var(--cover);color:var(--ctext)}}
.brand{{display:flex;align-items:center;gap:10px;font:14px system-ui,sans-serif;color:var(--cmuted)}}.brand b{{color:#CE98D5;font-size:18px}}
.dot{{width:8px;height:8px;border-radius:50%;background:var(--green)}}
h1{{font-weight:600;font-size:clamp(28px,4vw,42px);line-height:1.05;margin:12px 0 6px}}
.lede{{color:var(--cmuted);margin:0}}
.tiles{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:20px}}
.tile{{background:var(--deep);border-radius:12px;padding:12px 14px}}
.tile h3{{margin:0;font:600 12px system-ui,sans-serif;color:var(--cmuted);text-transform:uppercase;letter-spacing:.06em}}
.tile .v{{font:500 22px "IBM Plex Mono",monospace;margin:4px 0 0}}.tile .s{{font:13px system-ui,sans-serif;color:var(--cmuted)}}
.tile .neg{{color:#F08A80}}.tile .pos{{color:#6FD9A2}}
h2{{font-size:24px;margin:26px 0 8px;font-weight:600}}
.bar{{display:grid;grid-template-columns:minmax(0,13em) minmax(0,1fr) 3em;gap:10px;align-items:center;font:14px system-ui,sans-serif;padding:3px 0}}
.bar b{{font:500 14px "IBM Plex Mono",monospace;text-align:right}}
.track{{height:12px;background:var(--desk);border-radius:3px;overflow:hidden}}.track i{{display:block;height:100%;background:var(--plum)}}
table{{width:100%;border-collapse:collapse;font:14px system-ui,sans-serif;background:var(--card);border:1px solid var(--rule);border-radius:10px}}
th{{text-align:left;background:var(--desk);padding:8px 10px;font-weight:600}}td{{padding:8px 10px;border-top:1px solid var(--rule);vertical-align:top}}
td.n{{text-align:right;font-family:"IBM Plex Mono",monospace;white-space:nowrap}}
.neg{{color:var(--neg)}}.pos{{color:var(--pos)}}
ul{{margin:0;padding-left:1.2em;font:15px system-ui,sans-serif}}li{{margin:4px 0}}
.note{{font:13px system-ui,sans-serif;color:var(--muted)}}
.spark{{width:100%;max-width:420px;height:auto;background:var(--card);border:1px solid var(--rule);border-radius:10px}}
.ep{{background:var(--plumsoft);border-radius:10px;padding:12px 16px;font:15px system-ui,sans-serif}}
footer{{background:var(--cover);color:var(--cmuted);font:13px system-ui,sans-serif}}footer b{{color:var(--ctext)}}
@media(max-width:700px){{.tiles{{grid-template-columns:repeat(2,minmax(0,1fr))}}.bar{{grid-template-columns:minmax(0,9em) minmax(0,1fr) 2.6em}}}}
</style></head><body>
<header class="band"><div class="wrap">
  <div class="brand"><span class="dot"></span><b>metrixx</b> · Claude Inside · Topic Log</div>
  <h1>{_e(c['topic'])} · {_e(c['name'])}</h1>
  <p class="lede">{_e(c['category'])} · Topic Log pull {_e(c['run_et'])} ET · rank #{c['rank']} of {c['of']} scored topics{f' · {move}' if move else ''}</p>
  <div class="tiles">
    <div class="tile"><h3>Rank</h3><div class="v">#{c['rank']}</div><div class="s">tier {_e(r.get('pick_tier') or '–')}</div></div>
    <div class="tile"><h3>Score</h3><div class="v">{'–' if not _num(r.get('pick_score')) else f"{r['pick_score']:.2f}"}</div><div class="s">0 to 1</div></div>
    <div class="tile"><h3>Price</h3><div class="v">{'–' if not _num(r.get('price')) else f"{r['price']:,.2f}"}</div><div class="s">24h {_pc(r.get('chg_24h'))} · 5d {_pc(r.get('chg_5d'))}</div></div>
    <div class="tile"><h3>Catalyst</h3><div class="s" style="margin-top:6px">{cat_line or '–'}</div></div>
  </div>
</div></header>
<main class="band"><div class="wrap">
<section><h2>Why it is on the list</h2>
<p class="note">Percentile among all scored topics this pull (100 = highest).</p>{bars}</section>
{f'<section><h2>Rank over time</h2>{_spark(c["history"], c["run_ts"])}</section>' if len([h for h in c["history"] if h.get("pick_rank")]) > 1 else ''}
{f'<section><h2>Prediction markets</h2><table><thead><tr><th>Market</th><th>Venue</th><th style="text-align:right">Leading price</th><th style="text-align:right">Volume 24h</th></tr></thead><tbody>{ev}</tbody></table></section>' if ev else ''}
{f'<section><h2>In the news</h2><ul>{nw}</ul></section>' if nw else ''}
{pub}
<section><h2>Market backdrop</h2>
<p style="font:15px system-ui,sans-serif">Top of the ranking: {backdrop}.{f" Sector with the most news buzz: {_e(sec.get('sector'))} ({_e(sec.get('top_tickers'))})." if sec else ''}</p></section>
</div></main>
<footer class="band"><div class="wrap"><b>Topic card · {_e(c['topic'])} · {_e(c['run_et'])} ET</b><br>{_e(DISCLAIMER)} Not a registered investment adviser or broker-dealer.<br>
Make your own play · metrixx.com</div></footer>
</body></html>"""


# ------------------------------------------------------------------ Excel
def xlsx(c: dict, data_dir: pathlib.Path, path: pathlib.Path, publish: dict | None = None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="292A2C")
    wb = Workbook()
    ws = wb.active
    ws.title = "Read me"
    r = c["row"]
    lines = [[f"Topic card · {c['topic']} ({c['name']})"], [f"Topic Log pull {c['run_et']} ET ({c['run_ct']} CT)"],
             [f"Rank #{c['rank']} of {c['of']} scored topics · tier {r.get('pick_tier') or '–'} · score {r.get('pick_score')}"], [],
             ["Sheets starting with 'Topic' are about this topic; the rest are the whole market at this pull."], [], [DISCLAIMER]]
    for x in lines:
        ws.append(x)
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 110

    def sheet(name, header, rows, widths=None):
        s = wb.create_sheet(name[:31])
        for j, h in enumerate(header, 1):
            cell = s.cell(row=1, column=j, value=h)
            cell.font, cell.fill, cell.alignment = head, fill, Alignment(wrap_text=True)
        for i, row in enumerate(rows, 2):
            for j, v in enumerate(row, 1):
                s.cell(row=i, column=j, value=v if not isinstance(v, (list, dict)) else json.dumps(v, ensure_ascii=False))
        s.freeze_panes = "A2"
        for j in range(1, len(header) + 1):
            s.column_dimensions[get_column_letter(j)].width = (widths or {}).get(j, 18)
        return s

    summ = [[LABELS.get(k, k), r.get(k)] for k in ("pick_rank", "pick_score", "pick_tier", "price", "chg_24h", "chg_5d", "catalyst",
                                                   "catalyst_in_trading_days", "asset_class", "origin", "n_events", "abnormal_move")]
    summ.insert(1, ["Previous rank", c["prev_rank"]])
    summ += [[f"{i['label']} (percentile)", None if i["pct"] is None else round(i["pct"], 3)] for i in c["inputs"]]
    if publish and publish.get("title"):
        summ += [[], ["Episode title", publish.get("title")], ["Episode description", publish.get("description")], ["Episode summary", publish.get("summary")]]
    sheet("Topic summary", ["Field", "Value"], summ, {1: 34, 2: 60})
    sheet("Topic score inputs", ["Input", "What it measures", "Value", "Percentile"],
          [[i["label"], i["what"], i["value"], i["pct"]] for i in c["inputs"]], {1: 28, 2: 60})
    sheet("Topic all fields", ["Field", "Value"], [[k, v] for k, v in r.items()], {1: 30, 2: 40})
    sheet("Topic rank history", ["Pull (ET)", "Rank (of record)", "Score", "Rank by demand", "Demand score", "Tier", "Gate"],
          [[rankhist.to_et(h["run_ts"]), h.get("pick_rank"), h.get("pick_score"), h.get("rank"), h.get("demand_score"), h.get("tier"), h.get("gate")]
           for h in c["history"]], {1: 20})
    ek = ["source", "title", "event_id", "series", "match", "top_price", "volume_24h", "open_interest", "n_markets", "move_1d", "end_date"]
    sheet("Topic prediction markets", ek, [[e.get(k) for k in ek] for e in c["events"]], {2: 60})
    nk = ["time", "headline", "source", "sentiment", "label", "topic_mentions", "topic_sentiment", "positive", "negative", "top_sources"]
    sheet("Topic news", nk, [[n.get(k) for k in nk] for n in c["news"]], {2: 80})
    sheet("Topic prices", ["Field", "Value"], [[k, v] for k, v in (c["market"] or {}).items()], {1: 26, 2: 30})

    # the whole market
    sheet("Market briefing", ["Section", "Text"], [[k, v] for k, v in c["briefing"].items()], {1: 16, 2: 140})
    t = report.tables(data_dir)
    for name, hdr, rows, *rest in t["sheets"]:
        if hdr is None:  # rank diffs: three blocks in one sheet
            d = rest[0] or {}
            s = wb.create_sheet(("Market " + name)[:31])
            s.append([f"{d.get('from_et', '–')} ET → {d.get('to_et', '–')} ET"])
            for title, h, rr in zip(report.DIFF_TITLE, report.DIFF_HEAD, rows or ([], [], [])):
                s.append([])
                s.append([title])
                s.append(h)
                for x in rr or [["none"]]:
                    s.append(x)
        else:
            sheet("Market " + name, hdr, rows, {2: 14, 3: 26})
    mk = ["topic", "name", "asset_class", "symbol", "price", "chg_24h", "chg_5d", "vol_daily", "abnormal_move", "kalshi_volume_24h", "polymarket_volume_24h", "price_ts"]
    sheet("Market prices (all)", mk, [[m.get(k) for k in mk] for m in _load(data_dir / "market_data.json", [])], {2: 28})
    sk = ["date", "platform", "sector", "rank", "rank_prev", "buzz", "buzz_chg", "mentions", "mentions_chg_pct", "sentiment", "bullish_pct", "bearish_pct", "top_tickers", "trend"]
    sheet("Market sectors", sk, [[x.get(k) for k in sk] for x in _load(data_dir / "sectors.json", [])], {3: 26, 13: 34})
    run = (_load(data_dir / "runs.json", []) or [{}])[-1] if _load(data_dir / "runs.json", []) else {}
    sheet("Market pull info", ["Field", "Value"], [[k, v] for k, v in run.items()], {1: 28, 2: 40})
    for s in wb.worksheets[1:]:
        for row in s.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=isinstance(cell.value, str) and len(cell.value) > 40, vertical="top")
    wb.save(path)


def filename(c: dict, ext: str) -> str:
    stamp = c["run_ct"].replace(" ", "_").replace(":", "") + "CT"
    safe = "".join(ch for ch in c["topic"] if ch.isalnum() or ch in "-_")[:20]
    return f"topic_card_{safe}_{stamp}.{ext}"
