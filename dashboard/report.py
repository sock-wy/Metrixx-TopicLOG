"""PDF and Excel exports of the ranking: overall, by category, and how the ranking changed.

export(data_dir, out_dir, fmt) reads topic_log.json and rank_changes.json from data_dir and writes
topiclog_ranking_<YYYY-MM-DD_HHMM>CT.pdf or .xlsx to out_dir. Needs openpyxl (Excel) and reportlab (PDF).
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib

from . import rankhist

DISCLAIMER = ("Topic Log ranks topics by public attention, prediction-market and price data. It describes what is "
              "being watched, not what to trade. Not investment advice.")


def _load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _pct(v):
    return None if v is None else round(v * 100, 2)


def tables(data_dir: pathlib.Path) -> dict:
    rows = _load(data_dir / "topic_log.json", [])
    ch = (_load(data_dir / "rank_changes.json", [{}]) or [{}])[0] or {}
    run_ts = rows[0]["run_ts"] if rows else None
    top = sorted((r for r in rows if r.get("pick_rank")), key=lambda r: r["pick_rank"])
    overall = [[r["pick_rank"], r["topic"], r.get("name"), rankhist.CATEGORIES.get(r.get("asset_class"), r.get("asset_class")),
                r.get("pick_score"), r.get("pick_tier"), r.get("price"), _pct(r.get("chg_24h"))] for r in top[:50]]
    cat = [[c["category"], c["category_rank"], c["rank"], c["topic"], c["name"], c["score"], c["tier"], c["price"], _pct(c["chg_24h"])]
           for c in rankhist.by_category(rows)]

    def diff(d):
        if not d:
            return [], [], []
        return ([[e["rank"], e["topic"], e["name"], e["category"], e["prev_rank"]] for e in d["entered"]],
                [[e["prev_rank"], e["topic"], e["name"], e["category"], e["rank"]] for e in d["dropped"]],
                [[m["topic"], m["name"], m["category"], m["prev_rank"], m["rank"], m["change"]] for m in d["movers"]])
    pp, pd = ch.get("vs_prev_pull"), ch.get("vs_prev_day")
    return {
        "run_ts": run_ts, "run_ct": rankhist.to_ct(run_ts) if run_ts else "", "run_et": rankhist.to_et(run_ts) if run_ts else "",
        "changes": ch,
        "sheets": [
            ("Overall", ["Rank", "Topic", "Name", "Category", "Score", "Tier", "Price", "24h %"], overall),
            ("By category", ["Category", "Rank in category", "Overall rank", "Topic", "Name", "Score", "Tier", "Price", "24h %"], cat),
            ("Vs previous pull", None, diff(pp), pp),
            ("Vs previous day", None, diff(pd), pd),
            ("Drivers, vs day before", DRV_HEAD, _drv(ch.get("drivers_day"))),
            ("Drivers, vs pull before", DRV_HEAD, _drv(ch.get("drivers_pull"))),
            ("Four angles, vs day before", ANG_HEAD, _ang(ch.get("angles_day"))),
            ("Four angles, vs pull before", ANG_HEAD, _ang(ch.get("angles_pull"))),
            ("Top-10 streaks", ["Topic", "Name", "Category", "Rank now", "Current streak (days)", "Longest streak", "Days in top 10", "Days tracked"],
             [[s["topic"], s["name"], s["category"], s["rank_now"], s["current_streak"], s["longest_streak"], s["days_in_top"], s["days"]]
              for s in ch.get("streaks", [])]),
            ("Daily picks", ["Date", "Pull (ET)", "Pick of record", "Topic", "Name", "Category", "Score", "Rank next day"],
             [[p["date"], p["run_et"], "yes" if p["of_record"] else "no (last pull of day)", p["topic"], p["name"], p["category"], p["score"],
               p["next_day_rank"] if p["next_day_rank"] is not None else ("out of top 50" if p["has_next"] else "")]
              for p in ch.get("picks", [])]),
        ],
    }


DRV_HEAD = ["Topic", "Name", "Category", "Rank before", "Rank now", "Places", "Driven by", "Attention (pts)", "Price & volume (pts)", "Money (pts)"]
ANG_HEAD = ["Angle", "Direction", "Topic", "Name", "Before", "After", "Change", "Rank now"]
ANG_LABEL = {"attention": "Attention (x normal)", "money": "Money (OI x normal)", "price": "Price (sigma)", "sentiment": "Sentiment (-1 to 1)"}


def _drv(rows):
    return [[r["topic"], r["name"], r["category"], r["prev_rank"], r["rank"], r["places"], r["main"],
             *[round(r["by_angle"].get(k, 0) * 100, 1) for k in ("attention", "price", "money")]] for r in rows or []]


def _ang(a):
    out = []
    for k in ("attention", "money", "price", "sentiment"):
        for d, lab in (("up", "rose"), ("down", "fell")):
            for x in ((a or {}).get("angles", {}).get(k, {}).get(d) or []):
                out.append([ANG_LABEL[k], lab, x["topic"], x["name"], x["before"], x["after"], x["change"], x["rank"]])
    return out


DIFF_HEAD = (["Rank now", "Topic", "Name", "Category", "Rank before"], ["Rank before", "Topic", "Name", "Category", "Rank now"],
             ["Topic", "Name", "Category", "Rank before", "Rank now", "Places gained"])
DIFF_TITLE = ("Entered the top 10", "Left the top 10", "Biggest moves (top 20)")


def _xlsx(t, path):
    """Ranking export in the dark Metrixx look (same as the topic card workbook): near-black paper, plum headers, light ink."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.chart.axis import ChartLines
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.chart.text import RichText, Text
    from openpyxl.chart.title import Title
    from openpyxl.drawing.line import LineProperties
    from openpyxl.drawing.text import CharacterProperties, Font as DFont, Paragraph, ParagraphProperties, RegularTextRun, RichTextProperties
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    COVER, PAPER, PANEL, PLUM, PLUMINK, STRIPE, RULE, INK, MUTED = (
        "1D1E20", "18191B", "222326", "96519E", "CE98D5", "26272B", "36373C", "F3F0F5", "A9A7B0")
    F = lambda **k: Font(name="Arial", **({"color": INK} | k))
    fill = lambda col: PatternFill("solid", fgColor=col)
    thin = Border(bottom=Side(style="thin", color=RULE))
    FMT = {"Score": "0.00", "Price": "#,##0.00", "24h %": "+0.00;-0.00", "Before": "0.00", "After": "0.00", "Change": "+0.00;-0.00",
           "Attention (pts)": "+0.0;-0.0", "Price & volume (pts)": "+0.0;-0.0", "Money (pts)": "+0.0;-0.0", "Places": "+0;-0", "Places gained": "+0;-0"}
    WIDE = {"Name": 28, "Topic": 12, "Category": 16, "Angle": 22, "Driven by": 16, "Pull (ET)": 18, "Pick of record": 14}
    wb = Workbook()

    def band(ws, title, sub, ncols=10):
        for row in (1, 2, 3):
            for j in range(1, max(ncols, 8) + 1):
                ws.cell(row=row, column=j).fill = fill(COVER)
        ws.cell(row=1, column=1, value="metrixx · Topic Log").font = F(bold=True, size=10, color=PLUMINK)
        ws.cell(row=2, column=1, value=title).font = F(bold=True, size=16, color="FFFFFF")
        ws.cell(row=3, column=1, value=sub).font = F(size=10, color=MUTED)
        ws.row_dimensions[2].height = 26
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.tabColor = PLUM

    def table(ws, header, rows, top):
        for j, h in enumerate(header, 1):
            c = ws.cell(row=top, column=j, value=h)
            c.font, c.fill, c.alignment = F(bold=True, color="FFFFFF", size=10), fill(PLUM), Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[top].height = 22
        for i, r in enumerate(rows, top + 1):
            for j, v in enumerate(r, 1):
                c = ws.cell(row=i, column=j, value=v)
                c.font, c.border, c.fill = F(size=10, bold=(j == 2 and header[1] == "Topic")), thin, fill(STRIPE if (i - top) % 2 == 0 else PANEL)
                c.alignment = Alignment(vertical="top")
                f = FMT.get(header[j - 1]) if j <= len(header) else None
                if f and isinstance(v, (int, float)):
                    c.number_format = f
                if isinstance(v, (int, float)) and header[j - 1] in ("24h %", "Change", "Places", "Places gained") and v:
                    c.font = F(size=10, color="6FD9A2" if v > 0 else "F08A80")
        for j, h in enumerate(header, 1):
            col = ws.column_dimensions[get_column_letter(j)]
            col.width = max(col.width or 0, WIDE.get(h, 14))
        return top + len(rows)

    # ---- Overview
    ws = wb.active
    ws.title = "Overview"
    ch_ = t["changes"]
    band(ws, "Topic Log ranking", f"Pull {t['run_ct']} CT ({t['run_et']} ET)", 12)
    lines = [f"History: {ch_.get('pulls', 0)} pulls over {ch_.get('days', 0)} days, {ch_.get('first_et', '')} to {ch_.get('last_et', '')} ET.",
             "Ranking of record: pick rank (w2). The afternoon pull (16:15 ET) is the pick of record; earlier pulls are previews.",
             "Rank changes compare the top 10. Each tab is one view of this pull."]
    for k, line in enumerate(lines, 5):
        ws.cell(row=k, column=1, value=line).font = F(size=10.5)
    sheets = {x[0]: x for x in t["sheets"]}
    o = sheets.get("Overall")
    top = 10
    if o and o[2]:
        ws.cell(row=top - 1, column=1, value="TOP 10 AT THIS PULL").font = F(bold=True, size=9, color=PLUMINK)
        last = table(ws, o[1], o[2][:10], top)
        ws.cell(row=last + 2, column=1, value=DISCLAIMER).font = F(size=8, italic=True, color=MUTED)
        # chart: score of the top 15
        n = min(15, len(o[2]))
        cd = wb.create_sheet("_chart")
        for k, r in enumerate(o[2][:n], 1):
            cd.cell(row=k, column=1, value=f"#{r[0]} {r[1]}")
            cd.cell(row=k, column=2, value=r[4])
        cd.sheet_state = "hidden"
        bc = BarChart()
        bc.type, bc.height, bc.width, bc.legend = "bar", 9, 18, None
        bc.add_data(Reference(cd, min_col=2, min_row=1, max_row=n))
        bc.set_categories(Reference(cd, min_col=1, min_row=1, max_row=n))
        bc.series[0].graphicalProperties = GraphicalProperties(solidFill=PLUM, ln=LineProperties(noFill=True))
        cp = CharacterProperties(sz=1200, b=True, solidFill=INK, latin=DFont(typeface="Arial"))
        bc.title = Title(tx=Text(rich=RichText(bodyPr=RichTextProperties(), p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), r=[RegularTextRun(rPr=cp, t=f"Score of the top {n} (0 to 1)")])])), overlay=False)
        bc.graphical_properties = GraphicalProperties(solidFill=PANEL, ln=LineProperties(solidFill=RULE))
        bc.plot_area.graphicalProperties = GraphicalProperties(solidFill=PANEL, ln=LineProperties(noFill=True))
        ax_t = CharacterProperties(sz=900, solidFill=MUTED, latin=DFont(typeface="Arial"))
        for ax in (bc.x_axis, bc.y_axis):
            ax.txPr = RichText(bodyPr=RichTextProperties(), p=[Paragraph(pPr=ParagraphProperties(defRPr=ax_t), endParaRPr=ax_t)])
            ax.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill=RULE))
            ax.delete = False
        bc.y_axis.majorGridlines = ChartLines(spPr=GraphicalProperties(ln=LineProperties(solidFill="2C2D31")))
        bc.y_axis.scaling.min, bc.y_axis.scaling.max, bc.y_axis.numFmt = 0, 1, "0.0"
        bc.x_axis.scaling.orientation = "maxMin"
        ws.add_chart(bc, f"A{last + 4}")

    # ---- one sheet per view
    for sheet in t["sheets"]:
        ws = wb.create_sheet(sheet[0][:31])
        if sheet[1] is None:  # a diff: three blocks
            d = sheet[3] or {}
            band(ws, "Rank changes · " + sheet[0].lower(), f"{d.get('from_et', '–')} ET → {d.get('to_et', '–')} ET"
                 + (f" · top-10 turnover {d['turnover']:.0%}" if d.get("turnover") is not None else ""), 6)
            row = 5
            for title, h, rows in zip(DIFF_TITLE, DIFF_HEAD, sheet[2] or ([], [], [])):
                ws.cell(row=row, column=1, value=title).font = F(bold=True, size=11, color=PLUMINK)
                row = table(ws, h, rows or [["none"]], row + 1) + 2
        else:
            band(ws, sheet[0], f"Pull {t['run_ct']} CT ({t['run_et']} ET)", len(sheet[1]))
            table(ws, sheet[1], sheet[2], 5)
            ws.freeze_panes = "A6"

    for w in wb.worksheets:  # dark paper everywhere, including empty cells around the tables
        if w.sheet_state == "hidden":
            continue
        for row in w.iter_rows(min_row=1, max_row=max(w.max_row + 40, 80), max_col=max(w.max_column + 6, 16)):
            for c in row:
                if c.fill.fill_type is None:
                    c.fill = fill(PAPER)
                    if c.font.color is None:
                        c.font = F(size=c.font.sz or 10)
    wb.save(path)


