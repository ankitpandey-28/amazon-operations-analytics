# Tableau Development Guide

**Status:** built and opened in Tableau Public 2025.1. Not published. The workbook is `tableau/operations_dashboards.twbx`, with all data inside. `python main.py reports` rebuilds it (`src/reporting/tableau_workbook.py`), which **overwrites any edits you made in that file**. Save your own version under another name.

The rest of this guide explains each dashboard and how to rebuild it by hand, which is the best preparation for interview questions. The finished workbook leaves out a few optional items described below: the map, week-over-week tiles, date range and sale event filters, and the Enough Volume filter.

## Publish it (your decision)

Published workbooks are public. Check that you are comfortable with that first.

1. Open the workbook and look through all six tabs.
2. **File > Save to Tableau Public As**, then sign in or create a free account.
3. Open the link it gives you, test the filters, then add the link to your README and CV.

## Rebuild it by hand: setup

1. Install Tableau Public (free). Workbooks saved from it can be public, which is fine here because the data is simulated.
2. **Connect > Text file** and pick a file from `data/tableau_exports/`. Tableau Public asks you to create an **extract** for each source before saving. Use one data source per dashboard. Do not join them, because they have different levels of detail.
3. Check that `week_start` is a Date. Use it as **Exact Date, continuous** on trend lines.
4. Fixed size 1300 x 760. Font: Tableau Book or Arial.

| Use | Colour |
|---|---|
| Main series | `#257de0` |
| Context | `#b9bec5` |
| Missed target | `#dc3c3d` |
| On target | `#0aac23` |

Never show good or bad by colour alone. Add a label or an arrow. Put "Simulated data" in every title.

## The one rule that matters

**Never use AVG on a rate.** The files hold numerators and denominators so Tableau can divide after adding up. These calculated fields stay correct under any filter:

```text
On-Time Rate        SUM([on_time]) / SUM([due])
Cancellation Rate   SUM([cancelled]) / SUM([orders])
Return Rate         SUM([returned]) / SUM([delivered_mature])
Delivered Late %    SUM([late_delivered]) / SUM([delivered])
Avg Delivery Days   SUM([delivery_days]) / SUM([delivered])
Avg Transit Days    SUM([transit_days]) / SUM([delivered])
Late Dispatch Rate  SUM([late_dispatch]) / SUM([dispatched])
AOV                 SUM([revenue]) / SUM([net_orders])
```

Backlog is a snapshot, so do not add weeks together. For one week use `SUM([backlog_orders])` with a week filter. For a period use:

```text
Avg Week-End Backlog   SUM([backlog_orders]) / COUNTD([week_start])
```

Shared helper fields:

```text
Is Latest Week      [week_start] = {MAX([week_start])}
Is Previous Week    [week_start] = DATEADD('week', -1, {MAX([week_start])})
Revenue This Week   SUM(IF [Is Latest Week] THEN [revenue] END)
Revenue Last Week   SUM(IF [Is Previous Week] THEN [revenue] END)
Revenue WoW         [Revenue This Week] / [Revenue Last Week] - 1
On-Time Status      IF [On-Time Rate] >= 0.94 THEN "On target" ELSE "Missed target" END
```

`Return Rate` is blank for the latest week because its return window is still open. Leave it blank.

## 1. Executive KPI Dashboard

![Tableau dashboard](images/tableau_executive.png)

| Item | Detail |
|---|---|
| File | `1_executive_kpi.csv` (one row per week) |
| Questions answered | Are we healthy this week? Is anything drifting? |
| Charts | 6 KPI tiles (text), 4 line charts |
| Dimensions | `week_start`, `sale_event` |
| Measures | Revenue, orders, on-time rate, cancellation rate, return rate, backlog |
| Filters | Date range, sale event |
| Calculated fields | Rates above, plus This Week, Last Week and WoW for each tile |
| Layout | Tiles in one row on top, 2 x 2 lines below. Reference line from the `target_...` columns |

## 2. Regional Performance Dashboard

![Tableau dashboard](images/tableau_regional.png)

