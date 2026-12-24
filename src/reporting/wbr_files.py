"""Write one WBR as Excel, PDF and CSV."""
from __future__ import annotations

import io
import os
from concurrent.futures import ProcessPoolExecutor

import matplotlib.pyplot as plt
import pandas as pd
import xlsxwriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.common.config import REPORTS, get_logger, settings
from src.kpi.definitions import BY_KEY, format_value
from src.reporting import charts
from src.reporting.excel_style import Styles
from src.wbr import wbr

log = get_logger("wbr")
TITLES = {"region": "Region", "warehouse_name": "Warehouse", "partner_name": "Delivery partner", "due": "Shipments due", "delivered": "Delivered",
          "dispatched": "Dispatched", "revenue_change": "Revenue WoW", "on_time_delivery_rate_change": "On time WoW"}
SHORT = {"orders": "Orders", "revenue": "Revenue", "cancellation_rate": "Cancelled", "on_time_delivery_rate": "On time", "avg_delivery_days": "Avg days",
         "backlog_orders": "Backlog", "late_dispatch_rate": "Late dispatch", "delayed_shipment_pct": "Delivered late", "avg_transit_days": "Transit days"}


def heading(col: str) -> str:
    return TITLES.get(col) or SHORT.get(col) or col


def cell_text(col: str, v) -> str:
    if col.endswith("_change"):
        return "n/a" if pd.isna(v) else f"{v:+.1%}" if col.startswith("revenue") else f"{v * 100:+.1f} pp"
    return format_value(col, v).replace(" days", "") if col in BY_KEY else f"{v:,.0f}" if not isinstance(v, str) else v


# ---------------------------------------------------------------- CSV
def write_csv(pack, folder):
    pack["scorecard"].drop(columns="key").to_csv(folder / "kpi_scorecard.csv", index=False)
    pack["issues"].to_csv(folder / "issues_and_actions.csv", index=False)
    for dim, frame in pack["segments"].items():
        frame.to_csv(folder / f"performance_by_{dim.replace('_name', '')}.csv", index=False)


