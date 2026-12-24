"""Business insights: every sentence is filled from calculated metrics."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.common.config import DOCS, REPORTS, get_logger, reporting_weeks, settings
from src.kpi.definitions import format_value
from src.kpi.engine import pooled
from src.root_cause_analysis.engine import period

log = get_logger("insights")


@dataclass
class Insight:
    topic: str       # Performing well | Needs attention | Risk
    headline: str
    evidence: str
    recommendation: str
    value: str
    assumption: str


def _network(fact, weeks):
    return pooled(fact.assign(all="all"), weeks, ["all"]).iloc[0]


def build(fact: pd.DataFrame, investigations) -> tuple[list[Insight], dict]:
    weeks = reporting_weeks()[1:]     # the first week has no deliveries carried in
    cfg, targets = settings(), {k: v["target"] for k, v in settings()["targets"].items()}
    late_cost, return_cost = (cfg["impact_assumptions"][k] for k in ("cost_per_late_delivery", "cost_per_return"))
    total = _network(fact, weeks)
    region, site, partner, category = (pooled(fact, weeks, [d]).set_index(d) for d in ("region", "warehouse_name", "partner_name", "category"))
    lane = pooled(fact, weeks, ["region", "partner_name"])
    inv = {i.key: i for i in investigations}
    normal = [w for w in weeks if not any(w in i.focus for i in investigations)]
    calm_site, calm_partner = (pooled(fact, normal, [d]).set_index(d) for d in ("warehouse_name", "partner_name"))
    out, add = [], lambda *a: out.append(Insight(*a))

    met = [k for k in ("cancellation_rate", "return_rate", "avg_delivery_days", "late_dispatch_rate") if total[k] <= targets[k]]
    add("Performing well", "Cancellations, returns and delivery speed are within target for the year",
        f"Cancellation rate {total.cancellation_rate:.1%} (target {targets['cancellation_rate']:.0%}), return rate {total.return_rate:.1%} (target {targets['return_rate']:.0%}), "
        f"average delivery {total.avg_delivery_days:.2f} days (target {targets['avg_delivery_days']}).",
        "Keep current processes and use these as the baseline for alerts.", f"{len(met)} of 4 of these KPIs on target", "Targets are assumptions set for this project.")
    best = calm_partner["on_time_delivery_rate"].idxmax()
    worst = calm_partner["on_time_delivery_rate"].idxmin()
    add("Performing well", f"{best} is the most reliable delivery partner",
        f"Outside the five incident periods it delivered {calm_partner.loc[best, 'on_time_delivery_rate']:.1%} on time, against {calm_partner['on_time_delivery_rate'].median():.1%} for the median partner.",
        "Use it as first choice for overflow volume, after confirming it has spare capacity.", f"{(calm_partner.loc[best, 'on_time_delivery_rate'] - calm_partner.loc[worst, 'on_time_delivery_rate']) * 100:.1f} percentage points better than the weakest partner",
        "Capacity and contract rates are not in the data.")
    gap = calm_partner.loc[worst]
    volume = partner.loc[worst, "due"]
    saved = .5 * volume * (calm_partner.loc[best, "on_time_delivery_rate"] - gap["on_time_delivery_rate"])
    costs = fact.groupby("partner_name")["shipping_cost"].mean()
    extra = .5 * volume * (costs[best] - costs[worst])
    add("Needs attention", f"{worst} is the weakest partner even in normal weeks",
        f"It delivered {gap['on_time_delivery_rate']:.1%} on time outside incident periods, on {volume:,.0f} shipments a year. It is also {'the cheapest' if costs.idxmin() == worst else 'not the cheapest'} at INR {costs[worst]:.0f} per parcel against INR {costs[best]:.0f} for {best}.",
        f"Pilot moving part of its volume to {best} on the worst lanes only. " + ("Moving half of everything would cost more than the late-delivery cost it saves."
        if extra > saved * late_cost else "Moving half of everything would pay for itself in late-delivery cost."),
        f"Moving half: about {saved:,.0f} fewer late parcels (INR {saved * late_cost:,.0f} saved) for INR {extra:,.0f} more shipping",
        f"{best} keeps its rate at higher volume. INR {late_cost} per late delivery is a placeholder and excludes lost repeat sales.")
    slow = calm_site["late_dispatch_rate"].idxmax()
    others = calm_site.drop(slow)["late_dispatch_rate"].median()
    add("Needs attention", f"{slow} is slow to dispatch all year, not only at peak",
        f"Late dispatch is {calm_site.loc[slow, 'late_dispatch_rate']:.1%} in normal weeks, against {others:.1%} at the median other site and a {targets['late_dispatch_rate']:.0%} target.",
        "Run a time study of picking and packing there and copy the routine of a site that meets the target.",
        f"Matching the median site means about {(calm_site.loc[slow, 'late_dispatch_rate'] - others) * site.loc[slow, 'dispatched']:,.0f} fewer late dispatches a year", "Order mix is similar between sites.")
    weak = region["on_time_delivery_rate"].idxmin()
    add("Needs attention", f"{weak} is the region that needs most attention",
        f"On-time rate is {region.loc[weak, 'on_time_delivery_rate']:.1%} for the year, against {region.drop(weak)['on_time_delivery_rate'].median():.1%} for the median other region. "
        f"{region.loc[weak, 'missed_late_dispatch'] / (region.loc[weak, 'due'] - region.loc[weak, 'on_time']):.0%} of its misses left the warehouse late.",
        f"Fix site capacity first, then review carriers in {weak}.",
        f"Reaching the {targets['on_time_delivery_rate']:.0%} target means {targets['on_time_delivery_rate'] * region.loc[weak, 'due'] - region.loc[weak, 'on_time']:,.0f} more on-time deliveries a year", "Volume stays level.")
    i = inv["backlog"]
    add("Risk", f"Peak season capacity at {i.hot[0]} is the largest operational risk", i.observation + " " + i.evidence[0].replace("**", ""),
        i.action, i.impact.split(". At an")[0] + ".", "The next peak has similar volume. Staffing data is needed to confirm the cause.")
    i = inv["on_time_delivery"]
    add("Risk", "Too much of one region depends on one carrier", f"{i.hot[0]} carries {lane[(lane.region + ' / ' + lane.partner_name) == i.hot[0]]['due'].iloc[0] / region.loc[i.hot[0].split(' / ')[0], 'due']:.0%} of that region's shipments. "
        f"When it slowed ({period(i.focus)}), network on-time delivery moved with it: {i.observation.split(' (')[0].split('moved ')[1]} to {i.observation.split(') to ')[1].split(' (')[0]}.",
        "Cap any partner at 30% of a region and keep a tested backup.", i.impact.split(" At an")[0], "The incident length would be similar without a backup.")
    i = inv["cancellation"]
    add("Risk", "Stock gaps at one site turn quickly into lost sales", i.observation.split(" With")[0] + " " + i.evidence[-1].replace("**", ""), i.action, i.impact.split(". This")[0] + ".", "Customers did not reorder. Stock records are needed to confirm.")
    i = inv["returns"]
    fashion = category.loc["Fashion"]
    add("Needs attention", "Fashion drives returns, and size is the main reason",
        f"Fashion is {fashion.delivered / total.delivered:.0%} of deliveries but {fashion.returned / total.returned:.0%} of returns, with a {fashion.return_rate:.1%} return rate for the year. "
        f"In the worst period ({period(i.focus)}) '{i.tables['by_reason'].iloc[0].return_reason}' returns reached {i.tables['by_reason'].iloc[0].focus_rate:.1%} of deliveries.",
        "Add fit guidance to size-sensitive items and test it on half of the listings.",
        f"A 20% cut in Fashion returns is about {.2 * fashion.returned:,.0f} fewer returns and INR {.2 * fashion.returned * return_cost:,.0f} less handling a year",
        f"20% is a planning assumption to be tested. INR {return_cost} handling per return is a placeholder.")
    i = inv["revenue"]
    electronics = category.loc["Electronics"]
    add("Risk", "Revenue relies heavily on Electronics", f"Electronics is {electronics.orders / total.orders:.0%} of orders but {electronics.revenue / total.revenue:.0%} of revenue. " + f"When {i.hot[0]} fell {abs(i.tables['by_cell'].iloc[0]['pct_change']):.0%} ({period(i.focus)}), it made up {i.tables['by_cell'].iloc[0].share_of_change:.0%} of the total revenue decline.",
        i.action, i.impact, "The earlier 4-week average would have continued.")
    sale = [w for w in weeks if any(pd.Timestamp(e["start"]) <= w <= pd.Timestamp(e["end"]) for e in cfg["business_calendar"])]
    s, n = _network(fact, sale), _network(fact, [w for w in weeks if w not in sale])
    s_orders, n_orders = s.orders / len(sale), n.orders / (len(weeks) - len(sale))
    add("Performing well", "Sale events raise revenue through volume, while order value falls",
        f"Sale weeks average {s_orders:,.0f} orders against {n_orders:,.0f} in other weeks ({s_orders / n_orders - 1:+.0%}). Average order value is {format_value('aov', s.aov)} against {format_value('aov', n.aov)} ({s.aov / n.aov - 1:+.0%}).",
        "Judge events on margin as well as revenue, and test smaller discounts on items that sell anyway.", f"{s.revenue / len(sale) / (n.revenue / (len(weeks) - len(sale))) - 1:+.0%} revenue per week in sale weeks",
        "This compares different weeks and is not an experiment. Some orders may only have moved in time.")
    cod = fact.groupby("payment_method")[["orders", "cancelled"]].sum().eval("cancelled / orders")
    prepaid = fact[fact["payment_method"] != "Cash on Delivery"]["cancelled"].mean()
    n_cod = (fact["payment_method"] == "Cash on Delivery").sum()
    add("Needs attention", "Cash on delivery orders are cancelled more often", f"{cod['Cash on Delivery']:.1%} are cancelled, against {prepaid:.1%} for prepaid orders.",
        "Send an order confirmation prompt for cash orders and offer a small prepaid incentive.", f"Matching prepaid means about {(cod['Cash on Delivery'] - prepaid) * n_cod:,.0f} fewer cancellations a year",
        "The payment method may only reflect different customers, so test before rolling out.")
    facts = {"total": total, "region": region, "site": site, "partner": partner, "best_partner": best, "worst_partner": worst, "slow_site": slow, "weak_region": weak}
    return out, facts


def write(items: list[Insight], facts: dict, investigations) -> None:
    pick = lambda t: [i for i in items if i.topic == t]
    region, site, partner = facts["region"], facts["site"], facts["partner"]
    low_sites = site["on_time_delivery_rate"].nsmallest(2)
    ranked = sorted(investigations, key=lambda i: -i.impact_value)
    lines = ["# Business Insights Report", "", "> Simulated data, December 2025 to November 2026. Money values based on assumed unit costs are marked as such.", "", "## Answers for management", "",
             "| Question | Answer |", "|---|---|",
             f"| What is performing well? | {'; '.join(i.headline for i in pick('Performing well'))}. |",
             f"| What is performing poorly? | {'; '.join(i.headline for i in pick('Needs attention'))}. |",
             f"| Which regions need attention? | {facts['weak_region']} ({region.loc[facts['weak_region'], 'on_time_delivery_rate']:.1%} on time for the year). |",
             f"| Which warehouses need improvement? | {', '.join(f'{n} ({v:.1%} on time)' for n, v in low_sites.items())}. {facts['slow_site']} also dispatches late in normal weeks ({site.loc[facts['slow_site'], 'late_dispatch_rate']:.1%} for the year). |",
             f"| Which partners are underperforming? | {facts['worst_partner']} ({partner.loc[facts['worst_partner'], 'on_time_delivery_rate']:.1%} on time for the year). |",
             f"| What are the main risks? | {'; '.join(i.headline for i in pick('Risk'))}. |",
             f"| What should come first? | 1. Peak capacity plan for {next(i for i in investigations if i.key == 'backlog').hot[0]}. 2. Backup carrier for the largest single-carrier lane. 3. Low-stock alerts that re-route orders. |", "",
             "The order of priorities weighs how badly customers are affected as well as money. By estimated money alone the incidents rank: "
             + ", ".join(f"{i.title.lower()} (INR {i.impact_value:,.0f})" for i in ranked) + ". Revenue and refund figures are not directly comparable with service-cost figures.", "", "## Insights", ""]
    for n, i in enumerate(items, 1):
        lines += [f"### {n}. {i.headline}", "", f"*{i.topic}*", "", f"- **Evidence:** {i.evidence}", f"- **Recommendation:** {i.recommendation}", f"- **Size:** {i.value}", f"- **Assumptions:** {i.assumption}", ""]
    (REPORTS / "business_insights.md").write_text("\n".join(lines), encoding="utf-8")
    pd.DataFrame([vars(i) for i in items]).to_csv(REPORTS / "business_insights.csv", index=False)
    log.info("wrote %d insights", len(items))