def _pdf(t, path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    ss = getSampleStyleSheet()
    small = ss["BodyText"].clone("small", fontSize=7.5, leading=9.5)
    cell = ss["BodyText"].clone("cell", fontSize=7, leading=8.5)
    headc = cell.clone("headc", textColor=colors.white, fontName="Helvetica-Bold")

    def tbl(header, rows, widths=None):
        if not rows:
            return Paragraph("None.", small)
        def num(v):
            return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.4g}"
        fmt = lambda v, st=cell: Paragraph("" if v is None else (num(v) if isinstance(v, float) else str(v)), st)
        tb = Table([[fmt(h, headc) for h in header]] + [[fmt(v) for v in r] for r in rows], colWidths=widths, repeatRows=1)
        tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1d1f24")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f4f6")]),
                                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return tb

    def foot(c, d):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#6b7280"))
        c.drawString(0.5 * inch, 0.35 * inch, DISCLAIMER)
        c.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=landscape(letter), leftMargin=0.5 * inch, rightMargin=0.5 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.55 * inch, title="Topic Log ranking")
    ch = t["changes"]
    s = [Paragraph("Topic Log ranking", ss["Title"]),
         Paragraph(f"Pull of {t['run_ct']} CT ({t['run_et']} ET). History: {ch.get('pulls', 0)} pulls over {ch.get('days', 0)} days "
                   f"({ch.get('first_et', '')} to {ch.get('last_et', '')} ET).", small), Spacer(1, 6)]
    sheets = {x[0]: x for x in t["sheets"]}
    o = sheets["Overall"]
    s += [Paragraph("Overall, top 25", ss["Heading2"]), tbl(o[1], o[2][:25])]
    s += [PageBreak(), Paragraph("By category (top 10 in each)", ss["Heading2"])]
    c = sheets["By category"]
    s.append(tbl(c[1], c[2]))
    for name in ("Vs previous pull", "Vs previous day"):
        d = sheets[name]
        meta = d[3] or {}
        s += [PageBreak(), Paragraph(f"Rank changes: {name.lower()}", ss["Heading2"]),
              Paragraph(f"{meta.get('from_et', '–')} ET → {meta.get('to_et', '–')} ET"
                        + (f" · top-10 turnover {meta['turnover']:.0%}" if meta.get("turnover") is not None else ""), small)]
        for title, h, rows in zip(DIFF_TITLE, DIFF_HEAD, d[2] or ([], [], [])):
            s += [Paragraph(title, ss["Heading4"]), tbl(h, rows)]
    s.append(PageBreak())
    for name in ("Drivers, vs day before", "Four angles, vs day before", "Daily picks"):
        x = sheets[name]
        s += [Paragraph(name, ss["Heading2"]), tbl(x[1], x[2][:30]), Spacer(1, 8)]
    doc.build(s, onFirstPage=foot, onLaterPages=foot)


