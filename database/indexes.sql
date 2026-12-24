-- PostgreSQL indexes primary keys and UNIQUE columns itself, but NOT foreign keys.
-- These cover the joins, date filters and group-bys used by the business queries.
SET search_path TO ops;
CREATE INDEX idx_orders_date        ON orders (order_date);
CREATE INDEX idx_orders_region_date ON orders (region, order_date);
CREATE INDEX idx_orders_customer    ON orders (customer_id);
CREATE INDEX idx_orders_product     ON orders (product_id);
CREATE INDEX idx_orders_warehouse   ON orders (warehouse_id, order_date);
CREATE INDEX idx_ship_promised      ON shipments (promised_date);
CREATE INDEX idx_ship_delivery      ON shipments (delivery_date);
CREATE INDEX idx_ship_partner       ON shipments (partner_id, promised_date);
CREATE INDEX idx_ship_warehouse     ON shipments (warehouse_id, ship_date);
-- Partial index: only the few undelivered rows, which is what backlog screens look up.
CREATE INDEX idx_ship_open          ON shipments (promised_date) WHERE delivery_date IS NULL;
