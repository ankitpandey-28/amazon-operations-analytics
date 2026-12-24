"""KPI registry: the single written source for names, formulas and formats."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Kpi:
    key: str
    name: str
    fmt: str            # int | money | pct | days
    better: str         # higher | lower | neutral
    definition: str
    numerator: str
    denominator: str
    exclusions: str
    period: str
    source: str
    importance: str
    interpretation: str
    num: str | None = None   # component columns in kpi_engine, for rates
    den: str | None = None


KPIS = [
    Kpi("orders", "Total Orders", "int", "higher", "All orders placed by customers.", "Count of distinct order_id", "None (count)",
        "Quarantined records", "Week of order_date", "orders", "Shows demand and the workload coming to warehouses.",
        "Read it with cancellations: orders can rise while fulfilled orders do not."),
    Kpi("revenue", "Total Revenue", "money", "higher", "Net booked value of orders that were not cancelled, after discount and before refunds.",
        "Sum of net_amount where is_cancelled = 0", "None (sum)", "Cancelled orders. Returned orders stay in, and returned value is tracked separately.",
        "Week of order_date", "orders", "The headline commercial result.", "Split every change into order volume and average order value."),
    Kpi("aov", "Average Order Value", "money", "higher", "Average net value of an order that was not cancelled.", "Total Revenue", "Orders not cancelled",
        "Cancelled orders, in both parts", "Week of order_date", "orders", "Separates 'fewer orders' from 'smaller orders'.",
        "Sensitive to category mix: fewer Electronics orders lowers it with no price change.", "revenue", "net_orders"),
    Kpi("cancellation_rate", "Order Cancellation Rate", "pct", "lower", "Share of placed orders that were cancelled.", "Orders cancelled", "All orders placed",
        "None", "Week of order_date (cohort)", "orders", "Lost sales, and often a sign of stock or promise problems.",
        "Always read next to cancel_reason. The extract is taken 3 days after week end so late cancellations are counted.", "cancelled", "orders"),
    Kpi("return_rate", "Return Rate", "pct", "lower", "Share of delivered orders that were sent back.", "Delivered orders later returned", "Orders delivered",
        "Undelivered and cancelled orders. Blank until the 10-day return window has closed.", "Week of delivery_date (cohort). The WBR shows the cohort from 2 weeks earlier.",
        "orders, shipments", "Direct cost and a product quality signal.", "A low value for a recent week can just mean returns have not arrived yet, which is why the lag exists.",
        "returned", "delivered_mature"),
    Kpi("on_time_delivery_rate", "On-Time Delivery Rate", "pct", "higher", "Share of shipments due in the week that arrived on or before the promised date.",
        "Shipments with delivery_date <= promised_date", "All shipments with promised_date in the week", "Cancelled orders. Undelivered shipments past their promise count as misses.",
        "Week of promised_date", "shipments", "The main customer promise.", "Counting only delivered parcels would hide the worst cases, so overdue ones stay in the denominator.", "on_time", "due"),
    Kpi("delayed_shipment_pct", "Delayed Shipment Percentage", "pct", "lower", "Of parcels actually delivered in the week, the share that arrived late.",
        "Deliveries with delivery_date > promised_date", "All deliveries made in the week", "Shipments not yet delivered", "Week of delivery_date", "shipments",
        "Shows what customers experienced at the door this week.", "Not simply 1 minus on-time rate: the population and week basis differ. It rises while a late backlog is being cleared.",
        "late_delivered", "delivered"),
    Kpi("avg_delivery_days", "Average Delivery Time", "days", "lower", "Average calendar days from order to delivery.", "Sum of (delivery_date - order_date)", "Orders delivered in the week",
        "Undelivered orders", "Week of delivery_date", "orders, shipments", "Speed of the whole chain.", "An average hides the tail, so read it with on-time rate.", "delivery_days", "delivered"),
    Kpi("late_dispatch_rate", "Late Dispatch Rate", "pct", "lower", "Share of dispatched orders that left the warehouse more than 1 day after ordering.",
        "Dispatches with ship_date - order_date > 1 day", "All dispatches in the week", "Orders still unshipped (see backlog)", "Week of ship_date", "orders, shipments",
        "Isolates the warehouse's part of a delay from the carrier's part.", "Late dispatch high and transit normal points to the warehouse. The reverse points to the carrier.", "late_dispatch", "dispatched"),
    Kpi("avg_transit_days", "Average Transit Time", "days", "lower", "Average days from dispatch to delivery.", "Sum of (delivery_date - ship_date)", "Orders delivered in the week",
        "Undelivered orders", "Week of delivery_date", "shipments", "Isolates the carrier's part of delivery time.", "Compare carriers within the same region because lanes differ.", "transit_days", "delivered"),
    Kpi("backlog_orders", "Backlog Orders", "int", "lower", "Orders placed, not cancelled and not dispatched at the end of the week.", "Count at Sunday close", "None (point-in-time count)",
        "Orders cancelled or dispatched by Sunday close", "Snapshot at week end. Never add weeks together.", "orders, shipments", "Early warning: today's backlog is next week's late delivery.",
        "Some backlog is normal (weekend orders). Look at orders older than 1 day to see the real problem."),
    Kpi("orders_wow", "Orders Week-over-Week Growth", "pct", "higher", "Change in orders against the previous week.", "Orders this week - orders last week", "Orders last week",
        "First week", "Week of order_date", "orders", "Shows momentum.", "Compare with the business calendar before calling a change a problem."),
    Kpi("revenue_wow", "Revenue Week-over-Week Growth", "pct", "higher", "Change in revenue against the previous week.", "Revenue this week - revenue last week", "Revenue last week",
        "First week", "Week of order_date", "orders", "Shows momentum.", "A fall right after a sale event is expected."),
]
BY_KEY = {k.key: k for k in KPIS}
RATES = {k.key: (k.num, k.den) for k in KPIS if k.num}


def format_value(key: str, value) -> str:
    if value is None or value != value:
        return "n/a"
    fmt = BY_KEY[key].fmt
    if fmt == "pct":
        return f"{value:.1%}"
    if fmt == "days":
        return f"{value:.2f} days"
    if fmt == "money":
        return f"INR {value / 1e6:.2f}M" if abs(value) >= 1e6 else f"INR {value:,.0f}"
    return f"{value:,.0f}"
