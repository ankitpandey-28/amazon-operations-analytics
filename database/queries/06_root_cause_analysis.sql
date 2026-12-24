-- The date ranges below are the periods the Python engine detected (see docs/root_cause_analysis.md).

-- Q26 | RCA 1: who caused the on-time delivery drop
-- Technique: two-period comparison, conditional aggregation
-- Business question: Which region and partner lanes explain the on-time drop in March 2026?
-- Interpretation: extra_misses is the number of late parcels above the lane's own baseline. One lane should stand far above the rest.
WITH lanes AS (
    SELECT region, partner_name,
           AVG(is_on_time) FILTER (WHERE due_week BETWEEN '2026-02-02' AND '2026-02-23') AS base_rate,
           AVG(is_on_time) FILTER (WHERE due_week BETWEEN '2026-03-02' AND '2026-03-16') AS focus_rate,
           COUNT(*)        FILTER (WHERE due_week BETWEEN '2026-03-02' AND '2026-03-16') AS focus_due
    FROM v_fulfilment
    WHERE due_week IS NOT NULL          -- cancelled orders were never due
    GROUP BY region, partner_name
)
SELECT region, partner_name, focus_due, ROUND(100 * base_rate, 1) AS base_pct, ROUND(100 * focus_rate, 1) AS focus_pct,
       ROUND((base_rate - focus_rate) * focus_due) AS extra_misses
FROM lanes
ORDER BY extra_misses DESC
LIMIT 10;

-- Q27 | RCA 2: what drove cancellations up
-- Technique: two-period comparison with reason split
-- Business question: Which warehouse and category pairs drove the June 2026 cancellation spike, and was stock the reason?
-- Interpretation: If out_of_stock makes up most of the cancellations in the top rows, the fix is inventory rather than pricing or service.
WITH pairs AS (
    SELECT warehouse_name, category,
           AVG(is_cancelled) FILTER (WHERE order_week BETWEEN '2026-05-11' AND '2026-06-01') AS base_rate,
           AVG(is_cancelled) FILTER (WHERE order_week BETWEEN '2026-06-08' AND '2026-06-22') AS focus_rate,
           COUNT(*) FILTER (WHERE order_week BETWEEN '2026-06-08' AND '2026-06-22') AS focus_orders,
           COUNT(*) FILTER (WHERE order_week BETWEEN '2026-06-08' AND '2026-06-22' AND is_cancelled = 1) AS cancelled,
           COUNT(*) FILTER (WHERE order_week BETWEEN '2026-06-08' AND '2026-06-22' AND cancel_reason = 'Out of stock') AS out_of_stock
    FROM v_fulfilment
    GROUP BY warehouse_name, category
)
SELECT warehouse_name, category, focus_orders, ROUND(100 * base_rate, 1) AS base_pct, ROUND(100 * focus_rate, 1) AS focus_pct, cancelled, out_of_stock
FROM pairs
WHERE focus_orders >= 40
ORDER BY (focus_rate - base_rate) * focus_orders DESC
LIMIT 10;

-- Q28 | RCA 3: which returns increased
-- Technique: CASE period label, GROUP BY
-- Business question: Which category and reason explain the higher return rate in April 2026?
-- Interpretation: Rates use delivered orders as the base. A rise in one reason and one category points to the product, not to delivery.
WITH labelled AS (
    SELECT category, is_returned, return_reason,
           CASE WHEN delivery_week BETWEEN '2026-03-16' AND '2026-04-06' THEN 'base'
                WHEN delivery_week BETWEEN '2026-04-13' AND '2026-04-27' THEN 'focus' END AS period
    FROM v_fulfilment
    WHERE delivery_date IS NOT NULL
)
SELECT category,
       ROUND(100 * AVG(is_returned) FILTER (WHERE period = 'base'), 1) AS base_pct,
       ROUND(100 * AVG(is_returned) FILTER (WHERE period = 'focus'), 1) AS focus_pct,
       COUNT(*) FILTER (WHERE period = 'focus' AND return_reason = 'Wrong size or fit') AS focus_size_returns,
       COUNT(*) FILTER (WHERE period = 'focus' AND return_reason = 'Defective or damaged') AS focus_defect_returns
FROM labelled
WHERE period IS NOT NULL
GROUP BY category
ORDER BY AVG(is_returned) FILTER (WHERE period = 'focus') - AVG(is_returned) FILTER (WHERE period = 'base') DESC;

-- Q29 | RCA 4: where revenue was lost
-- Technique: CTE, per-week normalisation, additive contribution
-- Business question: Which region and category pairs explain the revenue decline in late August 2026?
-- Interpretation: Periods have different lengths, so values are per week. Contributions add up to the total change.
WITH cells AS (
    SELECT region, category,
           SUM(net_amount) FILTER (WHERE order_week BETWEEN '2026-07-27' AND '2026-08-17') / 4 AS base_weekly,
           SUM(net_amount) FILTER (WHERE order_week BETWEEN '2026-08-24' AND '2026-09-07') / 3 AS focus_weekly
    FROM v_fulfilment
    WHERE is_cancelled = 0
    GROUP BY region, category
)
SELECT region, category, ROUND(base_weekly) AS base_weekly, ROUND(focus_weekly) AS focus_weekly,
       ROUND(focus_weekly - base_weekly) AS change_inr,
       ROUND(100 * (focus_weekly - base_weekly) / SUM(focus_weekly - base_weekly) OVER (), 1) AS share_of_change_pct
FROM cells
ORDER BY change_inr
LIMIT 10;

-- Q30 | RCA 5: which warehouse built up the backlog
-- Technique: orders in versus orders out, scalar subqueries
-- Business question: In the worst backlog week, which warehouse received more orders than it could dispatch?
-- Interpretation: out_vs_in_pct well below 100 means the queue is growing. Similar demand at other sites rules out volume as the only cause.
SELECT w.warehouse_name,
       (SELECT COUNT(*) FROM v_fulfilment f WHERE f.warehouse_id = w.warehouse_id AND f.is_cancelled = 0
         AND f.order_date BETWEEN '2026-10-26' AND '2026-11-01') AS orders_in,
       (SELECT COUNT(*) FROM v_fulfilment f WHERE f.warehouse_id = w.warehouse_id
         AND f.ship_date BETWEEN '2026-10-26' AND '2026-11-01') AS orders_out,
       ROUND(100.0 * (SELECT COUNT(*) FROM v_fulfilment f WHERE f.warehouse_id = w.warehouse_id AND f.ship_date BETWEEN '2026-10-26' AND '2026-11-01')
             / (SELECT COUNT(*) FROM v_fulfilment f WHERE f.warehouse_id = w.warehouse_id AND f.is_cancelled = 0
                AND f.order_date BETWEEN '2026-10-26' AND '2026-11-01'), 1) AS out_vs_in_pct
FROM warehouses w
ORDER BY out_vs_in_pct;
