"""Cleaning rules. Repair when the right value can be derived; otherwise quarantine. Never drop silently."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.common.config import PROCESSED, TABLES, get_logger
from src.validation.validator import DATES, REGIONS, SHIPMENT_STATUSES, expected_net, parse_date

log = get_logger("clean")


def clean(raw: dict[str, pd.DataFrame]) -> tuple[dict, dict, pd.DataFrame]:
    """Return (clean tables, quarantined rows, cleaning log). The input is not modified."""
    data = {k: v.copy() for k, v in raw.items()}
    orders, shipments = data["orders"], data["shipments"]
    held, actions = {"orders": [], "shipments": []}, []

    def note(problem, action, rows, reasoning):
        actions.append((problem, action, int(rows), reasoning))

    def quarantine(table, frame, mask, reason):
        held[table].append(frame[mask].assign(quarantine_reason=reason))
        return frame[~mask]

    # --- orders: rows we cannot trust
    dup = orders.duplicated()
    orders = quarantine("orders", orders, dup, "Exact duplicate row")
    note("Exact duplicate order rows", "Quarantined extra copies", dup.sum(), "Every column matches, so the first copy holds all the information.")
    conflict = orders["order_id"].duplicated(keep=False)
    orders = quarantine("orders", orders, conflict, "Conflicting duplicate order_id")
    note("Same order_id, different content", "Quarantined all copies", conflict.sum(), "There is no basis for choosing which version is right.")
    bad_date = parse_date(orders["order_date"]).isna()
    orders = quarantine("orders", orders, bad_date, "Invalid order date")
    note("Invalid order_date", "Quarantined", bad_date.sum(), "The order cannot be placed in a reporting week, and guessing would distort trends.")
    orphan = ~orders["product_id"].isin(data["products"]["product_id"])
    orders = quarantine("orders", orders, orphan, "Unknown product_id")
    note("product_id not in product master", "Quarantined", orphan.sum(), "Breaks the foreign key and cannot be assigned to a category.")

    # --- orders: repairs with a deterministic answer
    orders = orders.copy()
    tidy = orders["region"].str.strip().str.title()
    changed = orders["region"].notna() & (tidy != orders["region"])
    orders["region"] = tidy
    note("Region with odd case or spaces", "Standardised text", changed.sum(), "Formatting only; the meaning is clear.")
    gap = ~orders["region"].isin(REGIONS)
    orders.loc[gap, "region"] = orders.loc[gap, "customer_id"].map(data["customers"].set_index("customer_id")["region"])
    note("Missing region", "Filled from customer master", gap.sum(), "Orders ship to the customer's registered region in this data model.")
    still = orders["region"].isna()
    orders = quarantine("orders", orders, still, "Region cannot be recovered").copy()
    if still.any():
        note("Region missing and customer unknown", "Quarantined", still.sum(), "No source to recover the region from.")
    wrong = (orders["net_amount"] - expected_net(orders)).abs() > 0.02
    orders.loc[wrong, "net_amount"] = expected_net(orders)[wrong]
    note("Negative or mismatched net_amount", "Recalculated", wrong.sum(), "net = quantity x unit_price x (1 - discount), and all inputs are present.")
    note("Missing customer_id", "Kept, left blank", orders["customer_id"].isna().sum(), "The order and revenue are real. Only customer-level analysis excludes it.")

    # --- shipments
    ship, deliver = parse_date(shipments["ship_date"]), parse_date(shipments["delivery_date"])
    reversed_ = deliver < ship
    bad_ids = shipments.loc[reversed_, "order_id"]
    shipments = quarantine("shipments", shipments, reversed_, "Delivered before shipped")
    paired = orders["order_id"].isin(bad_ids)
    orders = quarantine("orders", orders, paired, "Its shipment has impossible dates")
    note("Delivery date before ship date", "Quarantined shipment and its order", reversed_.sum(),
         "The true date is unknown. Keeping only the order would create a false backlog item.")
    orphan = ~shipments["order_id"].isin(orders["order_id"])
    shipments = quarantine("shipments", shipments, orphan, "Parent order quarantined").copy()
    note("Shipment of a quarantined order", "Quarantined", orphan.sum(), "Keeps both tables consistent with each other.")
    bad_status = ~shipments["shipment_status"].isin(SHIPMENT_STATUSES)
    derived = np.select([shipments["delivery_date"].notna(), shipments["ship_date"].notna()], ["Delivered", "In Transit"], "Pending")
    shipments["shipment_status"] = np.where(bad_status, derived, shipments["shipment_status"])
    note("Invalid shipment status", "Derived from dates", bad_status.sum(), "Ship and delivery dates determine the status completely.")

    data["orders"] = orders.sort_values("order_id").reset_index(drop=True)
    data["shipments"] = shipments.sort_values("shipment_id").reset_index(drop=True)
    for table, columns in DATES.items():
        for col in columns:
            data[table][col] = parse_date(data[table][col])
    data["customers"]["signup_date"] = pd.to_datetime(data["customers"]["signup_date"])
    quarantined = {k: pd.concat(v, ignore_index=True) for k, v in held.items()}
    return data, quarantined, pd.DataFrame(actions, columns=["problem", "action", "rows", "reasoning"])


def exclusion_impact(raw: dict, cleaned: dict) -> dict:
    """How much distinct business was left out. Duplicates are not a loss."""
    unique = raw["orders"].drop_duplicates("order_id")
    lost = unique[~unique["order_id"].isin(cleaned["orders"]["order_id"])]
    return {"orders": len(lost), "share": len(lost) / len(unique), "value": expected_net(lost).sum()}


def save(data, quarantined, actions) -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    for table in TABLES:
        data[table].to_csv(PROCESSED / f"{table}.csv", index=False)
    for name, frame in quarantined.items():
        frame.to_csv(PROCESSED / f"quarantine_{name}.csv", index=False)
    actions.to_csv(PROCESSED / "cleaning_log.csv", index=False)
    log.info("clean orders %s, shipments %s; quarantined %s order rows, %s shipments", f"{len(data['orders']):,}",
             f"{len(data['shipments']):,}", len(quarantined["orders"]), len(quarantined["shipments"]))


def load_clean() -> dict[str, pd.DataFrame]:
    if not (PROCESSED / "orders.csv").exists():
        raise FileNotFoundError("No cleaned data. Run `python main.py clean` first.")
    dates = {**DATES, "customers": ["signup_date"]}
    return {t: pd.read_csv(PROCESSED / f"{t}.csv", parse_dates=dates.get(t, [])) for t in TABLES}
