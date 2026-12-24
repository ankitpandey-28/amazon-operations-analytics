"""Six Tableau-ready CSV files. They hold numerators and denominators so Tableau can aggregate rates correctly."""
from __future__ import annotations

import pandas as pd

from src.common.config import TABLEAU, get_logger, settings, week_label
from src.kpi.definitions import KPIS, format_value
from src.kpi.engine import components

log = get_logger("tableau")
REGION_POINTS = {"North": (28.61, 77.21), "South": (12.97, 77.59), "East": (22.57, 88.36), "West": (19.08, 72.88), "Central": (21.15, 79.09)}


def _base(fact, by):
    frame = components(fact, by)
    frame.insert(1, "week_label", frame["week_start"].map(week_label))
    return frame


def build(fact, weekly, packs, investigations) -> dict[str, pd.DataFrame]:
    targets = {f"target_{k}": v["target"] for k, v in settings()["targets"].items()}
    events = settings()["business_calendar"]
    event = lambda w: next((e["name"] for e in events if pd.Timestamp(e["start"]) <= w + pd.Timedelta(days=6) and pd.Timestamp(e["end"]) >= w), "None")
    executive = _base(fact, []).assign(**targets)
    executive["sale_event"] = executive["week_start"].map(event)
    region = _base(fact, ["region", "category"])
    region["latitude"], region["longitude"] = (region["region"].map({k: v[i] for k, v in REGION_POINTS.items()}) for i in (0, 1))
    warehouse = _base(fact, ["warehouse_name"]).assign(target_late_dispatch_rate=targets["target_late_dispatch_rate"])
    partner = _base(fact, ["partner_name", "region"]).drop(columns=["orders", "net_orders", "cancelled", "revenue", "backlog_orders"]).assign(target_on_time=targets["target_on_time_delivery_rate"])
    wbr = pd.concat([p["scorecard"].drop(columns=["key", "change_text"]).assign(week_start=p["week"], week_label=p["label"]) for p in packs], ignore_index=True)
    # ready-made text, because one Tableau number format cannot suit counts, money, days and percentages
    key = {k.name: k.key for k in KPIS}
    for column in ("this_week", "last_week", "target"):
        wbr[f"{column}_text"] = [format_value(key[k], v) if pd.notna(v) else "-" for k, v in zip(wbr["kpi"], wbr[column])]
    rows = []
    for i in investigations:
        # "main segments" is the level at which the driver was isolated; every investigation has it
        main = "by_cell" if "by_cell" in i.tables else "by_warehouse_name"
        views = {**{k: v for k, v in i.tables.items() if k != "by_cell"}, "main segments": i.tables[main]}
        for name, table in views.items():
            if "contribution" not in table:
                continue
            is_rate = "base_rate" in table
            rows.append(pd.DataFrame({
                "investigation": i.title, "kpi": i.kpi, "dimension": name.replace("by_", "").replace("_name", ""), "segment": table.iloc[:, 0],
                "baseline_period": f"{i.base[0]:%Y-%m-%d} to {i.base[-1] + pd.Timedelta(days=6):%Y-%m-%d}", "focus_period": f"{i.focus[0]:%Y-%m-%d} to {i.focus[-1] + pd.Timedelta(days=6):%Y-%m-%d}",
                "baseline_value": table["base_rate" if is_rate else "base_value"], "focus_value": table["focus_rate" if is_rate else "focus_value"],
                "contribution": table["contribution"], "share_of_change": table["share_of_change"], "value_type": "rate" if is_rate else "total per week",
                "is_driver": table.iloc[:, 0].isin(i.hot),
                "rank": table["share_of_change"].rank(ascending=False, method="first").astype(int)}).assign(**{
                    f"{c}_text": (lambda d, c=c: d[f"{c}_value"].map("{:.1%}".format if is_rate else "{:,.0f}".format)) for c in ("baseline", "focus")}))
    return {"1_executive_kpi": executive, "2_regional_performance": region, "3_warehouse_performance": warehouse, "4_delivery_partner": partner,
            "5_weekly_business_review": wbr, "6_root_cause_analysis": pd.concat(rows, ignore_index=True)}


def write(exports) -> None:
    TABLEAU.mkdir(parents=True, exist_ok=True)
    for name, frame in exports.items():
        frame.to_csv(TABLEAU / f"{name}.csv", index=False, date_format="%Y-%m-%d")
    log.info("wrote %d Tableau files", len(exports))
