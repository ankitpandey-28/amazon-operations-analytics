"""The 8-sheet management workbook. The Executive Summary recalculates when the week is changed."""
from __future__ import annotations

import pandas as pd
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from src.common.config import EXCEL, get_logger, settings
from src.kpi.definitions import BY_KEY, KPIS, RATES
from src.kpi.engine import components
from src.reporting import charts
from src.reporting.excel_style import Styles
from src.wbr.wbr import SCORECARD

log = get_logger("excel")
HEAD = {"week_start": "Week starting", "region": "Region", "warehouse_name": "Warehouse", "partner_name": "Partner", "orders": "Orders", "net_orders": "Orders not cancelled",
        "cancelled": "Cancelled", "revenue": "Revenue", "due": "Shipments due", "on_time": "On time", "delivered": "Delivered", "late_delivered": "Delivered late",
        "delivery_days": "Delivery days (sum)", "transit_days": "Transit days (sum)", "delivered_mature": "Delivered, window closed", "returned": "Returned",
        "dispatched": "Dispatched", "late_dispatch": "Late dispatch", "backlog_orders": "Backlog at week end", "missed_late_dispatch": "Missed, left late"}
WEEKLY = ["week_start", "orders", "net_orders", "cancelled", "revenue", "due", "on_time", "delivered", "late_delivered", "delivery_days", "transit_days",
          "delivered_mature", "returned", "dispatched", "late_dispatch", "backlog_orders"]
RATE_ORDER = ["aov", "cancellation_rate", "return_rate", "on_time_delivery_rate", "delayed_shipment_pct", "avg_delivery_days", "late_dispatch_rate", "avg_transit_days"]


def _head(col):
    return HEAD.get(col) or BY_KEY[col].name


def _rate_formulas(columns):
    """Row formulas numerator / denominator, blank when the denominator is zero."""
    at = {c: xl_col_to_name(i) for i, c in enumerate(columns)}
    return {k: (lambda n, a=at[num], b=at[den]: f'=IF({b}{n}=0,"",{a}{n}/{b}{n})') for k, (num, den) in RATES.items() if k in columns}


