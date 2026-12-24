"""Synthetic e-commerce data generator.

The data is SIMULATED. Orders flow through a small process model (demand -> cancellation ->
warehouse queue -> carrier -> return), so backlogs and delays emerge from capacity rather
than being painted on. Known data-quality faults are injected at the end, and logged.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import yaml

from src.common.config import RAW, ROOT, get_logger, settings

log = get_logger("generate")

REGION_SHARE = {"North": 0.27, "West": 0.25, "South": 0.25, "East": 0.13, "Central": 0.10}
CITIES = {
    "North": ["Delhi", "Lucknow", "Jaipur", "Chandigarh"], "West": ["Mumbai", "Pune", "Ahmedabad", "Surat"],
    "South": ["Bengaluru", "Chennai", "Hyderabad", "Kochi"], "East": ["Kolkata", "Patna", "Guwahati", "Bhubaneswar"],
    "Central": ["Nagpur", "Bhopal", "Indore", "Raipur"],
}
WAREHOUSES = [  # id, name, city, region, share of its region's orders
    ("WH01", "Delhi NCR FC", "Delhi", "North", 0.62), ("WH02", "Lucknow FC", "Lucknow", "North", 0.38),
    ("WH03", "Mumbai FC", "Mumbai", "West", 0.60), ("WH04", "Ahmedabad FC", "Ahmedabad", "West", 0.40),
    ("WH05", "Bengaluru FC", "Bengaluru", "South", 0.58), ("WH06", "Hyderabad FC", "Hyderabad", "South", 0.42),
    ("WH07", "Kolkata FC", "Kolkata", "East", 1.0), ("WH08", "Nagpur FC", "Nagpur", "Central", 1.0),
]
PARTNERS = [  # id, fictional name, service, baseline late probability, base cost
    ("DP01", "SwiftLine Logistics", "Express", 0.030, 62), ("DP02", "BlueRoute Express", "Express", 0.025, 68),
    ("DP03", "Meridian Couriers", "Standard", 0.040, 49), ("DP04", "TrailFast Delivery", "Standard", 0.045, 46),
    ("DP05", "UrbanHop Last-Mile", "Standard", 0.035, 52), ("DP06", "Cargonaut Freight", "Economy", 0.085, 38),
]
# Share of orders each warehouse is slow to pick and pack (2 days instead of 0-1)
SLOW_PICK = {"WH01": .03, "WH02": .035, "WH03": .03, "WH04": .09, "WH05": .025, "WH06": .03, "WH07": .06, "WH08": .035}
PARTNER_MIX = {  # carrier share by delivery region
    "North": [.20, .24, .18, .12, .18, .08], "West": [.44, .16, .14, .08, .12, .06],
    "South": [.14, .22, .18, .26, .14, .06], "East": [.12, .14, .26, .14, .14, .20],
    "Central": [.16, .18, .24, .16, .14, .12],
}
CATEGORIES = {  # median price, order share, cancel prob, return prob, subcategories
    "Electronics": (6500, .17, .034, .060, ["Smartphones", "Audio", "Wearables", "Accessories"]),
    "Fashion": (1100, .24, .032, .125, ["Menswear", "Womenswear", "Footwear", "Kidswear"]),
    "Home & Kitchen": (1400, .17, .030, .055, ["Cookware", "Furnishing", "Appliances", "Storage"]),
    "Grocery": (450, .14, .022, .012, ["Staples", "Snacks", "Beverages", "Household"]),
    "Beauty": (600, .11, .026, .035, ["Skincare", "Haircare", "Makeup", "Fragrance"]),
    "Books": (380, .08, .020, .020, ["Fiction", "Academic", "Children", "Business"]),
    "Sports & Toys": (900, .09, .028, .050, ["Fitness", "Outdoor", "Toys", "Games"]),
}
CANCEL_REASONS = ["Changed mind", "Found better price", "Delivery too slow", "Ordered by mistake", "Out of stock"]
RETURN_REASONS = ["Wrong size or fit", "Defective or damaged", "Not as described", "No longer needed", "Arrived late"]


def load_scenarios() -> dict:
    return yaml.safe_load((ROOT / "config" / "simulation_scenarios.yaml").read_text(encoding="utf-8"))


def _during(dates: pd.Series, spec: dict) -> np.ndarray:
    return dates.between(pd.Timestamp(spec["start"]), pd.Timestamp(spec["end"])).to_numpy()


def make_customers(n: int, rng) -> pd.DataFrame:
    region = rng.choice(list(REGION_SHARE), n, p=list(REGION_SHARE.values()))
    return pd.DataFrame({
        "customer_id": [f"C{i:06d}" for i in range(1, n + 1)],
        "customer_name": [f"Customer {i:06d}" for i in range(1, n + 1)],  # no realistic personal data
        "segment": rng.choice(["Regular", "Plus", "Business"], n, p=[.58, .34, .08]),
        "city": [CITIES[r][k] for r, k in zip(region, rng.integers(0, 4, n))],
        "region": region,
        "signup_date": pd.Timestamp("2025-11-30") - pd.to_timedelta(rng.integers(0, 1500, n), unit="D"),
    })


def make_products(n: int, rng) -> pd.DataFrame:
    rows = []
    for i in range(n):
        category = list(CATEGORIES)[i % len(CATEGORIES)]
        median, *_, subs = CATEGORIES[category]
        sub = subs[(i // len(CATEGORIES)) % 4]
        price = round(float(np.clip(median * rng.lognormal(0, 0.38), median * .35, median * 2.8)), 0)
        rows.append((f"P{i + 1:04d}", f"{sub} item {i + 1:04d}", category, sub, price, round(price * rng.uniform(.55, .78), 0)))
    return pd.DataFrame(rows, columns=["product_id", "product_name", "category", "subcategory", "list_price", "unit_cost"])


def make_orders(cfg, scen, customers, products, rng) -> pd.DataFrame:
    n = cfg["generation"]["n_orders"]
    days = pd.date_range(cfg["dates"]["start"], cfg["dates"]["extract"])
    weight = np.linspace(0.94, 1.08, len(days)) * np.array([1.0, .97, .96, .98, 1.03, 1.08, 1.06])[days.weekday]
    for event in scen["demand"]:
        weight[(days >= event["start"]) & (days <= event["end"])] *= event["multiplier"]
    dates = pd.Series(np.sort(rng.choice(days, n, p=weight / weight.sum())))

    cust = customers.iloc[rng.integers(0, len(customers), n)].reset_index(drop=True)
    category = rng.choice(list(CATEGORIES), n, p=[v[1] for v in CATEGORIES.values()])
    spec = scen["incidents"]["demand_drop"]
    lost = (_during(dates, spec) & (cust["region"] == spec["region"]).to_numpy() & (category == spec["category"])
            & (rng.random(n) > spec["keep_share"]))
    keep = ~lost
    dates, cust, category = dates[keep].reset_index(drop=True), cust[keep].reset_index(drop=True), category[keep]
    n = len(dates)

    product_ids = np.empty(n, dtype=object)
    for cat, group in products.groupby("category"):
        mask = category == cat
        product_ids[mask] = rng.choice(group["product_id"].to_numpy(), mask.sum())
    price = products.set_index("product_id")["list_price"].reindex(product_ids).to_numpy()
    quantity = np.where(category == "Electronics", 1, rng.choice([1, 2, 3], n, p=[.72, .20, .08]))
    on_sale = np.zeros(n, bool)
    for event in scen["demand"]:
        on_sale |= _during(dates, event)
    discount = np.where(on_sale, rng.choice([.05, .10, .15, .20, .25], n), rng.choice([0, .05, .10, .15], n, p=[.45, .25, .2, .1]))
    gross = price * quantity
    discount_amount = np.round(gross * discount, 2)

    home = {r: [w for w in WAREHOUSES if w[3] == r] for r in REGION_SHARE}
    ship_from = np.where(rng.random(n) < .92, cust["region"], rng.choice(list(REGION_SHARE), n, p=list(REGION_SHARE.values())))
    warehouse = np.empty(n, dtype=object)
    for region, options in home.items():
        mask = ship_from == region
        warehouse[mask] = rng.choice([w[0] for w in options], mask.sum(), p=[w[4] for w in options])

    payment = rng.choice(["UPI", "Card", "Cash on Delivery", "Net Banking"], n, p=[.44, .25, .24, .07])
    p_cancel = np.array([CATEGORIES[c][2] for c in category]) + np.where(payment == "Cash on Delivery", .014, 0)
    spec = scen["incidents"]["stockout"]
    stockout = _during(dates, spec) & (warehouse == spec["warehouse_id"]) & np.isin(category, spec["categories"])
    cancelled = rng.random(n) < np.where(stockout, spec["cancel_prob"], p_cancel)
    reason = rng.choice(CANCEL_REASONS, n, p=[.36, .22, .18, .16, .08]).astype(object)
    reason[stockout & (rng.random(n) < .9)] = "Out of stock"
    cancel_date = (dates + pd.to_timedelta(rng.choice([0, 1, 2], n, p=[.55, .35, .10]), unit="D")).where(cancelled)
    cancel_date = cancel_date.where(cancel_date <= pd.Timestamp(cfg["dates"]["extract"]))

    return pd.DataFrame({
        "order_id": [f"O{i:07d}" for i in range(1, n + 1)], "customer_id": cust["customer_id"], "product_id": product_ids,
        "warehouse_id": warehouse, "region": cust["region"], "order_date": dates, "quantity": quantity, "unit_price": price,
        "discount_pct": discount, "gross_amount": gross, "discount_amount": discount_amount,
        "net_amount": np.round(gross - discount_amount, 2), "payment_method": payment,
        "is_cancelled": cancel_date.notna().astype(int), "cancel_date": cancel_date,
        "cancel_reason": np.where(cancel_date.notna(), reason, None), "_category": category,
    })


def dispatch_queue(ready: pd.DatetimeIndex, capacity: dict) -> list:
    """First-in-first-out dispatch: each day a warehouse ships at most capacity[day] orders."""
    shipped, day, used = [], ready[0], 0
    for r in ready:
        if r > day:
            day, used = r, 0
        while used >= capacity[day]:
            day, used = day + pd.Timedelta(days=1), 0
        shipped.append(day)
        used += 1
    return shipped


def make_shipments(cfg, scen, orders, rng) -> pd.DataFrame:
    """One shipment per order that was not cancelled."""
    start, extract = pd.Timestamp(cfg["dates"]["start"]), pd.Timestamp(cfg["dates"]["extract"])
    live = orders[orders["is_cancelled"] == 0].copy()
    pick_days = np.where(rng.random(len(live)) < live["warehouse_id"].map(SLOW_PICK), 2, rng.choice([0, 1], len(live), p=[.42, .58]))
    live["ready"] = live["order_date"] + pd.to_timedelta(pick_days, unit="D")
    live = live.sort_values("ready", kind="stable")
    horizon = pd.date_range(start, extract + pd.Timedelta(days=90))
    shortage = scen["incidents"]["labour_shortage"]
    parts = []
    for wh, group in live.groupby("warehouse_id", sort=True):
        capacity = {}
        for day in horizon:
            boost = max([e["multiplier"] for e in scen["demand"]
                         if pd.Timestamp(e["start"]) <= day <= pd.Timestamp(e["end"]) + pd.Timedelta(days=7)] or [1.0])
            level = len(group) / ((extract - start).days + 1) * 1.45 * boost
            if wh == shortage["warehouse_id"] and pd.Timestamp(shortage["start"]) <= day <= pd.Timestamp(shortage["end"]):
                level *= shortage["capacity_factor"]
            capacity[day] = max(int(level), 1)
        parts.append(group.assign(ship_date=dispatch_queue(pd.DatetimeIndex(group["ready"]), capacity)))
    ship = pd.concat(parts).sort_values("order_id").reset_index(drop=True)

    n, region = len(ship), ship["region"].to_numpy()
    partner = np.empty(n, dtype=object)
    for r, mix in PARTNER_MIX.items():
        mask = region == r
        partner[mask] = rng.choice([p[0] for p in PARTNERS], mask.sum(), p=mix)
    cross = ship["warehouse_id"].map({w[0]: w[3] for w in WAREHOUSES}).to_numpy() != region
    standard = np.where(cross, 4, 2)
    promised = ship["order_date"] + pd.to_timedelta(cfg["sla"]["dispatch_days"] + standard + 1, unit="D")

    p_late = pd.Series(partner).map({p[0]: p[3] for p in PARTNERS}).to_numpy() + np.where(region == "East", .025, 0)
    monsoon = scen["monsoon"]
    p_late = p_late + np.where(_during(ship["ship_date"], monsoon) & np.isin(region, monsoon["regions"]), monsoon["extra_late_prob"], 0)
    for key in ("carrier_breakdown", "recent_carrier_slip"):
        spec = scen["incidents"][key]
        mask = _during(ship["ship_date"], spec) & (partner == spec["partner_id"]) & (region == spec["region"])
        p_late = np.where(mask, spec["late_prob"], p_late)
    transit = standard + rng.choice([-1, 0, 1], n, p=[.25, .5, .25]) + np.where(rng.random(n) < p_late, rng.integers(3, 7, n), 0)
    delivery = ship["ship_date"] + pd.to_timedelta(transit, unit="D")

    shipped, delivered = ship["ship_date"] <= extract, delivery <= extract
    cost = pd.Series(partner).map({p[0]: p[4] for p in PARTNERS}).to_numpy() * np.where(cross, 1.6, 1.0) * rng.uniform(.9, 1.15, n)
    return pd.DataFrame({
        "shipment_id": [f"S{i:07d}" for i in range(1, n + 1)], "order_id": ship["order_id"], "warehouse_id": ship["warehouse_id"],
        "partner_id": partner, "promised_date": promised, "ship_date": ship["ship_date"].where(shipped),
        "delivery_date": delivery.where(delivered),
        "shipment_status": np.select([delivered, shipped], ["Delivered", "In Transit"], "Pending"), "shipping_cost": np.round(cost, 2),
    })


def add_returns(cfg, scen, orders, shipments, rng) -> pd.DataFrame:
    """Returns depend on category and only happen to delivered orders inside the return window."""
    orders = orders.merge(shipments[["order_id", "delivery_date", "ship_date"]], on="order_id", how="left")
    n, spec = len(orders), scen["incidents"]["sizing_defect"]
    p = orders["_category"].map({k: v[3] for k, v in CATEGORIES.items()}).to_numpy()
    defect = _during(orders["order_date"], spec) & (orders["_category"] == spec["category"]).to_numpy()
    returned = (rng.random(n) < np.where(defect, spec["return_prob"], p)) & orders["delivery_date"].notna().to_numpy()
    date = orders["delivery_date"] + pd.to_timedelta(rng.integers(1, cfg["sla"]["return_window_days"] + 1, n), unit="D")
    returned &= (date <= pd.Timestamp(cfg["dates"]["extract"])).to_numpy()
    fashion = (orders["_category"] == "Fashion").to_numpy()
    reason = np.where(fashion, rng.choice(RETURN_REASONS, n, p=[.45, .13, .20, .15, .07]),
                      rng.choice(RETURN_REASONS, n, p=[.02, .42, .26, .20, .10])).astype(object)
    reason[defect & (rng.random(n) < .7)] = "Wrong size or fit"
    orders["is_returned"] = returned.astype(int)
    orders["return_date"] = date.where(returned)
    orders["return_reason"] = np.where(returned, reason, None)
    orders["order_status"] = np.select(
        [orders["is_cancelled"] == 1, returned, orders["delivery_date"].notna(), orders["ship_date"].notna()],
        ["Cancelled", "Returned", "Delivered", "Shipped"], "Processing")
    return orders.drop(columns=["_category", "delivery_date", "ship_date"])


def inject_faults(orders: pd.DataFrame, shipments: pd.DataFrame, rng):
    """Plant realistic data-quality faults in disjoint rows and return a manifest of them."""
    orders, shipments = orders.copy(), shipments.copy()
    for col in ("order_date", "cancel_date", "return_date"):
        orders[col] = orders[col].dt.strftime("%Y-%m-%d")
    for col in ("promised_date", "ship_date", "delivery_date"):
        shipments[col] = shipments[col].dt.strftime("%Y-%m-%d")
    pool = iter(np.array_split(rng.permutation(orders.index), 12))
    manifest = []

    def pick(fault, count, source=None):
        rows = (next(pool) if source is None else source)[:count]
        manifest.append((fault, len(rows)))
        return rows

    orders.loc[pick("missing_customer_id", 60), "customer_id"] = None
    orders.loc[pick("missing_region", 85), "region"] = None
    rows = pick("invalid_order_date", 40)
    orders.loc[rows, "order_date"] = rng.choice(["2026-13-45", "31/02/2026", "not_available"], len(rows))
    orders.loc[pick("negative_revenue", 45), "net_amount"] *= -1
    orders.loc[pick("revenue_extra_zero", 20), "net_amount"] *= 10
    orders.loc[pick("unknown_product_id", 35), "product_id"] = "P9999"
    rows = pick("category_case_region", 120)
    orders.loc[rows, "region"] = orders.loc[rows, "region"].str.upper() + " "
    rows = pick("invalid_shipment_status", 50, rng.permutation(shipments.index))
    shipments.loc[rows, "shipment_status"] = rng.choice(["DELIVRD", "Unknown", "??"], len(rows))
    candidates = shipments.drop(rows).query("delivery_date.notna()").index.to_numpy()
    rows = pick("delivery_before_ship", 55, rng.permutation(candidates))
    shipments.loc[rows, "delivery_date"] = (pd.to_datetime(shipments.loc[rows, "ship_date"]) - pd.Timedelta(days=4)).dt.strftime("%Y-%m-%d")
    dupes = orders.loc[pick("duplicate_order_row", 150)]
    orders = pd.concat([orders, dupes]).sample(frac=1, random_state=int(rng.integers(1e6))).reset_index(drop=True)
    return orders, shipments, pd.DataFrame(manifest, columns=["fault", "rows_injected"])


def generate(n_orders: int | None = None) -> dict[str, pd.DataFrame]:
    cfg, scen = settings(), load_scenarios()
    if n_orders:
        cfg = {**cfg, "generation": {**cfg["generation"], "n_orders": n_orders}}
    rng = np.random.default_rng(cfg["generation"]["seed"])
    customers = make_customers(cfg["generation"]["n_customers"], rng)
    products = make_products(cfg["generation"]["n_products"], rng)
    orders = make_orders(cfg, scen, customers, products, rng)
    shipments = make_shipments(cfg, scen, orders, rng)
    orders = add_returns(cfg, scen, orders, shipments, rng)
    orders, shipments, manifest = inject_faults(orders, shipments, rng)
    warehouses = pd.DataFrame([w[:4] for w in WAREHOUSES], columns=["warehouse_id", "warehouse_name", "city", "region"])
    partners = pd.DataFrame([p[:3] for p in PARTNERS], columns=["partner_id", "partner_name", "service_type"])
    return {"customers": customers, "products": products, "warehouses": warehouses, "delivery_partners": partners,
            "orders": orders, "shipments": shipments, "_fault_manifest": manifest}


def run() -> dict[str, pd.DataFrame]:
    data = generate()
    RAW.mkdir(parents=True, exist_ok=True)
    for name, frame in data.items():
        frame.to_csv(RAW / f"{name}.csv", index=False)
        log.info("raw/%s.csv: %s rows", name, f"{len(frame):,}")
    return data
