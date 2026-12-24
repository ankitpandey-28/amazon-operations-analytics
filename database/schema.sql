-- E-commerce operations schema (PostgreSQL). SIMULATED data.
-- Star-like design: orders and shipments are facts, the other four tables are dimensions.
DROP SCHEMA IF EXISTS ops CASCADE;
CREATE SCHEMA ops;
SET search_path TO ops;

CREATE TABLE customers (
    customer_id   VARCHAR(10) PRIMARY KEY,
    customer_name VARCHAR(60) NOT NULL,
    segment       VARCHAR(20) NOT NULL,
    city          VARCHAR(40) NOT NULL,
    region        VARCHAR(10) NOT NULL CHECK (region IN ('North','South','East','West','Central')),
    signup_date   DATE        NOT NULL
);

CREATE TABLE products (
    product_id   VARCHAR(10)   PRIMARY KEY,
    product_name VARCHAR(80)   NOT NULL,
    category     VARCHAR(30)   NOT NULL,
    subcategory  VARCHAR(30)   NOT NULL,
    list_price   NUMERIC(10,2) NOT NULL CHECK (list_price > 0),
    unit_cost    NUMERIC(10,2) NOT NULL CHECK (unit_cost > 0)
);

CREATE TABLE warehouses (
    warehouse_id   VARCHAR(6)  PRIMARY KEY,
    warehouse_name VARCHAR(40) NOT NULL,
    city           VARCHAR(40) NOT NULL,
    region         VARCHAR(10) NOT NULL
);

CREATE TABLE delivery_partners (
    partner_id   VARCHAR(6)  PRIMARY KEY,
    partner_name VARCHAR(40) NOT NULL,
    service_type VARCHAR(20) NOT NULL
);

CREATE TABLE orders (
    order_id        VARCHAR(10)   PRIMARY KEY,
    customer_id     VARCHAR(10)   REFERENCES customers,      -- nullable: 60 orders arrived without one
    product_id      VARCHAR(10)   NOT NULL REFERENCES products,
    warehouse_id    VARCHAR(6)    NOT NULL REFERENCES warehouses,
    region          VARCHAR(10)   NOT NULL,                  -- delivery region
    order_date      DATE          NOT NULL,
    quantity        SMALLINT      NOT NULL CHECK (quantity > 0),
    unit_price      NUMERIC(10,2) NOT NULL,
    discount_pct    NUMERIC(4,2)  NOT NULL CHECK (discount_pct BETWEEN 0 AND 1),
    gross_amount    NUMERIC(12,2) NOT NULL,
    discount_amount NUMERIC(12,2) NOT NULL,
    net_amount      NUMERIC(12,2) NOT NULL CHECK (net_amount >= 0),
    payment_method  VARCHAR(20)   NOT NULL,
    is_cancelled    SMALLINT      NOT NULL CHECK (is_cancelled IN (0,1)),
    cancel_date     DATE,
    cancel_reason   VARCHAR(40),
    is_returned     SMALLINT      NOT NULL CHECK (is_returned IN (0,1)),
    return_date     DATE,
    return_reason   VARCHAR(40),
    order_status    VARCHAR(15)   NOT NULL,
    CHECK ((is_cancelled = 1) = (cancel_date IS NOT NULL))
);

CREATE TABLE shipments (
    shipment_id     VARCHAR(10)   PRIMARY KEY,
    order_id        VARCHAR(10)   NOT NULL UNIQUE REFERENCES orders,   -- one shipment per order
    warehouse_id    VARCHAR(6)    NOT NULL REFERENCES warehouses,
    partner_id      VARCHAR(6)    NOT NULL REFERENCES delivery_partners,
    promised_date   DATE          NOT NULL,
    ship_date       DATE,
    delivery_date   DATE,
    shipment_status VARCHAR(15)   NOT NULL CHECK (shipment_status IN ('Pending','In Transit','Delivered')),
    shipping_cost   NUMERIC(8,2)  NOT NULL,
    CHECK (delivery_date >= ship_date)
);

-- One-row table so queries never hard-code "today". Filled from config/settings.yaml on load.
CREATE TABLE reporting_params (
    last_week    DATE NOT NULL,   -- Monday of the last complete reporting week
    extract_date DATE NOT NULL,   -- date of the data snapshot
    CHECK (EXTRACT(ISODOW FROM last_week) = 1)
);

-- Order-level view used by many queries. LEFT JOIN keeps cancelled orders, which have no shipment.
CREATE VIEW v_fulfilment AS
SELECT o.order_id, o.region, o.warehouse_id, w.warehouse_name, p.category, p.subcategory,
       s.partner_id, dp.partner_name, o.order_date, o.is_cancelled, o.cancel_date, o.cancel_reason,
       o.is_returned, o.return_reason, o.net_amount, o.quantity,
       s.promised_date, s.ship_date, s.delivery_date,
       DATE_TRUNC('week', o.order_date)::date    AS order_week,
       DATE_TRUNC('week', s.promised_date)::date AS due_week,
       DATE_TRUNC('week', s.delivery_date)::date AS delivery_week,
       CASE WHEN s.delivery_date <= s.promised_date THEN 1 ELSE 0 END AS is_on_time
FROM orders o
JOIN products p             ON p.product_id = o.product_id
JOIN warehouses w           ON w.warehouse_id = o.warehouse_id
LEFT JOIN shipments s       ON s.order_id = o.order_id
LEFT JOIN delivery_partners dp ON dp.partner_id = s.partner_id;