| Item | Detail |
|---|---|
| File | `2_regional_performance.csv` (week x region x category) |
| Questions answered | Which region needs attention? Is it one category or all? |
| Charts | Revenue bars, on-time bars with target line, region by week heat map, category bars. Optional symbol map from `latitude` and `longitude` |
| Dimensions | `region`, `category`, `week_start` |
| Measures | Revenue, orders, on-time rate, cancellation rate, return rate |
| Filters | Category, date range. Use region bars as a filter action |
| Calculated fields | `Revenue Share = SUM([revenue]) / TOTAL(SUM([revenue]))` |
| Layout | Bars on top, heat map lower left, category lower right |

The map points are one representative city for each region, not exact locations. On the map, set both fields to AVG, not SUM.

## 3. Warehouse Performance Dashboard

![Tableau dashboard](images/tableau_warehouse.png)

| Item | Detail |
|---|---|
| File | `3_warehouse_performance.csv` (week x warehouse) |
| Questions answered | Which site is slow? Is a queue building up? |
| Charts | Late dispatch bars, on-time bars, backlog lines, warehouse by week heat map |
| Dimensions | `warehouse_name`, `week_start` |
| Measures | Late dispatch rate, on-time rate, backlog, dispatched |
| Filters | Warehouse, date range |
| Calculated fields | `Share of Misses Leaving Late = SUM([missed_late_dispatch]) / (SUM([due]) - SUM([on_time]))` |
| Layout | Bars on top, backlog lower left with one highlighted site and the rest grey, heat map lower right |

If Share of Misses Leaving Late is above 50%, the problem is in the warehouse and not with the carrier.

## 4. Delivery Partner Dashboard

![Tableau dashboard](images/tableau_partner.png)

| Item | Detail |
|---|---|
| File | `4_delivery_partner.csv` (week x partner x region) |
| Questions answered | Which partner is underperforming, and on which lanes? |
| Charts | On-time bars, volume bars, partner by week heat map, lowest lanes |
| Dimensions | `partner_name`, `region`, `week_start` |
| Measures | On-time rate, shipments due, delivered late %, transit days |
| Filters | Region, partner, date range |
| Calculated fields | `Lane = [region] + " / " + [partner_name]`, `Enough Volume = SUM([due]) >= 40` (use as a filter) |
| Layout | Comparison on top, detail below |

Compare partners inside one region. A partner that serves harder regions looks worse in the total.

## 5. Weekly Business Review Dashboard

![Tableau dashboard](images/tableau_wbr.png)

| Item | Detail |
|---|---|
| File | `5_weekly_business_review.csv` (week x KPI) |
| Questions answered | What changed this week, and did we meet targets? |
| Charts | Scorecard table, trend lines |
| Dimensions | `week_label`, `kpi`, `status`, `trend` |
| Measures | `this_week`, `last_week`, `change`, `target` |
| Filters | `week_label` (single value), applied to the scorecard only |
| Calculated fields | `Arrow = IF ATTR([trend]) = "Improving" THEN "▲ better" ELSEIF ATTR([trend]) = "Declining" THEN "▼ worse" ELSE "● stable" END` |
| Layout | Scorecard on top, two 13-week trends below |

KPIs have different units, so one number format does not fit all. Make a text field for each unit, or split the scorecard into a rate sheet and a count sheet. Here `this_week` is already final, so use it with a single week selected and do not add it up.

## 6. Root Cause Analysis Dashboard

![Tableau dashboard](images/tableau_rca.png)

| Item | Detail |
|---|---|
| File | `6_root_cause_analysis.csv` (investigation x dimension x segment) |
| Questions answered | Which segment explains the change? |
| Charts | Contribution bars, baseline and focus comparison |
| Dimensions | `investigation`, `dimension`, `segment`, `is_driver` |
| Measures | `share_of_change`, `contribution`, `baseline_value`, `focus_value` |
| Filters | `investigation` and `dimension`, single value each. Both are required, because mixing dimensions counts the same change more than once |
| Calculated fields | `Bar Colour = IF [is_driver] THEN "Driver" ELSE "Other" END` |
| Layout | Investigation and dimension pickers on top, contribution bars, then baseline and focus period side by side. Choose `main segments` to see the isolated driver in red |

## Before you publish

- [ ] Totals match the Excel workbook for the same week
- [ ] No rate uses AVG
- [ ] Every title says the data is simulated
- [ ] Filters do not break the reference lines
- [ ] Only then add the public link to your README and CV
