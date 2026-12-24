"""Build tableau/operations_dashboards.twbx: six dashboards with the CSV data packed inside.

Every rate is SUM(numerator) / SUM(denominator), so it stays correct under any filter."""
from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pandas as pd
from tableauhyperapi import Connection, CreateMode, HyperProcess, Inserter, Nullability, SqlType, TableDefinition, TableName, Telemetry

from src.common.config import ROOT, TABLEAU, get_logger, settings

log = get_logger("tableau")
OUT = ROOT / "tableau" / "operations_dashboards.twbx"
BLUE, GREY, RED, GREEN, INK = "#257de0", "#b9bec5", "#dc3c3d", "#0aac23", "#191919"
RECENT = "[week_start] > DATEADD('week', -13, {MAX([week_start])})"


def _latest(num, den=None, back=0):
    pick = lambda c: f"SUM(IF [week_start] = DATEADD('week', -{back}, {{MAX([week_start])}}) THEN [{c}] END)"
    return pick(num) + (f" / {pick(den)}" if den else "")


# name -> (caption, formula, data type, number format)
RATES = {"otd": ("On-time rate", "SUM([on_time]) / SUM([due])", "real", "p0.0%")}
GRID = {"otd0": ("On-time %", "SUM([on_time]) / SUM([due])", "real", "p0%"), "wk": ("ISO week", "RIGHT([week_label], 3)", "string", ""), "recent": ("Last 13 weeks", RECENT, "boolean", "")}


def _hit(rate, target, sign):
    return ("Target status", f"IF {rate} {sign} {target} THEN 'On target' ELSE 'Missed target' END", "string", "")


T = {k: v["target"] for k, v in settings()["targets"].items()}
HIT = {"hit": _hit("SUM([on_time]) / SUM([due])", T["on_time_delivery_rate"], ">=")}
# text results of an aggregate calculation: these are measures, not dimensions
AGGREGATE_TEXT = {"hit", "hit_late", "peak"}
CALCS = {
    "1_executive_kpi": {
        **RATES, "cancel": ("Cancellation rate", "SUM([cancelled]) / SUM([orders])", "real", "p0.0%"),
        "t_rev": ("Revenue, latest week (INR)", _latest("revenue"), "real", "n#,##0"), "t_ord": ("Orders, latest week", _latest("orders"), "real", "n#,##0"),
        "t_otd": ("On-time rate, latest week", _latest("on_time", "due"), "real", "p0.0%"), "t_can": ("Cancellation rate, latest week", _latest("cancelled", "orders"), "real", "p0.0%"),
        "t_ret": ("Return rate, delivered 2 weeks earlier", _latest("returned", "delivered_mature", 2), "real", "p0.0%"), "t_back": ("Backlog, latest week end", _latest("backlog_orders"), "real", "n#,##0")},
    "2_regional_performance": {**RATES, **GRID, **HIT},
    "3_warehouse_performance": {**RATES, "hit_late": _hit("SUM([late_dispatch]) / SUM([dispatched])", T["late_dispatch_rate"], "<="),
        "role": ("Backlog peak", "IF {FIXED [warehouse_name] : MAX([backlog_orders])} = {MAX([backlog_orders])} THEN 'Highest peak' ELSE 'Other sites' END", "string", ""),
        "peak": ("Peak label", "IF SUM([backlog_orders]) = MIN({MAX([backlog_orders])}) THEN MIN([warehouse_name]) END", "string", ""), "late": ("Late dispatch rate", "SUM([late_dispatch]) / SUM([dispatched])", "real", "p0.0%"), **GRID, **HIT},
    "4_delivery_partner": {**RATES, "lane": ("Lane", "[region] + ' / ' + [partner_name]", "string", ""), **GRID, **HIT,
                           "transit": ("Average transit days", "SUM([transit_days]) / SUM([delivered])", "real", "n0.00")},
    "5_weekly_business_review": {},
    "6_root_cause_analysis": {"driver": ("Role", "IF [is_driver] THEN 'Driver' ELSE 'Other' END", "string", ""), "top": ("Largest 8", "[rank] <= 8", "boolean", "")},
}
CAPTION = {"week_start": "Week starting", "week_label": "Week", "region": "Region", "category": "Category", "warehouse_name": "Warehouse", "partner_name": "Delivery partner", "revenue": "Revenue (INR)",
           "due": "Shipments due", "backlog_orders": "Backlog at week end", "kpi": "KPI", "status": "Status", "trend": "Trend", "share_of_change": "Share of change", "segment": "Segment",
           "investigation": "Investigation", "dimension": "Dimension", "baseline_value": "Baseline", "focus_value": "Focus period", "sale_event": "Sale event", "this_week_text": "This week", "last_week_text": "Last week", "target_text": "Target", "baseline_text": "Baseline", "focus_text": "Focus period"}


