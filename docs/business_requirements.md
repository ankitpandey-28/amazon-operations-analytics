# Business Requirements

> A portfolio simulation of an operations analytics role. All data is simulated and none of it comes from Amazon.

## Problem

An e-commerce operations team ships about 1,150 orders a week from 8 warehouses through 6 delivery partners to 5 regions in India. Managers see problems late, reports disagree on definitions, and the weekly review is built by hand.

## Users and the decisions they make

| User | Decision | Where to look |
|---|---|---|
| Operations head | What needs escalation this week? | WBR page 1, Executive dashboard |
| Transportation manager | Which carrier lane needs action? | WBR issues, Delivery Partner dashboard |
| Warehouse manager | Is my site keeping up? | Late dispatch and backlog, Warehouse dashboard |
| Inventory and category managers | Why are orders cancelled or returned? | Root cause analysis |
| Business analyst | Can I trust the numbers? | Data quality report |

## Requirements

| ID | Requirement | Delivered by |
|---|---|---|
| R1 | One agreed definition for each KPI | `src/kpi/`, [kpi_definitions.md](kpi_definitions.md) |
| R2 | Validate data before reporting and never delete records silently | `src/validation/`, `src/data_cleaning/` |
| R3 | A weekly review with comparison, targets, issues, owners and dates | `src/wbr/`, `reports/wbr/` |
| R4 | Explain KPI changes with evidence, and test other explanations | `src/root_cause_analysis/` |
| R5 | Self-service SQL for common questions | `database/queries/` |
| R6 | Outputs for Excel and Tableau users | `excel/`, `data/tableau_exports/` |
| R7 | Repeatable with one command | `python main.py all` |

## Targets (assumptions)

On-time delivery at least 94%, cancellations at most 4%, returns at most 8%, delivered late at most 6%, average delivery at most 3.1 days, late dispatch at most 5%, week-end backlog at most 150 orders. Change them in `config/settings.yaml`.

## Out of scope and known limits

- One year of data, so no year-on-year comparison and no proper seasonal model.
- Each order has one product line and one shipment.
- There is no data on stock levels, staffing, web traffic, contracts or margin. Investigations say when one of these is needed to confirm a cause.
- Unit costs used to size impact (INR 60 per late delivery, INR 140 per return) are placeholders.