def _executive(s, weekly, insights, last):
    ws = s.sheet("Executive Summary", "E-commerce Operations: Executive Summary", settings()["project"]["data_notice"], [34, 16, 16, 15, 15, 15, 16])
    weeks = len(weekly)
    ws.write(3, 0, "Choose a week (Monday) in the yellow cell:", s.section)
    ws.write_datetime(3, 2, last.to_pydatetime(), s.input)
    ws.data_validation(3, 2, 3, 2, {"validate": "list", "source": f"='Weekly Trends'!$A$5:$A${4 + weeks}"})
    ws.write_row(5, 0, ["KPI", "This week", "Last week", "Change", "Change %", "Target", "Status"], s.header)
    table = weekly.set_index("week_start")
    for i, key in enumerate(SCORECARD, start=6):
        kpi, n = BY_KEY[key], i + 1
        lag = settings()["sla"]["return_lag_weeks"] if key == "return_rate" else 0
        col = xl_col_to_name((WEEKLY + RATE_ORDER).index(key))
        now, prev = table.iloc[-1 - lag][key], table.iloc[-2 - lag][key]
        fmt, mult = s.num(kpi.fmt), 100 if kpi.fmt == "pct" else 1
        ws.write(i, 0, kpi.name + (" (delivered 2 weeks earlier)" if lag else ""), s.text)
        for c, shift, value in ((1, lag, now), (2, lag + 1, prev)):
            match = f"MATCH($C$4,'Weekly Trends'!$A$5:$A${4 + weeks},0)-{shift}"
            ws.write_formula(i, c, f"=IFERROR(IF({match}<1,\"\",INDEX('Weekly Trends'!${col}$5:${col}${4 + weeks},{match})),\"\")", fmt, value)
        ws.write_formula(i, 3, f'=IF(OR(B{n}="",C{n}=""),"",(B{n}-C{n}){"*100" if mult == 100 else ""})', s.pp if mult == 100 else s.num(kpi.fmt, True), (now - prev) * mult)
        ws.write_formula(i, 4, f'=IF(OR(B{n}="",C{n}="",C{n}=0),"",B{n}/C{n}-1)', s.signed_pct, now / prev - 1)
        target = settings()["targets"].get(key, {}).get("target")
        ws.write(i, 5, "" if target is None else target, fmt)
        good = kpi.better == "higher"
        status = "No target" if target is None else "On target" if (now >= target if good else now <= target) else "Missed target"
        ws.write_formula(i, 6, f'=IF(F{n}="","No target",IF(B{n}="","",IF(B{n}{">=" if good else "<="}F{n},"On target","Missed target")))', s.text, status)
        better, worse = (">", "<") if good else ("<", ">")
        ws.conditional_format(i, 3, i, 4, {"type": "formula", "criteria": f'=AND(ISNUMBER(D{n}),$D{n}{better}0)', "format": s.good})
        ws.conditional_format(i, 3, i, 4, {"type": "formula", "criteria": f'=AND(ISNUMBER(D{n}),$D{n}{worse}0)', "format": s.bad})
    end = 5 + len(SCORECARD)
    s.status_rules(ws, 6, 6, end, 6)
    ws.write(end + 1, 0, "Green = moved in the right direction, red = wrong direction. Small moves can be normal variation. pp = percentage points.", s.note)
    row = end + 3
    ws.write(row, 0, "Key insights for the full year", s.section)
    ws.write(row + 1, 0, "Insight", s.header)
    ws.merge_range(row + 1, 1, row + 1, 4, "Evidence", s.header)
    ws.merge_range(row + 1, 5, row + 1, 6, "Type", s.header)
    for k, item in enumerate(insights, start=row + 2):
        ws.write(k, 0, item.headline, s.wrap)
        ws.merge_range(k, 1, k, 4, item.evidence, s.wrap)
        ws.merge_range(k, 5, k, 6, item.topic, s.wrap)
        ws.set_row(k, 15 * (2 + len(item.evidence) // 68))
    ws.freeze_panes(3, 0)


def _kpi_sheet(s):
    ws = s.sheet("KPI Metrics", "KPI definitions and full-period values", "Values are formulas over the Weekly Trends sheet: totals of the numerator divided by totals of the denominator.", [30, 16, 13, 46, 42, 42, 40, 34, 46])
    ws.write_row(3, 0, ["KPI", "Full period", "Target", "Definition", "Numerator", "Denominator", "Exclusions", "Reporting period", "How to read it"], s.header)
    row = 3
    for k in KPIS:
        row += 1
        ws.set_row(row, 54)
        name = lambda c: f"tblWeekly[{_head(c)}]"
        if k.key in RATES:
            formula = f"=SUM({name(RATES[k.key][0])})/SUM({name(RATES[k.key][1])})"
        elif k.key == "backlog_orders":
            formula = f"=AVERAGE({name('backlog_orders')})"
        elif k.key in ("orders", "revenue"):
            formula = f"=SUM({name(k.key)})"
        else:
            base = xl_col_to_name(WEEKLY.index(k.key.split("_")[0]))
            n = s.weeks
            formula = f"=('Weekly Trends'!{base}{4 + n}/'Weekly Trends'!{base}5)^(1/{n - 1})-1"
        ws.write(row, 0, k.name + {"backlog_orders": " (average week end)", "orders_wow": " (average, first to last week)", "revenue_wow": " (average, first to last week)"}.get(k.key, ""), s.wrap)
        ws.write_formula(row, 1, formula, s.num(k.fmt), s.values[k.key])
        target = settings()["targets"].get(k.key, {}).get("target")
        ws.write(row, 2, "" if target is None else target, s.num(k.fmt))
        for c, text in enumerate((k.definition, k.numerator, k.denominator, k.exclusions, k.period, k.interpretation), start=3):
            ws.write(row, c, text, s.wrap)
    ws.autofilter(3, 0, row, 8)
    ws.freeze_panes(4, 1)


def _full_period(weekly):
    values = {k: weekly[n].sum() / weekly[d].sum() for k, (n, d) in RATES.items()}
    values |= {"orders": weekly["orders"].sum(), "revenue": weekly["revenue"].sum(), "backlog_orders": weekly["backlog_orders"].mean()}
    for key in ("orders", "revenue"):
        values[f"{key}_wow"] = (weekly[key].iloc[-1] / weekly[key].iloc[0]) ** (1 / (len(weekly) - 1)) - 1
    return values


def _segment_sheet(s, fact, dim, sheet, title, table_name, columns, summary, chart_key):
    """Summary block (SUMIFS over the detail table) with the filterable weekly detail below."""
    detail = components(fact, [dim])
    names = sorted(detail[dim].unique())
    frame = detail[["week_start", dim, *columns]]
    rates = [k for k in summary if k in RATES]
    for k in rates:
        num, den = RATES[k]
        frame = frame.assign(**{k: detail[num] / detail[den].where(detail[den] > 0)})
    ws = s.sheet(sheet, title, "Top: full-period summary (formulas). Below: weekly detail to filter or use in a PivotTable. For a PivotTable, sum the count columns and divide; do not average the rates.",
                 [22, 22] + [15] * (len(frame.columns) - 2))
    ws.write_row(3, 0, [_head(dim)] + [_head(k) + (" (avg)" if k == "backlog_orders" else "") for k in summary], s.header)
    ws.set_row(3, 30)
    sums = detail.groupby(dim)[list(columns)].sum()
    for i, name in enumerate(names, start=4):
        ws.write(i, 0, name, s.text)
        for j, key in enumerate(summary, start=1):
            sumifs = lambda c: f"SUMIFS({table_name}[{_head(c)}],{table_name}[{_head(dim)}],$A{i + 1})"
            if key in RATES:
                num, den = RATES[key]
                formula, value = f"=IFERROR({sumifs(num)}/{sumifs(den)},\"\")", sums.loc[name, num] / sums.loc[name, den]
            elif key == "backlog_orders":
                formula, value = f"={sumifs(key)}/{s.weeks}", sums.loc[name, key] / s.weeks
            else:
                formula, value = f"={sumifs(key)}", sums.loc[name, key]
            ws.write_formula(i, j, formula, s.num(BY_KEY[key].fmt if key in BY_KEY else "int"), value)
    end = 3 + len(names)
    for j, key in enumerate(summary, start=1):
        s.target_rule(ws, 4, end, j, key)
    chart, c = s.book.add_chart({"type": "bar"}), summary.index(chart_key) + 1
    chart.add_series({"name": _head(chart_key), "categories": [sheet, 4, 0, end, 0], "values": [sheet, 4, c, end, c], "fill": {"color": charts.BLUE}, "gap": 60,
                      "data_labels": {"value": True, "num_format": "0.0%"}})
    chart.set_title({"name": f"{_head(chart_key)}, full period", "name_font": {"size": 11}})
    chart.set_legend({"none": True})
    chart.set_y_axis({"reverse": True, "major_gridlines": {"visible": False}})
    chart.set_x_axis({"visible": False, "major_gridlines": {"visible": False}, "min": 0})
    chart.set_size({"width": 640, "height": 250})
    ws.insert_chart(end + 2, 0, chart)
    start = end + 17
    ws.write(start - 1, 0, "Weekly detail", s.section)
    s.table(ws, start, frame, [_head(c) for c in frame.columns], list(frame.columns), name=table_name, formulas=_rate_formulas(list(frame.columns)), freeze=False)
    ws.freeze_panes(4, 1)


def _trends(s, weekly):
    columns = WEEKLY + RATE_ORDER
    frame = weekly[columns]
    ws = s.sheet("Weekly Trends", "Weekly KPI trend", "Counts come from the pipeline; rates are formulas. Red cells miss the target. The latest return rate is blank until its return window closes.", [14] + [14] * (len(columns) - 1))
    end = s.table(ws, 3, frame, [_head(c) for c in columns], columns, name="tblWeekly", formulas=_rate_formulas(columns))
    ws.set_row(3, 42)
    for k, key in enumerate(("revenue", "on_time_delivery_rate", "backlog_orders")):
        col, chart = columns.index(key), s.book.add_chart({"type": "line"})
        chart.add_series({"name": _head(key), "categories": ["Weekly Trends", 4, 0, end, 0], "values": ["Weekly Trends", 4, col, end, col], "line": {"color": charts.BLUE, "width": 2}})
        chart.set_title({"name": _head(key), "name_font": {"size": 11}})
        chart.set_legend({"none": True})
        chart.set_x_axis({"date_axis": True, "num_format": "mmm yy", "major_unit": 2, "major_unit_type": "months"})
        chart.set_y_axis({"major_gridlines": {"visible": True, "line": {"color": charts.GRID}}, "num_format": {"revenue": '0.0,,"M"', "on_time_delivery_rate": "0%"}.get(key, "0"), **({"min": .8, "max": 1} if "rate" in key else {"min": 0})})
        chart.set_size({"width": 560, "height": 270})
        ws.insert_chart(end + 2, 6 * k, chart)


def _quality(s, card_raw, card_clean, summary, actions):
    ws = s.sheet("Data Quality", "Data quality validation", "Faults were planted in the simulated data to test these checks. Nothing was deleted silently.", [40, 30, 14, 12, 16, 16, 12])
    ws.write_row(3, 0, ["Measure", "Raw data", "After cleaning"], s.header)
    for i, (label, key, fmt) in enumerate([("Total records checked", "total_records", "int"), ("Valid records", "valid_records", "int"), ("Invalid records", "invalid_records", "int"), ("Validation status", "status", "text")], start=4):
        ws.write(i, 0, label, s.text)
        ws.write(i, 1, card_raw[key], s.num(fmt))
        ws.write(i, 2, card_clean[key], s.num(fmt))
    ws.write(8, 0, "Valid rate", s.text)
    ws.write_formula(8, 1, "=B6/B5", s.num("pct"), card_raw["valid_rate"])
    ws.write_formula(8, 2, "=C6/C5", s.num("pct"), card_clean["valid_rate"])
    ws.write(10, 0, "Cleaning decisions", s.section)
    ws.write_row(11, 0, ["Problem", "Action", "Rows"], s.header)
    ws.merge_range(11, 3, 11, 6, "Reasoning", s.header)
    for i, r in enumerate(actions.itertuples(index=False), start=12):
        ws.write(i, 0, r.problem, s.wrap)
        ws.write(i, 1, r.action, s.wrap)
        ws.write(i, 2, r.rows, s.num("int"))
        ws.merge_range(i, 3, i, 6, r.reasoning, s.wrap)
        ws.set_row(i, 30)
    start = 14 + len(actions)
    ws.write(start - 1, 0, "All checks on the raw data", s.section)
    end = s.table(ws, start, summary, ["Check", "Category", "Table", "Severity", "Records checked", "Records failed", "Status"], ["text"] * 4 + ["int", "int", "text"], name="tblChecks", freeze=False)
    s.status_rules(ws, start + 1, 6, end, 6)
    ws.freeze_panes(3, 0)


def _rca(s, investigations):
    ws = s.sheet("Root Cause Analysis", "Root cause investigations", "Observational evidence: it shows where a change is concentrated. The 'To confirm' column lists what is needed to prove the cause.", [26, 46, 60, 46, 44, 44, 46])
    ws.write_row(3, 0, ["Investigation", "Observation", "Evidence", "Leading hypothesis", "Business impact", "To confirm", "Recommended action"], s.header)
    row = 3
    for i in investigations:
        row += 1
        evidence = "\n".join(e.replace("**", "") for e in i.evidence)
        for c, text in enumerate((i.title, i.observation, evidence, i.root_cause, i.impact, i.confirm, i.action)):
            ws.write(row, c, text, s.wrap)
        ws.set_row(row, 200)
    row += 2
    ws.write(row, 0, "Contribution of each segment to the change", s.section)
    frames = []
    for i in investigations:
        for name, t in i.tables.items():
            if "contribution" in t:
                rate = "base_rate" in t
                frames.append(pd.DataFrame({"Investigation": i.title, "Segment": t.iloc[:, 0], "Dimension": name.replace("by_", "").replace("_name", "").replace("_", " "),
                                            "Baseline": t["base_rate" if rate else "base_value"], "Focus": t["focus_rate" if rate else "focus_value"], "Share of change": t["share_of_change"], "Measure": "rate" if rate else "per week"}))
    table = pd.concat(frames, ignore_index=True)
    end = s.table(ws, row + 1, table, list(table.columns), ["text", "text", "text", "decimal", "decimal", "pct", "text"], name="tblRootCause", freeze=False)
    ws.conditional_format(row + 2, 5, end, 5, {"type": "data_bar", "bar_color": "#84b9f3", "bar_solid": True})
    ws.freeze_panes(4, 1)


def write(fact, weekly, insights, investigations, quality) -> None:
    EXCEL.mkdir(exist_ok=True)
    path = EXCEL / "operations_analysis.xlsx"
    with xlsxwriter.Workbook(path) as book:
        book.set_calc_mode("auto")
        s = Styles(book)
        s.weeks, s.values = len(weekly), _full_period(weekly)
        _executive(s, weekly, insights, weekly["week_start"].iloc[-1])
        _kpi_sheet(s)
        _trends(s, weekly)
        order_cols = ["orders", "net_orders", "cancelled", "revenue", "due", "on_time", "delivered", "late_delivered", "delivery_days", "delivered_mature", "returned", "backlog_orders"]
        _segment_sheet(s, fact, "region", "Regional Analysis", "Regional performance", "tblRegion", order_cols,
                       ["orders", "revenue", "aov", "cancellation_rate", "return_rate", "on_time_delivery_rate", "avg_delivery_days", "backlog_orders"], "on_time_delivery_rate")
        _segment_sheet(s, fact, "warehouse_name", "Warehouse Analysis", "Warehouse performance", "tblWarehouse",
                       ["orders", "cancelled", "due", "on_time", "missed_late_dispatch", "dispatched", "late_dispatch", "backlog_orders"], ["orders", "dispatched", "late_dispatch_rate", "on_time_delivery_rate", "cancellation_rate", "backlog_orders"], "late_dispatch_rate")
        _segment_sheet(s, fact, "partner_name", "Delivery Analysis", "Delivery partner performance", "tblPartner",
                       ["due", "on_time", "missed_late_dispatch", "delivered", "late_delivered", "transit_days"], ["due", "delivered", "on_time_delivery_rate", "delayed_shipment_pct", "avg_transit_days"], "on_time_delivery_rate")
        _quality(s, *quality)
        _rca(s, investigations)
    log.info("wrote %s", path.name)