class Source:
    """One CSV file as a Tableau data source."""
    def __init__(self, file):
        self.file, self.id = file, f"federated.ops{file[0]}"
        frame = pd.read_csv(TABLEAU / f"{file}.csv", keep_default_na=False, na_values=[""])
        kind = lambda c: "date" if c == "week_start" else "boolean" if frame[c].dtype == bool else "integer" if pd.api.types.is_integer_dtype(frame[c]) else "real" if pd.api.types.is_numeric_dtype(frame[c]) else "string"
        self.types = {c: kind(c) for c in frame}

    def column(self, name):
        if name in CALCS[self.file]:
            caption, formula, dtype, fmt = CALCS[self.file][name]
            role = "measure" if dtype == "real" or name in AGGREGATE_TEXT else "dimension"
            form = f" default-format={quoteattr(fmt)}" if fmt else ""
            return (f"<column caption={quoteattr(caption)} datatype='{dtype}'{form} name='[{name}]' role='{role}' type='{'quantitative' if dtype == 'real' else 'nominal'}'>"
                    f"<calculation class='tableau' formula={quoteattr(formula)} /></column>")
        dtype = self.types[name]
        numeric = dtype in ("integer", "real")
        fmt = " default-format='p0%'" if name == "share_of_change" else " default-format='n#,##0'" if name in ("revenue", "due", "orders") else ""
        kind = "quantitative" if numeric else "ordinal" if dtype == "date" else "nominal"
        return f"<column caption={quoteattr(CAPTION.get(name, name))} datatype='{dtype}'{fmt} name='[{name}]' role='{'measure' if numeric else 'dimension'}' type='{kind}' />"

    def pill(self, name, mode=None):
        """(instance name, instance xml). mode 'line' = continuous date."""
        calc = CALCS[self.file].get(name)
        if calc and calc[2] == "real":
            derivation, prefix, suffix, kind = "User", "usr", "qk", "quantitative"
        elif name in AGGREGATE_TEXT:
            derivation, prefix, suffix, kind = "User", "usr", "nk", "nominal"
        elif not calc and self.types[name] in ("integer", "real"):
            derivation, prefix, suffix, kind = "Sum", "sum", "qk", "quantitative"
        elif name == "week_start":
            derivation, prefix, suffix, kind = "None", "none", *(("qk", "quantitative") if mode == "line" else ("ok", "ordinal"))
        else:
            derivation, prefix, suffix, kind = "None", "none", "nk", "nominal"
        inst = f"[{prefix}:{name}:{suffix}]"
        return inst, f"<column-instance column='[{name}]' derivation='{derivation}' name='{inst}' pivot='key' type='{kind}' />"

    def ref(self, name, mode=None):
        return f"[{self.id}].{self.pill(name, mode)[0]}"

    def palette(self):
        status = {"On target": GREY, "Missed target": RED}
        fields = {"2": {"hit": status}, "3": {"hit": status, "hit_late": status, "role": {"Highest peak": RED, "Other sites": GREY}}, "4": {"hit": status},
                  "5": {"status": {"Missed target": RED, "On target": GREEN, "No target": "#666666"}}, "6": {"driver": {"Driver": RED, "Other": GREY}}}.get(self.file[0], {})
        out = "".join(f"<encoding attr='color' field='{self.pill(f)[0]}' type='palette'>" + "".join(f"<map to='{c}'><bucket>&quot;{v}&quot;</bucket></map>" for v, c in m.items()) + "</encoding>" for f, m in fields.items())
        # Tableau ignores a palette unless its pill is also declared in the data source
        return "".join(self.pill(f)[1] for f in fields), f"<style><style-rule element='mark'>{out}</style-rule></style>" if out else ""

    def xml(self):
        fields = "".join(f"<column datatype='{t}' name={quoteattr(c)} ordinal='{i}' />" for i, (c, t) in enumerate(self.types.items()))
        instances, style = self.palette()
        link = f"textscan.ops{self.file[0]}"
        return (f"<datasource caption='{self.file}' inline='true' name='{self.id}' version='18.1'><connection class='federated'><named-connections>"
                f"<named-connection caption='{self.file}' name='{link}'><connection class='textscan' directory='Data' filename='{self.file}.csv' password='' server='' /></named-connection></named-connections>"
                f"<relation connection='{link}' name='{self.file}.csv' table='[{self.file}#csv]' type='table'><columns character-set='UTF-8' header='yes' locale='en_US' separator=','>{fields}</columns></relation></connection>"
                f"<aliases enabled='yes' />{''.join(self.column(c) for c in [*self.types, *CALCS[self.file]])}{instances}"
                f"<extract count='-1' enabled='true' units='records'><connection access_mode='readonly' authentication='auth-none' author-locale='en_US' class='hyper' dbname='Data/Extracts/{self.file}.hyper' "
                f"default-settings='hyper' schema='Extract' sslmode='' tablename='Extract' username='tableau_internal_user'><relation name='Extract' table='[Extract].[Extract]' type='table' /></connection></extract>{style}</datasource>")