# ---------------------------------------------------------------- Excel
def write_excel(pack, path):
    with xlsxwriter.Workbook(path, {"nan_inf_to_errors": False}) as book:
        s = Styles(book)
        # Sheet 1: summary
        ws = s.sheet("Summary", f"Weekly Business Review {pack['label']}", f"{pack['period']}  |  {settings()['project']['data_notice']}", [4, 14, 26, 70, 52, 28, 14])
        row = 3
        ws.write(row, 1, "Executive summary", s.section)
        for line in pack["summary"]:
            row += 1
            ws.merge_range(row, 1, row, 4, line, s.wrap)
            ws.set_row(row, 20 if len(line) < 150 else 32)
        row += 2
        ws.write(row, 1, "Issues and recommended actions", s.section)
        row += 1
        ws.write_row(row, 1, ["Severity", "KPI", "What happened", "Recommended action", "Owner", "Due"], s.header)
        first = row + 1
        for r in pack["issues"].itertuples(index=False):
            row += 1
            ws.write_row(row, 1, [r.severity, r.kpi, r.issue, r.action, r.owner, r.due], s.wrap)
            ws.set_row(row, 66)
        if pack["issues"].empty:
            row += 1
            ws.write(row, 1, "None", s.text)
        ws.conditional_format(first, 1, row, 1, {"type": "cell", "criteria": "==", "value": '"High"', "format": s.bad})
        ws.conditional_format(first, 1, row, 1, {"type": "cell", "criteria": "==", "value": '"Medium"', "format": s.warn})
        # Sheet 2: scorecard with live formulas
        ws = s.sheet("KPI Scorecard", "KPI performance against last week and target",
                     "Change, gap and status are formulas. Rate changes are in percentage points (pp). 'Stable' means the change is within normal variation.",
                     [32, 15, 15, 14, 14, 15, 14, 13, 13, 14])
        ws.write_row(3, 0, ["KPI", "This week", "Last week", "Change", "Change %", "Target", "Gap to target", "Status", "Trend", "Week measured"], s.header)
        for i, r in enumerate(pack["scorecard"].itertuples(), start=4):
            fmt, n, higher = s.num(BY_KEY[r.key].fmt), i + 1, BY_KEY[r.key].better == "higher"
            ws.write(i, 0, r.kpi, s.text)
            for col, v in ((1, r.this_week), (2, r.last_week), (5, r.target)):
                ws.write(i, col, "" if pd.isna(v) else v, fmt)
            delta = s.pp if BY_KEY[r.key].fmt == "pct" else s.num(BY_KEY[r.key].fmt, signed=True)
            scale = "*100" if BY_KEY[r.key].fmt == "pct" else ""
            mult = 100 if scale else 1
            ws.write_formula(i, 3, f'=IF(OR(B{n}="",C{n}=""),"",(B{n}-C{n}){scale})', delta, "" if pd.isna(r.change) else r.change * mult)
            ws.write_formula(i, 4, f'=IF(OR(B{n}="",C{n}="",C{n}=0),"",B{n}/C{n}-1)', s.signed_pct, "" if pd.isna(r.change_pct) else r.change_pct)
            gap = "" if r.target is None or pd.isna(r.target) else (r.this_week - r.target) * mult
            ws.write_formula(i, 6, f'=IF(F{n}="","",(B{n}-F{n}){scale})', delta, gap)
            ws.write_formula(i, 7, f'=IF(F{n}="","No target",IF(B{n}{">=" if higher else "<="}F{n},"On target","Missed target"))', s.text, r.status)
            ws.write(i, 8, r.trend, s.text)
            ws.write(i, 9, r.week_measured, s.text)
        end = 3 + len(pack["scorecard"])
        s.status_rules(ws, 4, 7, end, 8)
        ws.autofilter(3, 0, end, 9)
        ws.freeze_panes(4, 1)
        # Sheets 3-5: segments
        for dim, name in (("region", "Regions"), ("warehouse_name", "Warehouses"), ("partner_name", "Delivery Partners")):
            frame = pack["segments"][dim]
            ws = s.sheet(name, f"{name} performance", "Sorted from lowest to highest on-time rate. Red cells miss the target.", [24] + [16] * (len(frame.columns) - 1))
            s.table(ws, 3, frame, [heading(c) for c in frame.columns], [c if not c.endswith("_change") else "signed_pct" for c in frame.columns], pp_columns=["on_time_delivery_rate_change"])
        # Sheet 6: 13-week history
        cols = ["week_start", "orders", "revenue", "cancellation_rate", "on_time_delivery_rate", "avg_delivery_days", "late_dispatch_rate", "backlog_orders"]
        ws = s.sheet("13-Week Trend", "Last 13 weeks", "Source data for the charts.", [14] + [15] * 7)
        end = s.table(ws, 3, pack["history"][cols], ["Week starting"] + [heading(c) for c in cols[1:]], cols)
        for k, (col, title) in enumerate(((2, "Revenue (INR)"), (4, "On-time delivery rate"))):
            chart = book.add_chart({"type": "line"})
            chart.add_series({"name": title, "categories": ["13-Week Trend", 4, 0, end, 0], "values": ["13-Week Trend", 4, col, end, col], "line": {"color": charts.BLUE, "width": 2.25}})
            chart.set_title({"name": title, "name_font": {"size": 11}})
            chart.set_legend({"none": True})
            chart.set_y_axis({"major_gridlines": {"visible": True, "line": {"color": charts.GRID}}, "num_format": '0.0,,"M"' if col == 2 else "0%", **({} if col == 2 else {"min": .8, "max": 1})})
            chart.set_x_axis({"num_format": "dd mmm", "date_axis": True, "major_unit": 14, "major_unit_type": "days"})
            chart.set_size({"width": 560, "height": 260})
            ws.insert_chart(end + 2, 4 * k, chart)


# ---------------------------------------------------------------- PDF
H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=charts.INK)
H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=9, spaceAfter=4, textColor=charts.INK)
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.2, leading=12.6, textColor=charts.INK)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10.4)
NOTE = ParagraphStyle("note", parent=BODY, fontSize=7.8, leading=10, textColor=charts.MUTED)


def pdf_table(rows, widths, flags=(), align_from=1):
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (-1, -1), "Helvetica", 8.3), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
             ("LINEBELOW", (0, 0), (-1, -1), .4, colors.HexColor("#d9dee5")), ("ALIGN", (align_from, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2)]
    for (col, row), colour in flags:
        style += [("TEXTCOLOR", (col, row), (col, row), colors.HexColor(colour)), ("FONT", (col, row), (col, row), "Helvetica-Bold", 8.3)]
    return Table(rows, colWidths=[w * mm for w in widths], style=TableStyle(style), repeatRows=1, hAlign="LEFT")


def trend_image(history) -> Image:
    fig, axes = plt.subplots(2, 2, figsize=(7.4, 3.9))
    for ax, key, title in zip(axes.flat, ("revenue", "on_time_delivery_rate", "cancellation_rate", "backlog_orders"),
                              ("Revenue (INR)", "On-time delivery rate", "Cancellation rate", "Backlog at week end")):
        charts.trend(ax, history, key, title, mark_last=True)
    fig.tight_layout()
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=130)
    plt.close(fig)
    buffer.seek(0)
    return Image(buffer, width=180 * mm, height=180 * mm * 3.9 / 7.4)


