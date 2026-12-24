-- Q01 | Latest high-value orders
-- Technique: SELECT, WHERE, ORDER BY, LIMIT
-- Business question: Which recent large orders should customer service watch most closely?
-- Interpretation: Start with orders still in Processing or Shipped status, because a delay on these costs the most goodwill.
SELECT order_id, order_date, region, net_amount, payment_method, order_status
FROM orders
WHERE is_cancelled = 0
ORDER BY order_date DESC, net_amount DESC
LIMIT 15;

-- Q02 | Order status overview
-- Technique: COUNT, window total for percentages
-- Business question: Where do all orders stand at the time of the extract?
-- Interpretation: Delivered should dominate. Processing and Shipped are only the last few days of orders, so a large share there would signal a jam.
SELECT order_status, COUNT(*) AS orders,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_orders
FROM orders
GROUP BY order_status
ORDER BY orders DESC;

-- Q03 | Revenue by product category
-- Technique: INNER JOIN, GROUP BY
-- Business question: Which categories bring in the money, and at what average order value?
-- Interpretation: Compare share of revenue with share of orders. A category with few orders but high revenue is exposed to small volume changes.
SELECT p.category, COUNT(*) AS orders, ROUND(SUM(o.net_amount)) AS revenue,
       ROUND(AVG(o.net_amount)) AS avg_order_value,
       ROUND(100.0 * SUM(o.net_amount) / SUM(SUM(o.net_amount)) OVER (), 1) AS revenue_share_pct
FROM orders o
INNER JOIN products p ON p.product_id = o.product_id
WHERE o.is_cancelled = 0
GROUP BY p.category
ORDER BY revenue DESC;

-- Q04 | Orders without a shipment
-- Technique: LEFT JOIN with IS NULL (anti-join)
-- Business question: Do any active orders have no shipment record, meaning the warehouse never received them?
-- Interpretation: Only cancelled orders should appear. Any row with is_cancelled = 0 is a system hand-off failure.
SELECT o.is_cancelled, COUNT(*) AS orders_without_shipment, ROUND(SUM(o.net_amount)) AS order_value
FROM orders o
LEFT JOIN shipments s ON s.order_id = o.order_id
WHERE s.order_id IS NULL
GROUP BY o.is_cancelled;

-- Q05 | Customers who have never ordered
-- Technique: LEFT JOIN, COUNT of a nullable column
-- Business question: How many registered customers have not ordered, by segment?
-- Interpretation: These customers are candidates for a first-order campaign. Compare the percentage between segments, not the raw count.
SELECT c.segment, COUNT(DISTINCT c.customer_id) AS customers,
       COUNT(DISTINCT c.customer_id) - COUNT(DISTINCT o.customer_id) AS never_ordered,
       ROUND(100.0 * (COUNT(DISTINCT c.customer_id) - COUNT(DISTINCT o.customer_id)) / COUNT(DISTINCT c.customer_id), 1) AS never_ordered_pct
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.customer_id
GROUP BY c.segment
ORDER BY never_ordered DESC;