def export(data_dir: pathlib.Path, out_dir: pathlib.Path, fmt: str) -> pathlib.Path:
    t = tables(data_dir)
    if not t["run_ts"]:
        raise RuntimeError("No pull yet: nothing to export.")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = t["run_ct"].replace(" ", "_").replace(":", "")
    path = out_dir / f"topiclog_ranking_{stamp}CT.{'xlsx' if fmt == 'xlsx' else 'pdf'}"
    try:
        (_xlsx if fmt == "xlsx" else _pdf)(t, path)
    except ImportError as e:
        raise RuntimeError(f"Export needs {'openpyxl' if fmt == 'xlsx' else 'reportlab'}; reopen the app once online to install it ({e}).")
    return path


def table_pdf(title: str, note: str, header: list, rows: list, out_dir: pathlib.Path) -> pathlib.Path:
    """Any table on the page as a PDF (the Export PDF buttons under Raw data, Market data, Daily picks...)."""
    import datetime as dt
    import re
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import landscape, letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except Exception as e:
        raise RuntimeError(f"Export needs reportlab; reopen the app once online to install it ({e}).")
    from xml.sax.saxutils import escape
    ss = getSampleStyleSheet()
    small = ss["BodyText"].clone("small", fontSize=7.5, leading=9.5)
    cell = ss["BodyText"].clone("cell", fontSize=6.8, leading=8.2)
    headc = cell.clone("headc", textColor=colors.white, fontName="Helvetica-Bold")
    rows = [[str(v) for v in r[: len(header)]] for r in rows[:3000]]
    p = lambda v, st=cell: Paragraph(escape(str(v)), st)
    tb = Table([[p(h, headc) for h in header]] + [[p(v) for v in r] for r in rows], repeatRows=1)
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#292A2C")),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f2f6")]),
                            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d9d6de")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))

    def foot(c, d):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#6b7280"))
        c.drawString(0.5 * inch, 0.35 * inch, DISCLAIMER)
        c.restoreState()

    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    path = out_dir / f"{re.sub(r'[^A-Za-z0-9]+', '_', title).strip('_').lower()[:50] or 'table'}_{stamp}.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=landscape(letter), leftMargin=0.5 * inch, rightMargin=0.5 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.55 * inch, title=title)
    s = [Paragraph(escape(title), ss["Title"])]
    if note:
        s.append(Paragraph(escape(note), small))
    s += [Paragraph(f"{len(rows)} rows · exported {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}", small), Spacer(1, 6), tb]
    doc.build(s, onFirstPage=foot, onLaterPages=foot)
    return path
