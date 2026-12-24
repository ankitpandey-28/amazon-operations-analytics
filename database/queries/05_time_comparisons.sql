-- Q21 | Week-over-week orders and revenue
-- Technique: LAG, date-based analysis
-- Business question: How did orders and revenue change against the previous week?
-- Interpretation: Orders and revenue moving apart means average order value changed. NULLIF protects against division by zero.
WITH weekly AS (
    SELECT order_week, COUNT(*) AS orders, SUM(net_amount) FILTER (WHERE is_cancelled = 0) AS revenue
    FROM v_fulfilment CROSS JOIN reporting_params rp
    WHERE order_week <= rp.last_week
    GROUP BY order_week
)
SELECT order_week, orders, ROUND(revenue) AS revenue,
       ROUND(100.0 * (orders - LAG(orders) OVER w) / NULLIF(LAG(orders) OVER w, 0), 1) AS orders_wow_pct,
       ROUND(100.0 * (revenue - LAG(revenue) OVER w) / NULLIF(LAG(revenue) OVER w, 0), 1) AS revenue_wow_pct
FROM weekly
WINDOW w AS (ORDER BY order_week)
ORDER BY order_week DESC;

-- Q22 | Month-over-month revenue and order value
-- Technique: DATE_TRUNC month, LAG
-- Business question: How is the business growing month over month?
-- Interpretation: Months differ in length and in sale events, so check revenue per day as well before drawing conclusions.
WITH monthly AS (
    SELECT DATE_TRUNC('month', order_date)::date AS month, COUNT(*) AS orders,
           SUM(net_amount) FILTER (WHERE is_cancelled = 0) AS revenue, COUNT(DISTINCT order_date) AS days
    FROM orders, reporting_params rp
    WHERE order_date < DATE_TRUNC('month', rp.extract_date)
    GROUP BY 1
)
SELECT month, orders, ROUND(revenue) AS revenue, ROUND(revenue / days) AS revenue_per_day,
       ROUND(100.0 * (revenue / LAG(revenue) OVER (ORDER BY month) - 1), 1) AS revenue_mom_pct
FROM monthly
ORDER BY month;

-- Q23 | Weekly on-time delivery rate with change
-- Technique: CTE, LAG, due-date cohort
-- Business question: Are we keeping the delivery promise, and is it getting better or worse?
-- Interpretation: The base is every shipment due that week, including those still undelivered. A change is in percentage points, not percent.
WITH weekly AS (
    SELECT due_week, COUNT(*) AS due, SUM(is_on_time) AS on_time, AVG(is_on_time) AS rate
    FROM v_fulfilment CROSS JOIN reporting_params rp
    WHERE due_week <= rp.last_week
    GROUP BY due_week
)
SELECT due_week, due, on_time, ROUND(100 * rate, 2) AS on_time_pct,
       ROUND(100 * (rate - LAG(rate) OVER (ORDER BY due_week)), 2) AS change_pp,
       CASE WHEN rate >= 0.94 THEN 'On target' ELSE 'Below target' END AS status
FROM weekly
ORDER BY due_week DESC;

-- Q24 | Latest week by region against the previous week
-- Technique: conditional aggregation across two periods
-- Business question: Which region drove last week's change in revenue?
-- Interpretation: Read the INR change first and the percentage second. A small region can show a large percentage on little money.
SELECT f.region,
       ROUND(SUM(net_amount) FILTER (WHERE order_week = rp.last_week)) AS this_week,
       ROUND(SUM(net_amount) FILTER (WHERE order_week = rp.last_week - 7)) AS previous_week,
       ROUND(SUM(CASE WHEN order_week = rp.last_week THEN net_amount ELSE -net_amount END)) AS change_inr,
       ROUND(100.0 * (SUM(net_amount) FILTER (WHERE order_week = rp.last_week)
                      / SUM(net_amount) FILTER (WHERE order_week = rp.last_week - 7) - 1), 1) AS change_pct
FROM v_fulfilment f CROSS JOIN reporting_params rp
WHERE is_cancelled = 0 AND order_week IN (rp.last_week, rp.last_week - 7)
GROUP BY f.region
ORDER BY change_inr;

-- Q25 | Weekday demand pattern
-- Technique: date parts, two-step aggregation
-- Business question: Which weekdays bring the most orders, for shift planning?
-- Interpretation: Staff the day after the peak as well, because most orders are dispatched the next day.
SELECT TRIM(TO_CHAR(order_date, 'Day')) AS weekday, ROUND(AVG(orders), 1) AS avg_orders, MAX(orders) AS busiest_day
FROM (SELECT order_date, COUNT(*) AS orders FROM orders GROUP BY order_date) d
GROUP BY 1, EXTRACT(ISODOW FROM order_date)
ORDER BY EXTRACT(ISODOW FROM order_date);
