# Data Quality Report

> Simulated data. The faults were planted on purpose to test the validation framework.

| Measure | Raw data | After cleaning |
|---|---:|---:|
| Total records checked | 133,438 | 133,031 |
| Valid records | 132,778 | 132,971 |
| Invalid records | 660 | 60 |
| Valid rate | 99.51% | 99.95% |
| Checks run | 38 | 38 |
| Checks failed | 10 | 1 |
| Validation status | **PASS WITH WARNINGS** | **PASS WITH WARNINGS** |

## Checks that found something (raw data)

| Check | Category | Table | Severity | Failed |
|---|---|---|---|---:|
| Duplicate order_id | Uniqueness | orders | Error | 150 |
| Non-standard region text | Validity | orders | Error | 120 |
| Missing region | Completeness | orders | Error | 85 |
| Missing customer_id | Completeness | orders | Error | 60 |
| Delivered before shipped | Consistency | shipments | Error | 55 |
| Invalid shipment status | Validity | shipments | Error | 50 |
| Negative revenue | Validity | orders | Error | 45 |
| Invalid order_date | Validity | orders | Error | 40 |
| product_id not in products | Integrity | orders | Error | 35 |
| Revenue does not match price x qty | Accuracy | orders | Error | 20 |

## What was done about it

Raw files are never modified. Removed rows are kept in `data/processed/quarantine_*.csv`.

| Problem | Action | Rows | Reasoning |
|---|---|---:|---|
| Exact duplicate order rows | Quarantined extra copies | 150 | Every column matches, so the first copy holds all the information. |
| Same order_id, different content | Quarantined all copies | 0 | There is no basis for choosing which version is right. |
| Invalid order_date | Quarantined | 40 | The order cannot be placed in a reporting week, and guessing would distort trends. |
| product_id not in product master | Quarantined | 35 | Breaks the foreign key and cannot be assigned to a category. |
| Region with odd case or spaces | Standardised text | 120 | Formatting only; the meaning is clear. |
| Missing region | Filled from customer master | 85 | Orders ship to the customer's registered region in this data model. |
| Negative or mismatched net_amount | Recalculated | 65 | net = quantity x unit_price x (1 - discount), and all inputs are present. |
| Missing customer_id | Kept, left blank | 60 | The order and revenue are real. Only customer-level analysis excludes it. |
| Delivery date before ship date | Quarantined shipment and its order | 55 | The true date is unknown. Keeping only the order would create a false backlog item. |
| Shipment of a quarantined order | Quarantined | 72 | Keeps both tables consistent with each other. |
| Invalid shipment status | Derived from dates | 50 | Ship and delivery dates determine the status completely. |

**Effect on reporting:** 130 distinct orders (0.22%) are excluded from KPIs. Their recorded value is INR 310,433.

## Unexpected KPI movements

Weeks more than 3 standard deviations from the trailing 8-week mean. These are prompts to check, not errors.

| Week starting | KPI | Value | Trailing mean | Z-score |
|---|---|---:|---:|---:|
| 2026-05-04 | orders | 1,411.000 | 1,021.750 | +14.1 |
| 2026-07-13 | orders | 1,152.000 | 1,055.500 | +4.2 |
| 2026-07-20 | orders | 1,613.000 | 1,066.250 | +13.2 |
| 2026-09-28 | orders | 1,618.000 | 1,062.125 | +12.1 |
| 2026-05-04 | revenue | 2,696,964.750 | 2,156,982.013 | +5.4 |
| 2026-07-20 | revenue | 3,046,316.150 | 2,278,719.906 | +4.0 |
| 2026-09-28 | revenue | 3,275,151.000 | 2,221,759.544 | +6.2 |
| 2026-03-02 | on_time_delivery_rate | 0.907 | 0.945 | -9.8 |
| 2026-03-09 | on_time_delivery_rate | 0.852 | 0.940 | -6.3 |
| 2026-10-26 | on_time_delivery_rate | 0.884 | 0.951 | -21.5 |
| 2026-11-02 | on_time_delivery_rate | 0.852 | 0.943 | -3.8 |
| 2026-03-23 | cancellation_rate | 0.023 | 0.031 | -4.4 |
| 2026-03-30 | cancellation_rate | 0.041 | 0.030 | +3.4 |
| 2026-06-08 | cancellation_rate | 0.076 | 0.031 | +10.2 |
| 2026-11-09 | cancellation_rate | 0.044 | 0.032 | +3.2 |
| 2026-04-13 | return_rate | 0.076 | 0.059 | +6.7 |
| 2026-04-20 | return_rate | 0.115 | 0.062 | +8.3 |
| 2026-04-20 | backlog_orders | 124.000 | 96.750 | +4.8 |
| 2026-07-20 | backlog_orders | 146.000 | 100.125 | +5.6 |
| 2026-09-28 | backlog_orders | 150.000 | 95.125 | +4.4 |
| 2026-10-19 | backlog_orders | 240.000 | 112.000 | +4.1 |
| 2026-10-26 | backlog_orders | 330.000 | 131.375 | +3.8 |
