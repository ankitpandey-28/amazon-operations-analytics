"""Weekly Business Review content: what happened, why, and what to do next.

Text comes from rules applied to calculated numbers. The same week always gives the same report.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.analytics.decomposition import two_proportion_z
from src.common.config import settings, week_label
from src.kpi.definitions import BY_KEY, RATES, format_value
from src.kpi.engine import FLOW, add_rates, weekly_by, weekly_kpis

SCORECARD = ["orders", "revenue", "aov", "cancellation_rate", "return_rate", "on_time_delivery_rate", "delayed_shipment_pct",
             "avg_delivery_days", "late_dispatch_rate", "backlog_orders"]
SEGMENT_COLUMNS = {
    "region": ["orders", "revenue", "cancellation_rate", "on_time_delivery_rate", "avg_delivery_days", "backlog_orders"],
    "warehouse_name": ["orders", "dispatched", "late_dispatch_rate", "on_time_delivery_rate", "cancellation_rate", "backlog_orders"],
    "partner_name": ["due", "delivered", "on_time_delivery_rate", "delayed_shipment_pct", "avg_transit_days"],
}
# where to look first when a KPI is off target, and who acts
PLAYBOOK = {
    "on_time_delivery_rate": (["region", "partner_name"], "Transportation manager",
                              "Raise {driver} with the carrier, agree a recovery date, and shift volume to the best partner in the region until it recovers."),
    "late_dispatch_rate": (["warehouse_name"], "Warehouse operations manager", "Review pick and pack staffing at {driver} and add a shift until late dispatch is back under target."),
    "cancellation_rate": (["warehouse_name", "category"], "Inventory manager", "Check stock and cancellation reasons for {driver}, and re-route orders if stock is short."),
    "return_rate": (["category"], "Category manager", "Review return reasons for {driver} and check the items with the most returns."),
    "backlog_orders": (["warehouse_name"], "Warehouse operations manager", "Clear orders older than 1 day at {driver} first, and use overflow capacity at a nearby site."),
}
# On-time misses that were already late when they left the building are not the carrier's to fix
DISPATCH_ACTION = ("Warehouse operations manager", "Fix dispatch at {driver} first: most missed deliveries left the warehouse late, so changing carrier would not help.")
DRIVER_MIN = 20  # smallest weekly segment worth naming


@dataclass
class Context:
    """Everything that is the same for all weeks, calculated once."""
    weekly: pd.DataFrame
    segments: dict[str, pd.DataFrame]
    drivers: dict[str, pd.DataFrame]


def build_context(fact: pd.DataFrame) -> Context:
    return Context(weekly_kpis(fact), {d: weekly_by(fact, [d]) for d in SEGMENT_COLUMNS},
                   {**{k: weekly_by(fact, dims) for k, (dims, *_) in PLAYBOOK.items()}, "on_time_by_site": weekly_by(fact, ["warehouse_name"])})


def _event(week) -> str | None:
    end = week + pd.Timedelta(days=6)
    return next((e["name"] for e in settings()["business_calendar"] if pd.Timestamp(e["start"]) <= end and pd.Timestamp(e["end"]) >= week), None)


def _change_text(key, diff, pct) -> str:
    if pd.isna(diff):
        return "n/a"
    return f"{diff * 100:+.1f} pp" if BY_KEY[key].fmt == "pct" else f"{pct:+.1%}"


def scorecard(ctx: Context, week) -> pd.DataFrame:
    lag = pd.Timedelta(weeks=settings()["sla"]["return_lag_weeks"])
    table, rows = ctx.weekly.set_index("week_start"), []
    for key in SCORECARD:
        kpi, at = BY_KEY[key], week - lag if key == "return_rate" else week
        now, prev = table.loc[at], table.loc[at - pd.Timedelta(weeks=1)]
        diff = now[key] - prev[key]
        pct = diff / prev[key] if prev[key] else float("nan")
        if key in RATES and kpi.fmt == "pct":
            num, den = RATES[key]
            clear = two_proportion_z(prev[num], prev[den], now[num], now[den])[1] < .05
        else:
            clear = abs(pct) >= .05
        good = (diff > 0) == (kpi.better == "higher")
        target = settings()["targets"].get(key, {}).get("target")
        met = None if target is None else (now[key] >= target if kpi.better == "higher" else now[key] <= target)
        rows.append({"key": key, "kpi": kpi.name, "this_week": now[key], "last_week": prev[key], "change": diff, "change_pct": pct,
                     "change_text": _change_text(key, diff, pct), "trend": "Stable" if not clear else "Improving" if good else "Declining",
                     "target": target, "status": "No target" if met is None else "On target" if met else "Missed target",
                     "week_measured": week_label(at)})
    return pd.DataFrame(rows)


def segment_table(ctx: Context, dim: str, week) -> pd.DataFrame:
    frame, cols = ctx.segments[dim], SEGMENT_COLUMNS[dim]
    now = frame[frame["week_start"] == week].set_index(dim)[cols]
    prev = frame[frame["week_start"] == week - pd.Timedelta(weeks=1)].set_index(dim)[cols]
    focus = "revenue" if dim == "region" else "on_time_delivery_rate"
    now[f"{focus}_change"] = now[focus] / prev[focus] - 1 if focus == "revenue" else now[focus] - prev[focus]
    return now.sort_values("on_time_delivery_rate").reset_index()


def find_driver(ctx: Context, key: str, week) -> dict | None:
    """Segment with the most failures above what the target allows, and whether it is new or ongoing."""
    dims, frame = PLAYBOOK[key][0], ctx.drivers[key]
    at_dispatch = False
    if key == "on_time_delivery_rate":
        total = ctx.weekly.set_index("week_start").loc[week]
        at_dispatch = total["missed_late_dispatch"] > .5 * (total["due"] - total["on_time"])
        if at_dispatch:
            dims, frame = ["warehouse_name"], ctx.drivers["on_time_by_site"]
    now = frame[frame["week_start"] == week]
    before = frame[(frame["week_start"] < week) & (frame["week_start"] >= week - pd.Timedelta(weeks=8))]
    past = add_rates(before.groupby(dims, observed=True)[FLOW].sum().reset_index()).assign(
        backlog_orders=before.groupby(dims, observed=True)["backlog_orders"].median().to_numpy()).set_index(dims)
    name = lambda r: " / ".join(str(r[d]) for d in dims)
    lookup = lambda r: past.loc[tuple(r[d] for d in dims) if len(dims) > 1 else r[dims[0]]]
    if key == "backlog_orders":
        rows = [(r["backlog_orders"] - lookup(r)["backlog_orders"], r) for _, r in now.iterrows()]
        excess, row = max(rows, key=lambda t: t[0])
        return {"name": name(row), "excess": excess, "now": row["backlog_orders"], "past": lookup(row)["backlog_orders"], "ongoing": False} if excess > 0 else None
    num, den = RATES[key]
    target = settings()["targets"][key]["target"]
    now = now[now[den] >= DRIVER_MIN]
    failures = now[den] * target - now[num] if BY_KEY[key].better == "higher" else now[num] - now[den] * target
    if now.empty or failures.max() <= 0:
        return None
    row = now.loc[failures.idxmax()]
    past_rate = lookup(row)[key] if (tuple(row[d] for d in dims) if len(dims) > 1 else row[dims[0]]) in past.index else float("nan")
    past_row = lookup(row) if past_rate == past_rate else None
    changed = past_row is not None and two_proportion_z(past_row[num], past_row[den], row[num], row[den])[1] < .05
    return {"name": name(row), "excess": failures.max(), "now": row[key], "past": past_rate, "ongoing": not changed, "at_dispatch": at_dispatch}


def issues(ctx: Context, card: pd.DataFrame, week) -> pd.DataFrame:
    rows, lag = [], pd.Timedelta(weeks=settings()["sla"]["return_lag_weeks"])
    for r in card.itertuples():
        if r.key not in PLAYBOOK or (r.status != "Missed target" and r.trend != "Declining"):
            continue
        if r.key == "backlog_orders" and r.status != "Missed target":
            continue
        severity = "High" if r.status == "Missed target" and r.trend == "Declining" else "Medium" if r.status == "Missed target" else "Watch"
        driver = find_driver(ctx, r.key, week - lag if r.key == "return_rate" else week)
        text = f"{r.kpi} is {format_value(r.key, r.this_week)} against a target of {format_value(r.key, r.target)} (last week {format_value(r.key, r.last_week)})."
        action, owner = "Keep watching. No single segment stands out.", PLAYBOOK[r.key][1]
        if driver:
            kind = "in line with recent weeks" if driver["ongoing"] else "a clear change from recent weeks"
            tail = f" Largest contributor: {driver['name']} at {format_value(r.key, driver['now'])}, against {format_value(r.key, driver['past'])} over the previous 8 weeks"
            text += tail + (f" ({kind})." if r.key != "backlog_orders" else ".")
            owner, template = DISPATCH_ACTION if driver.get("at_dispatch") else PLAYBOOK[r.key][1:]
            action = template.format(driver=driver["name"])
        event = _event(week)
        if event and r.key in ("backlog_orders", "late_dispatch_rate", "on_time_delivery_rate"):
            text += f" The {event} was running this week."
        rows.append({"severity": severity, "kpi": r.kpi, "issue": text, "action": action, "owner": owner, "due": f"{week + pd.Timedelta(days=14):%d %b %Y}"})
    revenue = card.set_index("key").loc["revenue"]
    if revenue["change_pct"] <= -.10:
        event = _event(week - pd.Timedelta(weeks=1))
        ended = event and not _event(week)
        rows.append({"severity": "Watch" if ended else "Medium", "kpi": "Total Revenue",
                     "issue": f"Revenue fell {revenue['change_pct']:.1%} against last week." + (f" The {event} ended last week, so a fall was expected." if ended else " No sale event explains it."),
                     "action": "Compare with the weeks before the sale event rather than the peak." if ended else "Split the fall by region and category to find the source.",
                     "owner": "Business analyst", "due": f"{week + pd.Timedelta(days=14):%d %b %Y}"})
    order = {"High": 0, "Medium": 1, "Watch": 2}
    columns = ["severity", "kpi", "issue", "action", "owner", "due"]
    return pd.DataFrame(rows, columns=columns).sort_values("severity", key=lambda s: s.map(order), kind="stable").reset_index(drop=True)


def executive_summary(card, found, regions, week) -> list[str]:
    c = card.set_index("key")
    with_target = card[card["target"].notna()]
    met = int((with_target["status"] == "On target").sum())
    event = _event(week)
    lines = [f"{c.loc['orders', 'this_week']:,.0f} orders ({c.loc['orders', 'change_text']} on last week) brought in {format_value('revenue', c.loc['revenue', 'this_week'])} "
             f"of revenue ({c.loc['revenue', 'change_text']})." + (f" The {event} was running." if event else ""),
             f"{met} of {len(with_target)} KPIs with a target were met."]
    missed = with_target.loc[with_target["status"] == "Missed target", "kpi"].tolist()
    if missed:
        lines.append("Missed: " + ", ".join(missed) + ".")
    lines.append(f"On-time delivery was {c.loc['on_time_delivery_rate', 'this_week']:.1%} ({c.loc['on_time_delivery_rate', 'change_text']}). "
                 f"The lowest region was {regions.iloc[0]['region']} at {regions.iloc[0]['on_time_delivery_rate']:.1%}.")
    top = found[found["severity"].isin(["High", "Medium"])]
    lines.append(f"Main action: {top.iloc[0]['action']}" if len(top) else "No KPI needs escalation this week.")
    return lines


def build(ctx: Context, week) -> dict:
    week = pd.Timestamp(week)
    card = scorecard(ctx, week)
    segments = {d: segment_table(ctx, d, week) for d in SEGMENT_COLUMNS}
    found = issues(ctx, card, week)
    history = ctx.weekly[(ctx.weekly["week_start"] <= week) & (ctx.weekly["week_start"] > week - pd.Timedelta(weeks=13))].reset_index(drop=True)
    return {"week": week, "label": week_label(week), "period": f"{week:%d %b} to {week + pd.Timedelta(days=6):%d %b %Y}", "scorecard": card,
            "segments": segments, "issues": found, "summary": executive_summary(card, found, segments["region"], week), "history": history}
