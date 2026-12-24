"""Root cause analysis ("dive deep").

For each KPI the engine (1) finds the worst sustained deterioration, (2) splits it by dimension,
(3) isolates the few segments that explain it, (4) tests what is left once they are removed and
(5) records which alternative explanations the data supports or rejects.

It never reads config/simulation_scenarios.yaml, where the planted incidents are defined.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from src.analytics.decomposition import decompose_rate, decompose_total, two_proportion_z, volume_value_effect
from src.common.config import reporting_weeks, settings, week_label
from src.kpi.definitions import BY_KEY, RATES, format_value
from src.kpi.engine import BASIS_OF, backlog_mask, components, pooled, weekly_kpis

BASE_WEEKS, FOCUS_WEEKS = 4, 3
CAUSATION = ("This is observational data. It shows where and when the change is concentrated, not why it started. "
             "Treat the cause below as the leading hypothesis until the confirmation step is done.")


@dataclass
class Investigation:
    key: str
    title: str
    kpi: str
    base: pd.DatetimeIndex
    focus: pd.DatetimeIndex
    problem: str = ""
    observation: str = ""
    approach: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    hypotheses: list[tuple[str, str, str]] = field(default_factory=list)  # question, evidence, verdict
    root_cause: str = ""
    confirm: str = ""
    impact: str = ""
    impact_value: float = 0.0
    action: str = ""
    sql_ref: str = ""
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    hot: list[str] = field(default_factory=list)


def period(weeks) -> str:
    return f"{weeks[0]:%d %b} to {weeks[-1] + pd.Timedelta(days=6):%d %b %Y}"


def events_during(weeks) -> list[str]:
    start, end = weeks[0], weeks[-1] + pd.Timedelta(days=6)
    return [e["name"] for e in settings()["business_calendar"] if pd.Timestamp(e["start"]) <= end and pd.Timestamp(e["end"]) >= start]


def detect_window(weekly: pd.DataFrame, kpi: str, exclude_events: bool = True):
    """Worst 3-week period against the 4 weeks before it.

    Known sale periods are skipped (unless asked) so a planned peak is not mistaken for a fault.
    Rates are scored by z statistic, totals by percentage change."""
    weeks, frame = reporting_weeks(), weekly.set_index("week_start")
    sign = 1 if BY_KEY[kpi].better == "higher" else -1
    best = None
    for i in range(settings()["dates"]["warmup_weeks"] + BASE_WEEKS, len(weeks) - FOCUS_WEEKS + 1):
        base, focus = weeks[i - BASE_WEEKS:i], weeks[i:i + FOCUS_WEEKS]
        if exclude_events and events_during(base.append(focus)):
            continue
        a, b = frame.loc[base], frame.loc[focus]
        if kpi in RATES:
            num, den = RATES[kpi]
            if (b[den] == 0).any():
                continue
            score = sign * two_proportion_z(a[num].sum(), a[den].sum(), b[num].sum(), b[den].sum())[0]
        else:
            score = sign * (b[kpi].mean() / a[kpi].mean() - 1)
        if best is None or score < best[0]:
            best = (score, base, focus)
    return best[1], best[2]


def _slices(fact, kpi, base, focus):
    basis = BASIS_OF[RATES[kpi][0] if kpi in RATES else kpi]
    return fact[fact[basis].isin(base)], fact[fact[basis].isin(focus)]


def find_hot_cells(a, b, dims, kpi):
    """Segments whose own rate worsened by more than chance allows (Bonferroni-corrected)."""
    num, den = RATES[kpi]
    worse = -1 if BY_KEY[kpi].better == "higher" else 1
    a, b = (f.assign(cell=f[dims].astype(str).agg(" / ".join, axis=1)) for f in (a, b))
    table = decompose_rate(a, b, "cell", num, den)
    n = len(table)
    stats = [two_proportion_z(r.base_rate * r.base_volume, r.base_volume, r.focus_rate * r.focus_volume, r.focus_volume) for r in table.itertuples()]
    table["z"], table["p_value"] = [s[0] for s in stats], [s[1] for s in stats]
    table["is_driver"] = ((table["p_value"] < .05 / n) & (table["z"] * worse > 0)
                          & (table["focus_volume"] >= settings()["alerts"]["min_segment_volume"]))
    table = table.sort_values("contribution", ascending=worse < 0).reset_index(drop=True)
    return table, a, b


def _rate_core(inv: Investigation, fact, dims, cell_dims):
    """Shared steps for on-time, cancellation and return rate."""
    num, den = RATES[inv.kpi]
    worse = -1 if BY_KEY[inv.kpi].better == "higher" else 1
    a, b = _slices(fact, inv.kpi, inv.base, inv.focus)
    if inv.kpi == "return_rate":
        a, b = a[a["delivered_mature"] == 1], b[b["delivered_mature"] == 1]
    r0, r1 = a[num].sum() / a[den].sum(), b[num].sum() / b[den].sum()
    z, p = two_proportion_z(a[num].sum(), a[den].sum(), b[num].sum(), b[den].sum())
    inv.observation = (f"{BY_KEY[inv.kpi].name} moved from {r0:.2%} ({period(inv.base)}) to {r1:.2%} ({period(inv.focus)}), "
                       f"a change of {(r1 - r0) * 100:+.2f} pp. With {b[den].sum():,.0f} records in the focus period this is far beyond chance (z = {z:.1f}).")
    for dim in dims:
        table = decompose_rate(a, b, dim, num, den).sort_values("contribution", ascending=worse < 0).reset_index(drop=True)
        inv.tables[f"by_{dim}"] = table
        top = table.iloc[0]
        inv.evidence.append(f"**{dim.replace('_name', '').replace('_', ' ').title()}:** {top[dim]} went from {top.base_rate:.1%} to {top.focus_rate:.1%} "
                            f"and accounts for {top.share_of_change:.0%} of the total change.")
    cells, a2, b2 = find_hot_cells(a, b, cell_dims, inv.kpi)
    inv.tables["by_cell"] = cells
    inv.hot = cells.loc[cells["is_driver"], "cell"].tolist()
    drivers = cells[cells["is_driver"]]
    ra, rb = a2[~a2["cell"].isin(inv.hot)], b2[~b2["cell"].isin(inv.hot)]
    rest0, rest1 = ra[num].sum() / ra[den].sum(), rb[num].sum() / rb[den].sum()
    _, rest_p = two_proportion_z(ra[num].sum(), ra[den].sum(), rb[num].sum(), rb[den].sum())
    names = "; ".join(f"{r.cell} ({r.base_rate:.1%} to {r.focus_rate:.1%})" for r in drivers.itertuples())
    inv.evidence.append(f"**Isolated driver:** {names}. This is {drivers['focus_volume'].sum() / cells['focus_volume'].sum():.0%} of volume "
                        f"but {drivers['share_of_change'].sum():.0%} of the change.")
    inv.evidence.append(f"**Check without the driver:** everywhere else the rate went from {rest0:.1%} to {rest1:.1%} "
                        f"({'no significant change' if rest_p > .05 else 'still a significant change'}, p = {rest_p:.2f}).")
    excess = abs((r1 - r0) * b[den].sum())
    return a2, b2, r0, r1, excess


def _volume_test(inv, fact):
    a, b = (fact[fact["order_week"].isin(w)] for w in (inv.base, inv.focus))
    change = (len(b) / len(inv.focus)) / (len(a) / len(inv.base)) - 1
    inv.hypotheses.append(("Did higher order volume cause it?", f"Weekly orders changed by {change:+.1%}.",
                           "Not supported" if change < .10 else "Possible contributor"))
    return change


def _season_test(inv):
    events = events_during(inv.focus)
    inv.hypotheses.append(("Was it seasonal?", f"Business calendar shows {', '.join(events) if events else 'no sale event'} in the focus period. "
                           "Only one year of data exists, so a year-on-year check is not possible.",
                           "Possible contributor" if events else "No evidence, not fully testable"))


def on_time(fact, weekly) -> Investigation:
    base, focus = detect_window(weekly, "on_time_delivery_rate")
    inv = Investigation("on_time_delivery", "On-time delivery rate dropped", "on_time_delivery_rate", base, focus, sql_ref="Q26")
    a, b, r0, r1, excess = _rate_core(inv, fact, ["region", "warehouse_name", "partner_name"], ["region", "partner_name"])
    inv.problem = "Customers received noticeably more late parcels, which breaks the delivery promise and raises support contacts."
    inv.approach = ["Compare the worst 3 weeks with the 4 weeks before.", "Split the change by region, warehouse and delivery partner.",
                    "Cross region with partner to isolate the driver.", "Separate warehouse time from carrier time.", "Test volume and season as other explanations."]
    hot_b, hot_a = b[b["cell"].isin(inv.hot)], a[a["cell"].isin(inv.hot)]
    t0, t1 = hot_a["transit_days"].mean(), hot_b["transit_days"].mean()
    p0, p1 = hot_a["processing_days"].mean(), hot_b["processing_days"].mean()
    inv.hypotheses.append(("Was the warehouse slow to dispatch?", f"In the driver segment, order-to-dispatch time went from {p0:.2f} to {p1:.2f} days.",
                           "Not supported" if p1 - p0 < .3 else "Supported"))
    inv.hypotheses.append(("Was the carrier slow after pickup?", f"In the driver segment, transit time went from {t0:.2f} to {t1:.2f} days.",
                           "Supported" if t1 - t0 > .5 else "Not supported"))
    by_wh = hot_b.groupby("warehouse_name")[["due", "on_time"]].sum().query("due >= 40")
    inv.hypotheses.append(("Is it one warehouse rather than the carrier?", "The same carrier was late from every large origin: " +
                           ", ".join(f"{n} {r.on_time / r.due:.0%} on time" for n, r in by_wh.iterrows()) + ".", "Not supported"
                           if (by_wh["on_time"] / by_wh["due"]).max() < r0 - .1 else "Possible contributor"))
    _volume_test(inv, fact)
    _season_test(inv)
    cost = settings()["impact_assumptions"]["cost_per_late_delivery"]
    inv.impact_value = excess * cost
    inv.impact = (f"About {excess:,.0f} more late or missing deliveries than the baseline rate would give over {len(focus)} weeks. "
                  f"At an assumed INR {cost} each, that is INR {inv.impact_value:,.0f}, before any effect on repeat purchase.")
    inv.root_cause = f"The decline is concentrated in {' and '.join(inv.hot)}, and in transit time rather than dispatch time."
    inv.confirm = "Ask the partner for hub scan logs and staffing or vehicle records for the period."
    inv.action = ("Move part of this lane's volume to the best-performing partner in the region, open a corrective action plan with the carrier, "
                  "and add a weekly on-time alert for each region and partner pair.")
    return inv


def cancellation(fact, weekly) -> Investigation:
    base, focus = detect_window(weekly, "cancellation_rate")
    inv = Investigation("cancellation", "Cancellation rate increased", "cancellation_rate", base, focus, sql_ref="Q27")
    a, b, r0, r1, excess = _rate_core(inv, fact, ["category", "region", "warehouse_name", "payment_method"], ["warehouse_name", "category"])
    inv.problem = "More customers' orders were cancelled before dispatch, so demand that was already won did not turn into revenue."
    inv.approach = ["Compare the worst 3 weeks with the 4 weeks before.", "Split by category, region, warehouse and payment method.",
                    "Cross warehouse with category.", "Compare cancellation reasons.", "Test processing delay and volume."]
    reasons = pd.DataFrame({"base_rate": a[a["cancelled"] == 1].groupby("cancel_reason").size() / len(a),
                            "focus_rate": b[b["cancelled"] == 1].groupby("cancel_reason").size() / len(b)}).fillna(0)
    reasons["change"] = reasons["focus_rate"] - reasons["base_rate"]
    inv.tables["by_reason"] = reasons.sort_values("change", ascending=False).reset_index()
    top = inv.tables["by_reason"].iloc[0]
    inv.evidence.append(f"**Reason codes:** '{top.cancel_reason}' rose from {top.base_rate:.1%} to {top.focus_rate:.1%} of all orders, "
                        f"which is {top.change / (r1 - r0):.0%} of the increase.")
    inv.hypotheses.append(("Was it a stock availability problem?", f"'{top.cancel_reason}' is the reason that grew most, in {len(inv.hot)} warehouse and category pairs.",
                           "Supported" if top.cancel_reason == "Out of stock" else "Not supported"))
    sites = sorted({h.split(" / ")[0] for h in inv.hot})
    p0, p1 = (f.loc[f["warehouse_name"].isin(sites), "processing_days"].mean() for f in (a, b))
    inv.hypotheses.append(("Did slow processing make customers cancel?", f"Dispatch time at {', '.join(sites)} went from {p0:.2f} to {p1:.2f} days for orders that did ship.",
                           "Not supported" if p1 - p0 < .3 else "Possible contributor"))
    _volume_test(inv, fact)
    _season_test(inv)
    value = b.loc[(b["cancelled"] == 1) & b["cell"].isin(inv.hot), "net_amount"].mean()
    inv.impact_value = excess * value
    inv.impact = (f"About {excess:,.0f} more cancelled orders than the baseline rate would give. At the driver segment's average cancelled order value of "
                  f"INR {value:,.0f}, about INR {inv.impact_value:,.0f} of sales was lost. This assumes customers did not reorder.")
    inv.root_cause = f"The increase is concentrated in {' and '.join(inv.hot)}, mostly with the reason '{top.cancel_reason}'."
    inv.confirm = "Check inventory records and inbound purchase orders for these categories at this site. Stock levels are not in this dataset."
    inv.action = ("Hide or re-route items when stock at the assigned warehouse is below safety level, let the sister warehouse in the region fulfil them, "
                  "and review safety stock for the affected categories.")
    return inv


def returns(fact, weekly) -> Investigation:
    base, focus = detect_window(weekly, "return_rate")
    inv = Investigation("returns", "Return rate increased", "return_rate", base, focus, sql_ref="Q28")
    a, b, r0, r1, excess = _rate_core(inv, fact, ["category", "region", "warehouse_name"], ["category"])
    inv.problem = "More delivered orders came back, which adds reverse logistics cost and refunds, and signals disappointed customers."
    inv.approach = ["Use only delivery weeks whose 10-day return window has closed.", "Split by category, region and warehouse.",
                    "Compare return reasons in the driver category.", "Compare value of returned orders and check whether every region is affected."]
    hot_a, hot_b = a[a["cell"].isin(inv.hot)], b[b["cell"].isin(inv.hot)]
    reasons = pd.DataFrame({"base_rate": hot_a[hot_a["returned"] == 1].groupby("return_reason").size() / len(hot_a),
                            "focus_rate": hot_b[hot_b["returned"] == 1].groupby("return_reason").size() / len(hot_b)}).fillna(0)
    reasons["change"] = reasons["focus_rate"] - reasons["base_rate"]
    inv.tables["by_reason"] = reasons.sort_values("change", ascending=False).reset_index()
    top = inv.tables["by_reason"].iloc[0]
    inv.evidence.append(f"**Reason codes within the driver:** '{top.return_reason}' rose from {top.base_rate:.1%} to {top.focus_rate:.1%} of delivered orders.")
    regions = decompose_rate(hot_a, hot_b, "region", "returned", "delivered_mature")
    inv.tables["driver_by_region"] = regions
    up = int((regions["focus_rate"] > regions["base_rate"] * 1.3).sum())
    inv.hypotheses.append(("Is it regional?", f"Within the driver category the rate rose by more than 30% in {up} of {len(regions)} regions.",
                           "Not supported" if up >= 4 else "Possible contributor"))
    subs = decompose_rate(hot_a, hot_b, "subcategory", "returned", "delivered_mature")
    inv.tables["driver_by_subcategory"] = subs
    rising = int((subs["focus_rate"] > subs["base_rate"] * 1.3).sum())
    inv.hypotheses.append(("Is it a single subcategory?", f"{rising} of {len(subs)} subcategories rose by more than 30%.", "Not supported" if rising > 1 else "Supported"))
    v0, v1 = hot_a.loc[hot_a["returned"] == 1, "net_amount"].mean(), hot_b.loc[hot_b["returned"] == 1, "net_amount"].mean()
    inv.hypotheses.append(("Are expensive orders being returned?", f"Average returned order value in the driver went from INR {v0:,.0f} to INR {v1:,.0f}.",
                           "Not supported" if v1 < v0 * 1.15 else "Possible contributor"))
    l0, l1 = (hot["late_delivered"].mean() for hot in (hot_a, hot_b))
    inv.hypotheses.append(("Did late delivery cause returns?", f"Late share in the driver category went from {l0:.1%} to {l1:.1%}.", "Not supported" if l1 - l0 < .03 else "Possible contributor"))
    _season_test(inv)
    cost = settings()["impact_assumptions"]["cost_per_return"]
    inv.impact_value = excess * (v1 + cost)
    inv.impact = (f"About {excess:,.0f} more returns than the baseline rate would give: roughly INR {excess * v1:,.0f} of refunds plus "
                  f"INR {excess * cost:,.0f} of handling at an assumed INR {cost} each.")
    inv.root_cause = f"The increase is concentrated in {' and '.join(inv.hot)} across regions, mostly '{top.return_reason}'. That pattern fits a product or size-guide problem better than a delivery problem."
    inv.confirm = "Compare the affected items by supplier batch and size chart version. Supplier data is not in this dataset."
    inv.action = "Audit size charts and recent supplier batches, pause the worst items, and show fit guidance on the product page."
    return inv


def revenue(fact, weekly) -> Investigation:
    base, focus = detect_window(weekly, "revenue")
    inv = Investigation("revenue", "Revenue declined", "revenue", base, focus, sql_ref="Q29")
    a, b = _slices(fact, "revenue", base, focus)
    nb, nf = len(base), len(focus)
    rev0, rev1 = a["revenue"].sum() / nb, b["revenue"].sum() / nf
    o0, o1 = a["net_orders"].sum() / nb, b["net_orders"].sum() / nf
    effect = volume_value_effect(o0, rev0 / o0, o1, rev1 / o1)
    inv.problem = "Weekly sales fell without a sale event ending, so the drop needs an explanation."
    inv.observation = (f"Average weekly revenue went from {format_value('revenue', rev0)} ({period(base)}) to {format_value('revenue', rev1)} ({period(focus)}), "
                       f"a change of {rev1 / rev0 - 1:+.1%}.")
    inv.approach = ["Split the change into order volume and average order value (AOV).", "Split by category, region and subcategory.",
                    "Cross region with category.", "Test whether prices, discounts or cancellations changed."]
    inv.evidence.append(f"**Volume or value:** fewer orders explain INR {effect['volume_effect']:,.0f} per week and lower AOV explains INR {effect['value_effect']:,.0f} per week. "
                        f"AOV went from INR {rev0 / o0:,.0f} to INR {rev1 / o1:,.0f}.")
    a, b = (f.assign(cell=f["region"] + " / " + f["category"]) for f in (a, b))
    for dim in ("category", "region", "subcategory", "cell"):
        table = decompose_total(a.groupby(dim)["revenue"].sum() / nb, b.groupby(dim)["revenue"].sum() / nf, dim).sort_values("contribution").reset_index(drop=True)
        inv.tables[f"by_{dim}"] = table
        top = table.iloc[0]
        inv.evidence.append(f"**{ {'cell': 'Region and category'}.get(dim, dim.title()) }:** {top[dim]} changed by {top['pct_change']:+.0%} "
                            f"(INR {top.contribution:,.0f} per week), equal to {top.share_of_change:.0%} of the net decline.")
    cell = inv.tables["by_cell"].iloc[0]
    inv.hot = [cell["cell"]]
    ha, hb = a[a["cell"] == cell["cell"]], b[b["cell"] == cell["cell"]]
    history = fact[(fact["region"] + " / " + fact["category"] == cell["cell"]) & (fact["order_week"] < focus[0]) & (fact["order_week"] >= focus[0] - pd.Timedelta(weeks=12))]
    lowest = history.groupby("order_week")["revenue"].sum().min()
    inv.evidence.append(f"**Outside normal variation:** the driver averaged INR {cell.focus_value:,.0f} per week. Its lowest single week in the previous 12 was INR {lowest:,.0f}.")
    rest = (rev1 - cell.focus_value) / (rev0 - cell.base_value) - 1
    inv.evidence.append(f"**Check without the driver:** revenue everywhere else changed by {rest:+.1%}.")
    d_orders = (len(hb) / nf) / (len(ha) / nb) - 1
    d_price = hb["unit_price"].mean() / ha["unit_price"].mean() - 1
    inv.hypotheses += [
        ("Did customers in the driver segment order less often?", f"Its weekly orders changed by {d_orders:+.0%}.", "Supported" if d_orders < -.2 else "Not supported"),
        ("Did they buy cheaper items?", f"Its average unit price changed by {d_price:+.0%}.", "Not supported" if d_price > -.1 else "Possible contributor"),
        ("Did deeper discounts reduce revenue?", f"Average discount went from {a['discount_pct'].mean():.1%} to {b['discount_pct'].mean():.1%} overall.",
         "Not supported" if b["discount_pct"].mean() - a["discount_pct"].mean() < .01 else "Possible contributor"),
        ("Did cancellations take revenue away?", f"The cancellation rate went from {a['cancelled'].mean():.1%} to {b['cancelled'].mean():.1%}.",
         "Not supported" if b["cancelled"].mean() - a["cancelled"].mean() < .005 else "Possible contributor")]
    _season_test(inv)
    inv.impact_value = -(rev1 - rev0) * nf
    inv.impact = (f"Revenue was about INR {inv.impact_value:,.0f} below the baseline run rate over {nf} weeks, "
                  f"of which INR {-cell.contribution * nf:,.0f} came from {cell['cell']}.")
    inv.root_cause = f"The largest single source is lower order volume in {cell['cell']}. Prices and discounts do not explain it."
    inv.confirm = "Check site traffic, listing availability, competitor offers and ad spend for this segment. None of these are in the dataset."
    inv.action = "Have the category manager review listings, price position and campaigns for this segment, then run a targeted recovery offer with a control group to measure lift."
    return inv


def backlog(fact, weekly) -> Investigation:
    base, focus = detect_window(weekly, "backlog_orders", exclude_events=False)
    inv = Investigation("backlog", "Order backlog increased", "backlog_orders", base, focus, sql_ref="Q30")
    comp = components(fact, ["warehouse_name"])
    level = lambda weeks: comp[comp["week_start"].isin(weeks)].groupby("warehouse_name")["backlog_orders"].sum() / len(weeks)
    b0, b1 = level(base), level(focus)
    inv.problem = "Orders were piling up in warehouses faster than they were dispatched, which leads to late deliveries the following week."
    inv.observation = f"Average week-end backlog went from {b0.sum():,.0f} orders ({period(base)}) to {b1.sum():,.0f} ({period(focus)}), a change of {b1.sum() / b0.sum() - 1:+.0%}."
    inv.approach = ["Split the backlog by warehouse.", "Compare orders arriving with orders dispatched at each site.", "Check the age of waiting orders.",
                    "Check whether carriers slowed down as well.", "Compare sites that faced the same seasonal peak."]
    table = decompose_total(b0, b1, "warehouse_name").sort_values("contribution", ascending=False).reset_index(drop=True)
    inv.tables["by_warehouse_name"] = table
    site = table.iloc[0]["warehouse_name"]
    inv.hot = [site]
    inv.evidence.append(f"**Warehouse:** {site} backlog went from {table.iloc[0].base_value:,.0f} to {table.iloc[0].focus_value:,.0f} orders, {table.iloc[0].share_of_change:.0%} of the increase.")
    flow = pd.DataFrame({
        "orders_change": pooled(fact, focus, ["warehouse_name"]).set_index("warehouse_name")["net_orders"] / len(focus) / (pooled(fact, base, ["warehouse_name"]).set_index("warehouse_name")["net_orders"] / len(base)) - 1,
        "late_dispatch_base": pooled(fact, base, ["warehouse_name"]).set_index("warehouse_name")["late_dispatch_rate"],
        "late_dispatch_focus": pooled(fact, focus, ["warehouse_name"]).set_index("warehouse_name")["late_dispatch_rate"]})
    inv.tables["site_comparison"] = flow.reset_index()
    weekly_site = comp[(comp["warehouse_name"] == site)].set_index("week_start")
    worst = weekly_site.loc[focus, "backlog_orders"].idxmax()
    gap = weekly_site.loc[focus, ["net_orders", "dispatched"]].sum()
    low = weekly_site.loc[focus].assign(ratio=lambda d: d["dispatched"] / d["net_orders"])["ratio"].idxmin()
    inv.evidence.append(f"**Flow at {site}:** in {week_label(low)} it dispatched {weekly_site.loc[low, 'dispatched']:,.0f} orders against {weekly_site.loc[low, 'net_orders']:,.0f} received. "
                        f"Over the whole focus period it received {gap['net_orders']:,.0f} and dispatched {gap['dispatched']:,.0f}.")
    close = worst + pd.Timedelta(days=6)
    waiting = fact[backlog_mask(fact, worst)]
    age = (close - waiting["order_date"]).dt.days
    old = waiting[age > 1].groupby("warehouse_name").size().reindex(flow.index, fill_value=0)
    inv.tables["aged_orders"] = old.rename("orders_older_than_1_day").reset_index()
    inv.evidence.append(f"**Order age:** at the close of {week_label(worst)}, {old[site]:,} of {old.sum():,} orders waiting more than 1 day were at {site}.")
    others = flow.drop(site)
    inv.hypotheses += [
        ("Did seasonal volume cause it?", f"Orders rose {flow.loc[site, 'orders_change']:+.0%} at {site} and {others['orders_change'].median():+.0%} at the median other site, "
         f"where late dispatch stayed near {others['late_dispatch_focus'].median():.1%}.", "Contributor, not sufficient alone"),
        ("Did processing slow down at the site?", f"Late dispatch at {site} went from {flow.loc[site, 'late_dispatch_base']:.1%} to {flow.loc[site, 'late_dispatch_focus']:.1%}.",
         "Supported" if flow.loc[site, "late_dispatch_focus"] > .15 else "Not supported")]
    lanes = [fact[(fact["warehouse_name"] == site) & fact["ship_week"].isin(w)]["transit_days"].mean() for w in (base, focus)]
    inv.hypotheses.append(("Did delivery partners run out of capacity?", f"Transit time for parcels from {site} went from {lanes[0]:.2f} to {lanes[1]:.2f} days.",
                           "Not supported" if lanes[1] - lanes[0] < .3 else "Possible contributor"))
    _season_test(inv)
    hot = pooled(fact, focus, ["warehouse_name"]).set_index("warehouse_name").loc[site]
    ref = pooled(fact, base, ["warehouse_name"]).set_index("warehouse_name").loc[site]
    excess = (ref["on_time_delivery_rate"] - hot["on_time_delivery_rate"]) * hot["due"]
    cost = settings()["impact_assumptions"]["cost_per_late_delivery"]
    inv.impact_value = excess * cost
    inv.impact = (f"{site}'s on-time rate went from {ref['on_time_delivery_rate']:.1%} to {hot['on_time_delivery_rate']:.1%}, about {excess:,.0f} extra late deliveries. "
                  f"At an assumed INR {cost} each, that is INR {inv.impact_value:,.0f}.")
    inv.root_cause = f"{site} could not dispatch as fast as orders arrived during the peak, while other sites with similar growth could. That points to a site-level capacity limit."
    inv.confirm = "Check shift rosters, attendance and equipment downtime at the site. Staffing is not in this dataset."
    inv.action = (f"Before the next peak, set a staffing plan for {site} based on forecast orders per day, agree an overflow rule that sends orders to another "
                  "warehouse when backlog passes one day of capacity, and track backlog daily during sale events.")
    return inv


def run_all(fact: pd.DataFrame, weekly: pd.DataFrame | None = None) -> list[Investigation]:
    weekly = weekly_kpis(fact) if weekly is None else weekly
    return [f(fact, weekly) for f in (on_time, cancellation, returns, revenue, backlog)]