def sheet(src, name, rows, cols, mark="Bar", colour=None, text=None, mode=None, only=None, picks=None, shared=(), sort=None, target=None, detail=None, size=None, lowest=None, widths=None):
    """only: fields fixed to one value. picks: preset choices the reader may change. shared: open filters."""
    only, picks = only or {}, picks or {}
    used = list(dict.fromkeys([*rows, *cols, *filter(None, [colour, text, detail]), *only, *picks, *shared]))
    # a calculated field also needs the plain columns it is built from
    base = [c for c in src.types if any(f"[{c}]" in CALCS[src.file][u][1] for u in used if u in CALCS[src.file])]
    columns = "".join(src.column(c) for c in dict.fromkeys([*used, *base]))
    instances = "".join(src.pill(u, mode)[1] for u in used)
    filters = ""
    for field, value in {**only, **picks}.items():
        inst, member = src.pill(field)[0], value if value == "true" else f'"{value}"'
        group = " filter-group='9'" if field in picks else ""
        filters += f"<filter class='categorical' column='[{src.id}].{inst}'{group}><groupfilter function='member' level='{inst}' member={quoteattr(member)} /></filter>"
    for field in shared:
        inst = src.pill(field)[0]
        filters += f"<filter class='categorical' column='[{src.id}].{inst}' filter-group='{5 + list(shared).index(field)}'><groupfilter function='level-members' level='{inst}' /></filter>"
    if lowest:   # keep the N lowest members by a formula that already covers only the last 13 weeks
        field, count = lowest
        inst, part = src.pill(field)[0], lambda c: f"SUM(IF {RECENT} THEN [{c}] END)"
        filters += (f"<filter class='categorical' column='[{src.id}].{inst}'><groupfilter count='{count}' end='top' function='end' units='records'>"
                    f"<groupfilter direction='ASC' expression={quoteattr(part('on_time') + ' / ' + part('due'))} function='order'><groupfilter function='level-members' level='{inst}' /></groupfilter></groupfilter></filter>")
    filtered = [*only, *picks, *shared, *([lowest[0]] if lowest else [])]
    slices = f"<slices>{''.join(f'<column>{src.ref(f)}</column>' for f in filtered)}</slices>" if filtered else ""
    order = f"<sort class='computed' column='{src.ref(sort[0])}' direction='{sort[2]}' using='{src.ref(sort[1])}' />" if sort else ""
    enc = (f"<color column='{src.ref(colour)}' />" if colour else "") + (f"<lod column='{src.ref(detail)}' />" if detail else "") + (f"<text column='{src.ref(text)}' />" if text else "")
    line = ""
    if target is not None:
        axis = src.ref(target[0], mode)
        line = (f"<reference-line axis-column='{axis}' enable-instant-analytics='true' formula='constant' id='refline0' label-type='none' scope='per-table' value='{target[1]}' value-column='{axis}' z-order='1' />")
    style = "" if colour else f"<format attr='mark-color' value='{BLUE}' />"
    style += "<format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='true' />" if text else ""
    font = f"<style-rule element='cell'><format attr='font-size' value='{size}' /><format attr='font-weight' value='bold' /><format attr='text-align' value='center' /></style-rule>" if size else ""
    if mark == "Line" and rows[0] == "otd":   # a line may start above zero; bars never do
        font += f"<style-rule element='axis'><encoding attr='space' class='0' field='{src.ref(rows[0])}' field-type='quantitative' max='1.0' min='0.8' range-type='fixed' scope='rows' type='space' /></style-rule>"
    if mark == "Square":
        font += "<style-rule element='cell'><format attr='font-size' value='8' /></style-rule>"
    if widths:
        font += "<style-rule element='header'>" + "".join(f"<format attr='width' field='{src.ref(f)}' value='{w}' />" for f, w in widths.items()) + "</style-rule>"
    title = f"<layout-options><title><formatted-text><run bold='true' fontsize='{9 if size else 11}'>{name}</run></formatted-text></title></layout-options>"
    join = lambda fs: src.ref(fs[0], mode) if len(fs) == 1 else "(" + " / ".join(src.ref(f, mode) for f in fs) + ")" if fs else ""
    return (f"<worksheet name={quoteattr(name)}>{title}<table><view><datasources><datasource caption='{src.file}' name='{src.id}' /></datasources>"
            f"<datasource-dependencies datasource='{src.id}'>{columns}{instances}</datasource-dependencies>{filters}{order}{slices}<aggregation value='true' /></view>"
            f"<style>{font}</style><panes><pane selection-relaxation-option='selection-relaxation-allow'><view><breakdown value='auto' /></view><mark class='{mark}' />"
            f"{f'<encodings>{enc}</encodings>' if enc else ''}{line}<style><style-rule element='mark'>{style}</style-rule></style></pane></panes>"
            f"<rows>{join(rows)}</rows><cols>{join(cols)}</cols></table></worksheet>")