def write_pdf(pack, path):
    red, green = charts.RED, "#006c10"
    card = pack["scorecard"]
    rows, flags = [["KPI", "This week", "Last week", "Change", "Target", "Status", "Trend"]], []
    for i, r in enumerate(card.itertuples(), start=1):
        rows.append([r.kpi + ("*" if r.key == "return_rate" else ""), format_value(r.key, r.this_week), format_value(r.key, r.last_week), r.change_text,
                     format_value(r.key, r.target) if r.status != "No target" else "-", r.status, r.trend])
        if r.status != "No target":
            flags.append(((5, i), green if r.status == "On target" else red))
        if r.trend != "Stable":
            flags.append(((6, i), green if r.trend == "Improving" else red))
    story = [Paragraph(f"Weekly Business Review {pack['label']}", H1), Paragraph(f"{pack['period']} &nbsp;|&nbsp; {settings()['project']['data_notice']}", NOTE),
             Paragraph("Executive summary", H2)] + [Paragraph(f"&bull;&nbsp; {line}", BODY) for line in pack["summary"]]
    story += [Paragraph("KPI performance", H2), pdf_table(rows, [47, 25, 25, 20, 23, 22, 18], flags), Spacer(1, 3),
              Paragraph(f"*Return rate covers parcels delivered in {card.set_index('key').loc['return_rate', 'week_measured']}, the newest group whose 10-day return window has closed. "
                        "pp = percentage points. Stable = change is within normal variation.", NOTE),
              Paragraph("Last 13 weeks", H2), trend_image(pack["history"])]
    issue_rows = [[Paragraph(f"<b>{h}</b>", SMALL) for h in ("Severity", "What happened", "Recommended action", "Owner and date")]]
    colour = {"High": red, "Medium": "#9a5b00", "Watch": charts.MUTED}
    for r in pack["issues"].itertuples():
        issue_rows.append([Paragraph(f'<font color="{colour[r.severity]}"><b>{r.severity}</b></font>', SMALL), Paragraph(r.issue, SMALL), Paragraph(r.action, SMALL), Paragraph(f"{r.owner}<br/>{r.due}", SMALL)])
    story += [PageBreak(), Paragraph("Issues and recommended actions", H2)]
    story.append(pdf_table(issue_rows, [17, 72, 60, 31], align_from=9) if len(issue_rows) > 1 else Paragraph("No KPI missed its target or worsened beyond normal variation.", BODY))
    for dim, title in (("region", "Regional performance"), ("warehouse_name", "Warehouse performance"), ("partner_name", "Delivery partner performance")):
        frame = pack["segments"][dim]
        body = [[heading(c) for c in frame.columns]] + [[cell_text(c, v) for c, v in zip(frame.columns, r)] for r in frame.itertuples(index=False)]
        marks = []
        for j, col in enumerate(frame.columns):
            target = settings()["targets"].get(col)
            if target and col != "backlog_orders":
                marks += [((j, i), red) for i, v in enumerate(frame[col], start=1) if (v < target["target"] if target["direction"] == "higher" else v > target["target"])]
        story.append(KeepTogether([Paragraph(title, H2), pdf_table(body, [40] + [140 / (len(frame.columns) - 1)] * (len(frame.columns) - 1), marks)]))
    story += [Spacer(1, 5), Paragraph("Red values miss the target. Weekly figures for a single warehouse or partner rest on small volumes, so look for a pattern over several weeks before acting.", NOTE)]

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor(charts.MUTED))
        canvas.drawString(15 * mm, 9 * mm, f"WBR {pack['label']}  |  Simulated data")
        canvas.drawRightString(195 * mm, 9 * mm, f"Page {doc.page}")

    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=13 * mm, bottomMargin=15 * mm,
                      title=f"Weekly Business Review {pack['label']}", author="Operations Analytics").build(story, onFirstPage=footer, onLaterPages=footer)


# ---------------------------------------------------------------- orchestration
def write_pack(pack) -> str:
    folder = REPORTS / "wbr" / pack["label"]
    folder.mkdir(parents=True, exist_ok=True)
    write_csv(pack, folder)
    write_excel(pack, folder / f"WBR_{pack['label']}.xlsx")
    write_pdf(pack, folder / f"WBR_{pack['label']}.pdf")
    return pack["label"]


def run(ctx: wbr.Context, weeks) -> list[dict]:
    """Write the packs for all weeks, a few at a time, plus one combined history file."""
    packs = [wbr.build(ctx, w) for w in weeks]
    if len(packs) > 4:
        with ProcessPoolExecutor(max_workers=min(4, max(1, (os.cpu_count() or 2) // 2))) as pool:
            list(pool.map(write_pack, packs, chunksize=4))
    else:
        for pack in packs:
            write_pack(pack)
    if len(packs) > 1:
        history = pd.concat([p["scorecard"].drop(columns="key").assign(week=p["label"], week_start=p["week"]) for p in packs])
        history.to_csv(REPORTS / "wbr" / "wbr_scorecard_all_weeks.csv", index=False)
        actions = pd.concat([p["issues"].assign(week=p["label"]) for p in packs])
        actions.to_csv(REPORTS / "wbr" / "wbr_issues_all_weeks.csv", index=False)
    log.info("wrote %d weekly business review(s), latest %s", len(packs), packs[-1]["label"])
    return packs
