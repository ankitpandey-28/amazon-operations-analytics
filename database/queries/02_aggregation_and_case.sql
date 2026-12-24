-- Q06 | Regional scorecard
-- Technique: GROUP BY, conditional aggregation
-- Business question: How do regions compare on orders, revenue and cancellations?
-- Interpretation: Large regions lead on totals, so use AOV and cancellation rate to judge quality.
SELECT region, COUNT(*) AS orders, ROUND(SUM(net_amount) FILTER (WHERE is_cancelled = 0)) AS revenue,
       ROUND(AVG(net_amount) FILTER (WHERE is_cancelled = 0)) AS avg_order_value,
       ROUND(100.0 * AVG(is_cancelled), 2) AS cancellation_rate_pct
FROM orders
GROUP BY region
ORDER BY revenue DESC;

-- Q07 | Lanes below the on-time target
-- Technique: GROUP BY, HAVING
-- Business question: Which region and partner pairs miss the 94% on-time target over the full year with meaningful volume?
-- Interpretation: These are the lanes to raise with carriers first. HAVING removes tiny lanes whose percentages are unreliable.
SELECT f.region, f.partner_name, COUNT(*) AS shipments_due, ROUND(100.0 * AVG(f.is_on_time), 1) AS on_time_pct
FROM v_fulfilment f
CROSS JOIN reporting_params rp
WHERE f.promised_date < rp.last_week + 7
GROUP BY f.region, f.partner_name
HAVING COUNT(*) >= 300 AND AVG(f.is_on_time) < 0.94
ORDER BY on_time_pct;

-- Q08 | Delivery speed buckets
-- Technique: CASE WHEN, GROUP BY
-- Business question: How is delivery time distributed, not just on average?
-- Interpretation: The average hides the tail. The 6+ day group is what customers complain about.
SELECT CASE WHEN delivery_date - order_date <= 2 THEN '1. 0-2 days'
            WHEN delivery_date - order_date <= 3 THEN '2. 3 days'
            WHEN delivery_date - order_date <= 5 THEN '3. 4-5 days'
            ELSE '4. 6+ days' END AS delivery_bucket,
       COUNT(*) AS deliveries, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_of_deliveries,
       ROUND(100.0 * AVG(1 - is_on_time), 1) AS late_pct
FROM v_fulfilment
WHERE delivery_date IS NOT NULL
GROUP BY 1
ORDER BY 1;

-- Q09 | Cancellation reasons by payment method
-- Technique: CASE WHEN pivot
-- Business question: Do cash-on-delivery customers cancel more, and for different reasons?
-- Interpretation: A higher cash-on-delivery rate suggests lower commitment. A prepaid nudge or order confirmation could help.
SELECT payment_method, COUNT(*) AS orders, ROUND(100.0 * AVG(is_cancelled), 2) AS cancel_rate_pct,
       SUM(CASE WHEN cancel_reason = 'Changed mind' THEN 1 ELSE 0 END) AS changed_mind,
       SUM(CASE WHEN cancel_reason = 'Found better price' THEN 1 ELSE 0 END) AS better_price,
       SUM(CASE WHEN cancel_reason = 'Delivery too slow' THEN 1 ELSE 0 END) AS too_slow,
       SUM(CASE WHEN cancel_reason = 'Out of stock' THEN 1 ELSE 0 END) AS out_of_stock
FROM orders
GROUP BY payment_method
ORDER BY cancel_rate_pct DESC;

-- Q10 | Return rate and reasons by category
-- Technique: conditional aggregation on delivered orders only
-- Business question: Which categories come back most, and why?
-- Interpretation: The denominator is delivered orders. Undelivered orders cannot be returned and would understate the rate.
SELECT category, COUNT(*) AS delivered, SUM(is_returned) AS returned, ROUND(100.0 * AVG(is_returned), 2) AS return_rate_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE return_reason = 'Wrong size or fit') / NULLIF(SUM(is_returned), 0), 1) AS size_share_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE return_reason = 'Defective or damaged') / NULLIF(SUM(is_returned), 0), 1) AS defect_share_pct
FROM v_fulfilment
WHERE delivery_date IS NOT NULL
GROUP BY category
ORDER BY return_rate_pct DESC;
