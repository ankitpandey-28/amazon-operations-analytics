-- Q16 | Top three products in each category
-- Technique: RANK, CTE
-- Business question: What are the three best sellers in every category?
-- Interpretation: RANK leaves a gap after ties (1, 1, 3). A top-3 filter can therefore return fewer distinct ranks, but never hides a tied product.
WITH sales AS (
    SELECT p.category, p.product_name, SUM(o.net_amount) AS revenue,
           RANK() OVER (PARTITION BY p.category ORDER BY SUM(o.net_amount) DESC) AS revenue_rank
    FROM orders o JOIN products p USING (product_id)
    WHERE o.is_cancelled = 0
    GROUP BY p.category, p.product_name
)
SELECT category, revenue_rank, product_name, ROUND(revenue) AS revenue
FROM sales
WHERE revenue_rank <= 3
ORDER BY category, revenue_rank;

-- Q17 | Partner ranking inside each region
-- Technique: DENSE_RANK compared with RANK
-- Business question: Who is the best and worst delivery partner in every region?
-- Interpretation: Comparing inside a region is fair because all partners face the same distances. DENSE_RANK has no gaps after ties.
WITH lane AS (
    SELECT f.region, f.partner_name, COUNT(*) AS due, ROUND(100.0 * AVG(f.is_on_time), 1) AS on_time_pct
    FROM v_fulfilment f CROSS JOIN reporting_params rp
    WHERE f.promised_date < rp.last_week + 7
    GROUP BY f.region, f.partner_name
)
SELECT region, partner_name, due, on_time_pct,
       DENSE_RANK() OVER (PARTITION BY region ORDER BY on_time_pct DESC) AS dense_rank,
       RANK()       OVER (PARTITION BY region ORDER BY on_time_pct DESC) AS rank
FROM lane
ORDER BY region, dense_rank, partner_name;

-- Q18 | Running revenue within each month
-- Technique: SUM() OVER with a frame
-- Business question: How does revenue build up day by day through the current month?
-- Interpretation: Compare the running total with the month's plan to see early whether the month is on track.
SELECT order_date, ROUND(SUM(net_amount)) AS day_revenue,
       ROUND(SUM(SUM(net_amount)) OVER (PARTITION BY DATE_TRUNC('month', order_date) ORDER BY order_date
                                        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)) AS month_to_date
FROM orders, reporting_params rp
WHERE is_cancelled = 0 AND order_date >= DATE_TRUNC('month', rp.last_week) AND order_date < rp.last_week + 7
GROUP BY order_date
ORDER BY order_date;

-- Q19 | Four-week moving average of orders
-- Technique: AVG() OVER with ROWS frame
-- Business question: What is the underlying demand trend once weekly noise is smoothed?
-- Interpretation: When a week is far from its moving average, look for a sale event or a data problem before calling it a trend.
SELECT order_week, COUNT(*) AS orders,
       ROUND(AVG(COUNT(*)) OVER (ORDER BY order_week ROWS BETWEEN 3 PRECEDING AND CURRENT ROW)) AS moving_avg_4w
FROM v_fulfilment CROSS JOIN reporting_params rp
WHERE order_week <= rp.last_week
GROUP BY order_week
ORDER BY order_week;

-- Q20 | Pareto of product revenue
-- Technique: NTILE and cumulative share
-- Business question: Do a small number of products bring in most of the revenue?
-- Interpretation: If the first two deciles hold far more than 20% of revenue, stock-outs on those items matter most.
WITH product_sales AS (
    SELECT product_id, SUM(net_amount) AS revenue FROM orders WHERE is_cancelled = 0 GROUP BY product_id
), deciles AS (
    SELECT revenue, NTILE(10) OVER (ORDER BY revenue DESC) AS decile FROM product_sales
)
SELECT decile, COUNT(*) AS products, ROUND(SUM(revenue)) AS revenue,
       ROUND(100.0 * SUM(SUM(revenue)) OVER (ORDER BY decile) / SUM(SUM(revenue)) OVER (), 1) AS cumulative_share_pct
FROM deciles
GROUP BY decile
ORDER BY decile;