def dashboard(name, zones, filters=()):
    """zones: (sheet, x, y, w, h) in percent of the area below the title."""
    body, n = "", 3
    for title, x, y, w, h in zones:
        n += 1
        body += f"<zone h='{int(h * 920)}' id='{n}' name={quoteattr(title)} w='{int(w * 1000)}' x='{int(x * 1000)}' y='{int(8000 + y * 920)}' />"
    for i, (owner, src, field, mode) in enumerate(filters):
        n += 1
        body += f"<zone h='7500' id='{n}' mode='{mode}' name={quoteattr(owner)} param='{src.ref(field)}' type-v2='filter' w='17000' x='{82000 - i * 18000}' y='300' />"
    title = f"<zone h='8000' id='3' type-v2='text' w='62000' x='0' y='0'><formatted-text><run bold='true' fontcolor='{INK}' fontsize='16'>{name}  |  simulated data</run></formatted-text></zone>"
    return (f"<dashboard name={quoteattr(name)}><style /><size maxheight='760' maxwidth='1300' minheight='760' minwidth='1300' /><zones>"
            f"<zone h='100000' id='2' type-v2='layout-basic' w='100000' x='0' y='0'>{title}{body}</zone></zones></dashboard>")


def build(first: int = 0) -> str:
    """first: which dashboard is open when the workbook starts."""
    s = {f[0]: Source(f) for f in CALCS}
    t = {k: v["target"] for k, v in settings()["targets"].items()}
    otd, late = ("otd", t["on_time_delivery_rate"]), ("late", t["late_dispatch_rate"])
    week = pd.read_csv(TABLEAU / "5_weekly_business_review.csv")["week_label"].max()
    sheets, boards = [], []

    def add(*args, **kw):
        sheets.append((args[1], sheet(*args, **kw)))
        return args[1]

    e = s["1"]
    tiles = [add(e, CALCS[e.file][k][0], [], [], "Text", text=k, size=20) for k in ("t_rev", "t_ord", "t_otd", "t_can", "t_ret", "t_back")]
    trends = [add(e, n, [m], ["week_start"], "Line", mode="line", target=g) for n, m, g in (("Revenue by week", "revenue", None), ("On-time rate by week", "otd", otd),
              ("Cancellation rate by week", "cancel", ("cancel", t["cancellation_rate"])), ("Backlog by week", "backlog_orders", ("backlog_orders", t["backlog_orders"])))]
    boards.append(("Executive KPI Dashboard", [(n, i * 16.6, 0, 16.6, 18) for i, n in enumerate(tiles)] + [(n, 50 * (i % 2), 18 + 41 * (i // 2), 50, 41) for i, n in enumerate(trends)], []))

    r, grid = s["2"], [(0, 0), (50, 0), (0, 50), (50, 50)]
    four = lambda names: [(n, x, y, 50, 50) for n, (x, y) in zip(names, grid)]
    names = [add(r, "Revenue by region", ["region"], ["revenue"], text="revenue", sort=("region", "revenue", "DESC"), shared=("category",)),
             add(r, "On-time rate by region", ["region"], ["otd"], text="otd", colour="hit", sort=("region", "otd", "ASC"), target=otd, shared=("category",)),
             add(r, "Region on-time by week, last 13 weeks (lighter = lower)", ["region"], ["wk"], "Square", widths={"region": 80}, colour="otd0", text="otd0", only={"recent": "true"}, shared=("category",)),
             add(r, "Revenue by category", ["category"], ["revenue"], text="revenue", sort=("category", "revenue", "DESC"), shared=("category",))]
    boards.append(("Regional Performance", four(names), [(names[0], r, "category", "checkdropdown")]))

    w = s["3"]
    names = [add(w, "Late dispatch rate by warehouse", ["warehouse_name"], ["late"], text="late", colour="hit_late", sort=("warehouse_name", "late", "DESC"), target=late, shared=("warehouse_name",)),
             add(w, "On-time rate by warehouse", ["warehouse_name"], ["otd"], text="otd", colour="hit", sort=("warehouse_name", "otd", "ASC"), target=otd, shared=("warehouse_name",)),
             add(w, "Backlog by warehouse (red = highest peak)", ["backlog_orders"], ["week_start"], "Line", colour="role", detail="warehouse_name", text="peak", mode="line", shared=("warehouse_name",)),
             add(w, "Warehouse on-time by week, last 13 weeks (lighter = lower)", ["warehouse_name"], ["wk"], "Square", widths={"warehouse_name": 120}, colour="otd0", text="otd0", only={"recent": "true"}, shared=("warehouse_name",))]
    boards.append(("Warehouse Performance", four(names), [(names[0], w, "warehouse_name", "checkdropdown")]))

    p = s["4"]
    names = [add(p, "On-time rate by partner", ["partner_name"], ["otd"], text="otd", colour="hit", sort=("partner_name", "otd", "ASC"), target=otd, shared=("region",)),
             add(p, "Shipments due by partner", ["partner_name"], ["due"], text="due", sort=("partner_name", "due", "DESC"), shared=("region",)),
             add(p, "Partner on-time by week, last 13 weeks (lighter = lower)", ["partner_name"], ["wk"], "Square", widths={"partner_name": 140}, colour="otd0", text="otd0", only={"recent": "true"}, shared=("region",)),
             add(p, "10 lowest on-time lanes, last 13 weeks, all regions", ["lane"], ["otd"], text="otd", colour="hit", sort=("lane", "otd", "ASC"), target=otd, only={"recent": "true"}, lowest=("lane", 10), widths={"lane": 190})]
    boards.append(("Delivery Partner Performance", four(names), [(names[0], p, "region", "checkdropdown")]))

    b = s["5"]
    card = add(b, "KPI scorecard", ["kpi", "this_week_text", "last_week_text", "target_text", "trend"], [], "Text", colour="status", text="status",
               widths={"kpi": 210, "this_week_text": 130, "last_week_text": 130, "target_text": 110, "trend": 110}, picks={"week_label": week})
    boards.append(("Weekly Business Review", [(card, 0, 0, 100, 58), (trends[0], 0, 58, 50, 42), (trends[1], 50, 58, 50, 42)], [(card, b, "week_label", "dropdown")]))

    c = s["6"]
    picks = {"investigation": "On-time delivery rate dropped", "dimension": "main segments"}
    share = add(c, "Share of the change, largest 8 segments (red = isolated driver)", ["segment"], ["share_of_change"], colour="driver", text="share_of_change", sort=("segment", "share_of_change", "DESC"), picks=picks, only={"top": "true"}, widths={"segment": 210})
    before = add(c, "Baseline value by segment", ["segment"], ["baseline_value"], text="baseline_text", picks=picks, only={"top": "true"}, widths={"segment": 210})
    after = add(c, "Focus period value by segment", ["segment"], ["focus_value"], text="focus_text", picks=picks, only={"top": "true"}, widths={"segment": 210})
    boards.append(("Root Cause Analysis", [(share, 0, 0, 100, 52), (before, 0, 52, 50, 48), (after, 50, 52, 50, 48)], [(share, c, "dimension", "dropdown"), (share, c, "investigation", "dropdown")]))

    windows = "".join(f"<window class='dashboard' {'maximized=' + chr(39) + 'true' + chr(39) if i == first else ''} name={quoteattr(n)}><viewpoints>{''.join(f'<viewpoint name={quoteattr(z[0])}><zoom type={chr(39)}entire-view{chr(39)} /></viewpoint>' for z in zs)}</viewpoints><active id='-1' /></window>" for i, (n, zs, _) in enumerate(boards))
    windows += "".join(f"<window class='worksheet' hidden='true' name={quoteattr(n)}><cards /></window>" for n, _ in sheets)
    return ("<?xml version='1.0' encoding='utf-8' ?>\n<workbook original-version='18.1' source-build='2025.1.0 (20251.25.0319.0000)' source-platform='win' version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'>"
            f"<datasources>{''.join(x.xml() for x in s.values())}</datasources><worksheets>{''.join(x for _, x in sheets)}</worksheets>"
            f"<dashboards>{''.join(dashboard(*x) for x in boards)}</dashboards><windows>{windows}</windows></workbook>")


def write_extracts(folder: Path) -> None:
    """Tableau Public only accepts extracts, so each CSV is converted to a .hyper file."""
    kinds = {"date": SqlType.date(), "boolean": SqlType.bool(), "integer": SqlType.big_int(), "real": SqlType.double(), "string": SqlType.text()}
    casts = {"date": lambda v: pd.Timestamp(v).date(), "boolean": bool, "integer": int, "real": float, "string": str}
    # The library writes its log to the working directory unless told otherwise
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_config": ""}) as hyper:
        for file in CALCS:
            types = Source(file).types
            frame = pd.read_csv(TABLEAU / f"{file}.csv", keep_default_na=False, na_values=[""])
            table = TableDefinition(TableName("Extract", "Extract"), [TableDefinition.Column(c, kinds[t], Nullability.NULLABLE) for c, t in types.items()])
            rows = [[None if pd.isna(v) else casts[t](v) for v, t in zip(row, types.values())] for row in frame.itertuples(index=False, name=None)]
            with Connection(hyper.endpoint, str(folder / f"{file}.hyper"), CreateMode.CREATE_AND_REPLACE) as con:
                con.catalog.create_schema("Extract")
                con.catalog.create_table(table)
                with Inserter(con, table) as inserter:
                    inserter.add_rows(rows)
                    inserter.execute()
                count = con.execute_scalar_query('SELECT count(*) FROM "Extract"."Extract"')
                if count != len(frame):
                    raise RuntimeError(f"{file}: {count} rows in the extract, {len(frame)} in the CSV")


def write(out: Path = OUT, first: int = 0):
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        write_extracts(Path(temp))
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("operations_dashboards.twb", build(first))
            for file in CALCS:
                z.write(TABLEAU / f"{file}.csv", f"Data/{file}.csv")
                z.write(Path(temp) / f"{file}.hyper", f"Data/Extracts/{file}.hyper")
    log.info("wrote %s", out.name)
