"""Central KPI calculation. Every report, export and investigation gets its numbers from here.

Idea: first add up *components* (numerators and denominators) for any grouping, then divide.
Averaging weekly percentages would give small weeks too much weight; summing components does not.
"""
from __future__ import annotations

import pandas as pd

from src.common.config import extract_date, reporting_weeks, settings, week_start
from src.kpi.definitions import RATES

FLOW = ["orders", "net_orders", "cancelled", "revenue", "due", "on_time", "missed_late_dispatch", "delivered", "late_delivered", "delivery_days",
        "transit_days", "delivered_mature", "returned", "dispatched", "late_dispatch", "processing_days"]


def build_fact(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per order with everything needed for any KPI."""
    fact = (data["orders"]
            .merge(data["products"][["product_id", "category", "subcategory"]], on="product_id", how="left", validate="m:1")
            .merge(data["warehouses"][["warehouse_id", "warehouse_name"]], on="warehouse_id", how="left", validate="m:1")
            .merge(data["shipments"].drop(columns="warehouse_id"), on="order_id", how="left", validate="1:1")
            .merge(data["delivery_partners"][["partner_id", "partner_name"]], on="partner_id", how="left", validate="m:1"))
    window = pd.Timedelta(days=settings()["sla"]["return_window_days"])
    cutoff = extract_date()
    shipped, delivered = fact["ship_date"].notna(), fact["delivery_date"].notna()
    fact["order_week"], fact["due_week"] = week_start(fact["order_date"]), week_start(fact["promised_date"])
    fact["ship_week"], fact["delivery_week"] = week_start(fact["ship_date"]), week_start(fact["delivery_date"])
    # one flag or amount per component
    fact["orders"] = 1
    fact["cancelled"] = fact["is_cancelled"]
    fact["net_orders"] = 1 - fact["is_cancelled"]
    fact["revenue"] = fact["net_amount"] * fact["net_orders"]
    fact["due"] = fact["promised_date"].notna().astype(int)
    fact["on_time"] = (delivered & (fact["delivery_date"] <= fact["promised_date"])).astype(int)
    fact["delivered"] = delivered.astype(int)
    fact["late_delivered"] = (delivered & (fact["delivery_date"] > fact["promised_date"])).astype(int)
    fact["delivery_days"] = (fact["delivery_date"] - fact["order_date"]).dt.days
    fact["transit_days"] = (fact["delivery_date"] - fact["ship_date"]).dt.days
    # A whole delivery week is "mature" only when its Sunday + return window is behind us
    mature = delivered & (fact["delivery_week"] + pd.Timedelta(days=6) + window <= cutoff)
    fact["delivered_mature"] = mature.astype(int)
    fact["returned"] = (mature & (fact["is_returned"] == 1)).astype(int)
    fact["dispatched"] = shipped.astype(int)
    fact["processing_days"] = (fact["ship_date"] - fact["order_date"]).dt.days
    fact["late_dispatch"] = (fact["processing_days"] > settings()["sla"]["dispatch_days"]).astype(int)
    # Missed promises where the parcel had already left late (or had not left): the warehouse's share of the problem
    missed = (fact["due"] == 1) & (fact["on_time"] == 0)
    fact["missed_late_dispatch"] = (missed & ((fact["late_dispatch"] == 1) | ~shipped)).astype(int)
    return fact


WEEK_BASIS = {
    "order_week": ["orders", "net_orders", "cancelled", "revenue"],
    "due_week": ["due", "on_time", "missed_late_dispatch"],
    "delivery_week": ["delivered", "late_delivered", "delivery_days", "transit_days", "delivered_mature", "returned"],
    "ship_week": ["dispatched", "late_dispatch", "processing_days"],
}
BASIS_OF = {c: basis for basis, cols in WEEK_BASIS.items() for c in cols}


def backlog_mask(fact: pd.DataFrame, week: pd.Timestamp) -> pd.Series:
    """Orders open and undispatched at the close of the Sunday that ends `week`."""
    close = week + pd.Timedelta(days=6)
    return ((fact["order_date"] <= close) & ~(fact["cancel_date"] <= close) & ~(fact["ship_date"] <= close))


def components(fact: pd.DataFrame, by: list[str] | None = None) -> pd.DataFrame:
    """Weekly components for every reporting week, optionally split by dimensions."""
    by, weeks = by or [], reporting_weeks()
    parts = []
    for basis, cols in WEEK_BASIS.items():
        part = fact[fact[basis].isin(weeks)].groupby([basis, *by], observed=True)[cols].sum()
        parts.append(part.rename_axis(index={basis: "week_start"}))
    if by:
        backlog = pd.concat({w: fact[backlog_mask(fact, w)].groupby(by, observed=True).size() for w in weeks}, names=["week_start"])
    else:
        backlog = pd.Series({w: int(backlog_mask(fact, w).sum()) for w in weeks}).rename_axis("week_start")
    out = pd.concat([*parts, backlog.rename("backlog_orders")], axis=1)
    return out.fillna(0).sort_index().reset_index()


def add_rates(frame: pd.DataFrame) -> pd.DataFrame:
    """Divide components into rates. A zero denominator gives a blank, never 0% or infinity."""
    frame = frame.copy()
    for key, (num, den) in RATES.items():
        frame[key] = frame[num] / frame[den].where(frame[den] > 0)
    return frame


def weekly_kpis(fact: pd.DataFrame) -> pd.DataFrame:
    weekly = add_rates(components(fact))
    weekly["orders_wow"] = weekly["orders"].pct_change()
    weekly["revenue_wow"] = weekly["revenue"].pct_change()
    # The WBR shows the newest cohort whose return window has closed
    weekly["return_rate_reported"] = weekly["return_rate"].shift(settings()["sla"]["return_lag_weeks"])
    return weekly


def weekly_by(fact: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    return add_rates(components(fact, by))


def pooled(fact: pd.DataFrame, weeks, by: list[str]) -> pd.DataFrame:
    """KPIs over several weeks as one period. Backlog becomes the average week-end level."""
    comp = components(fact, by)
    comp = comp[comp["week_start"].isin(pd.DatetimeIndex(weeks))]
    out = comp.groupby(by, observed=True)[FLOW].sum()
    out["backlog_orders"] = comp.groupby(by, observed=True)["backlog_orders"].sum() / len(pd.DatetimeIndex(weeks))
    return add_rates(out.reset_index())


def monthly_kpis(fact: pd.DataFrame) -> pd.DataFrame:
    """Calendar-month view of order-based KPIs for complete months only."""
    month = fact["order_date"].dt.to_period("M")
    out = fact.groupby(month)[["orders", "net_orders", "cancelled", "revenue"]].sum()
    due = fact.groupby(fact["promised_date"].dt.to_period("M"))[["due", "on_time"]].sum()
    out = out.join(due)
    out = out[out.index.to_timestamp("M") <= extract_date()]
    out["aov"], out["cancellation_rate"] = out["revenue"] / out["net_orders"], out["cancelled"] / out["orders"]
    out["on_time_delivery_rate"] = out["on_time"] / out["due"]
    out["orders_mom"], out["revenue_mom"] = out["orders"].pct_change(), out["revenue"].pct_change()
    return out.rename_axis("month").reset_index().assign(month=lambda d: d["month"].astype(str))
