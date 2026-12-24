-- Q11 | Products selling above their category average
-- Technique: correlated subquery
-- Business question: Which products earn well above the average for their own category?
-- Interpretation: Protect stock for these items. They are compared with their own category, so cheap categories are represented fairly.
WITH product_sales AS (   -- aggregate once, so the subquery below stays cheap
    SELECT p.category, p.product_id, p.product_name, SUM(o.net_amount) AS revenue
    FROM orders o JOIN products p USING (product_id)
    WHERE o.is_cancelled = 0
    GROUP BY p.category, p.product_id, p.product_name
)
SELECT x.category, x.product_id, x.product_name, ROUND(x.revenue) AS revenue
FROM product_sales x
WHERE x.revenue > 1.9 * (SELECT AVG(y.revenue) FROM product_sales y WHERE y.category = x.category)
ORDER BY x.category, revenue DESC;

-- Q12 | Customers with repeated late deliveries
-- Technique: subquery with IN and HAVING
-- Business question: Which customers had three or more late deliveries and are at risk of leaving?
-- Interpretation: Use this list for goodwill outreach. Value shows whom to contact first.
SELECT c.customer_id, c.segment, c.region, COUNT(o.order_id) AS orders, ROUND(SUM(o.net_amount)) AS lifetime_value
FROM customers c
JOIN orders o ON o.customer_id = c.customer_id AND o.is_cancelled = 0
WHERE c.customer_id IN (SELECT o2.customer_id
                        FROM orders o2 JOIN shipments s2 ON s2.order_id = o2.order_id
                        WHERE s2.delivery_date > s2.promised_date
                        GROUP BY o2.customer_id
                        HAVING COUNT(*) >= 3)
GROUP BY c.customer_id, c.segment, c.region
ORDER BY lifetime_value DESC
LIMIT 20;

-- Q13 | Warehouse scorecard
-- Technique: CTE
-- Business question: Which warehouses are slow to dispatch, separate from any carrier delay?
-- Interpretation: Late dispatch belongs to the warehouse, transit days belong to the carrier. High late dispatch with normal transit means the fix is inside the building.
WITH shipped AS (
    SELECT warehouse_name, ship_date - order_date AS dispatch_days, delivery_date - ship_date AS transit_days
    FROM v_fulfilment
    WHERE ship_date IS NOT NULL
)
SELECT warehouse_name, COUNT(*) AS dispatched, ROUND(AVG(dispatch_days), 2) AS avg_dispatch_days,
       ROUND(100.0 * AVG(CASE WHEN dispatch_days > 1 THEN 1 ELSE 0 END), 2) AS late_dispatch_pct,
       ROUND(AVG(transit_days), 2) AS avg_transit_days
FROM shipped
GROUP BY warehouse_name
ORDER BY late_dispatch_pct DESC;

-- Q14 | New and repeat customer revenue
-- Technique: chained CTEs
-- Business question: How much monthly revenue comes from first orders and how much from repeat orders?
-- Interpretation: The data begins in December 2025, so early months count every customer as new. Only the later trend is meaningful.
WITH firsts AS (
    SELECT customer_id, MIN(order_date) AS first_order FROM orders WHERE is_cancelled = 0 AND customer_id IS NOT NULL GROUP BY customer_id
), tagged AS (
    SELECT DATE_TRUNC('month', o.order_date)::date AS month, o.net_amount,
           CASE WHEN o.order_date = f.first_order THEN 'new' ELSE 'repeat' END AS kind
    FROM orders o JOIN firsts f USING (customer_id)
    WHERE o.is_cancelled = 0
)
SELECT month, ROUND(SUM(net_amount) FILTER (WHERE kind = 'new')) AS new_revenue,
       ROUND(SUM(net_amount) FILTER (WHERE kind = 'repeat')) AS repeat_revenue,
       ROUND(100.0 * SUM(net_amount) FILTER (WHERE kind = 'repeat') / SUM(net_amount), 1) AS repeat_share_pct
FROM tagged
GROUP BY month
ORDER BY month;

-- Q15 | Week-end backlog history
-- Technique: CTE with generate_series, point-in-time join
-- Business question: How many orders were waiting for dispatch at each Sunday close?
-- Interpretation: Backlog is a snapshot, so never add weeks together. Orders older than one day are the real problem.
WITH weeks AS (
    SELECT g::date AS week_start, g::date + 6 AS week_close
    FROM reporting_params rp, generate_series(rp.last_week - 77, rp.last_week, INTERVAL '7 days') g
)
SELECT w.week_start, COUNT(f.order_id) AS backlog_orders,
       COUNT(f.order_id) FILTER (WHERE w.week_close - f.order_date > 1) AS older_than_1_day
FROM weeks w
LEFT JOIN v_fulfilment f
       ON f.order_date <= w.week_close
      AND (f.cancel_date IS NULL OR f.cancel_date > w.week_close)
      AND (f.ship_date IS NULL OR f.ship_date > w.week_close)
GROUP BY w.week_start
ORDER BY w.week_start;
