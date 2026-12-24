"""Data quality validation. It only reports: it never changes or drops a record."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.common.config import RAW, REPORTS, TABLES, get_logger, settings

log = get_logger("validate")

REGIONS = ["North", "South", "East", "West", "Central"]
SHIPMENT_STATUSES = ["Pending", "In Transit", "Delivered"]
DATES = {"orders": ["order_date", "cancel_date", "return_date"], "shipments": ["promised_date", "ship_date", "delivery_date"]}
KEYS = {"customers": "customer_id", "products": "product_id", "warehouses": "warehouse_id",
        "delivery_partners": "partner_id", "orders": "order_id", "shipments": "shipment_id"}


def load(folder=RAW) -> dict[str, pd.DataFrame]:
    """Read the six tables as they are. Dates stay text so that bad values remain visible."""
    missing = [t for t in TABLES if not (folder / f"{t}.csv").exists()]
    if missing:
        raise FileNotFoundError(f"Missing {missing} in {folder}. Run `python main.py generate` first.")
    return {t: pd.read_csv(folder / f"{t}.csv") for t in TABLES}


def parse_date(series: pd.Series) -> pd.Series:
    """Strict ISO parsing; anything unparseable becomes NaT."""
    return pd.to_datetime(series, format="%Y-%m-%d", errors="coerce")


def expected_net(orders: pd.DataFrame) -> pd.Series:
    return (orders["quantity"] * orders["unit_price"] * (1 - orders["discount_pct"])).round(2)


def iqr_outliers(series: pd.Series, k: float = 3.0) -> pd.Series:
    """Extreme values on a log scale (prices are right-skewed, so raw IQR would over-flag)."""
    logged = np.log(series.where(series > 0))
    q1, q3 = logged.quantile([.25, .75])
    return (logged < q1 - k * (q3 - q1)) | (logged > q3 + k * (q3 - q1))


def validate(data: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (summary with one row per check, issues with one row per failing record)."""
    orders, shipments = data["orders"], data["shipments"]
    summary, issues = [], []

    def check(name, category, table, bad: pd.Series, severity="Error", detail=None):
        frame, bad = data[table], bad.fillna(False).astype(bool)
        summary.append((name, category, table, severity, len(frame), int(bad.sum()),
                        "PASS" if not bad.any() else ("FAIL" if severity == "Error" else "WARN")))
        if bad.any():
            rows = frame[bad]
            issues.append(pd.DataFrame({"table": table, "row_number": rows.index + 2, "record_id": rows[KEYS[table]],
                                        "check": name, "category": category, "severity": severity,
                                        "value": rows[detail].astype(str) if detail else ""}))

    for table, key in KEYS.items():
        check(f"Duplicate {key}", "Uniqueness", table, data[table][key].duplicated(keep="first"))
    for col in ("customer_id", "product_id", "warehouse_id", "region", "order_date", "net_amount"):
        check(f"Missing {col}", "Completeness", "orders", orders[col].isna())
    for col in ("order_id", "warehouse_id", "partner_id", "promised_date"):
        check(f"Missing {col}", "Completeness", "shipments", shipments[col].isna())
    for table, columns in DATES.items():
        for col in columns:
            check(f"Invalid {col}", "Validity", table, data[table][col].notna() & parse_date(data[table][col]).isna(), detail=col)
    check("Negative revenue", "Validity", "orders", orders["net_amount"] < 0, detail="net_amount")
    mismatch = (orders["net_amount"] - expected_net(orders)).abs() > 0.02
    check("Revenue does not match price x qty", "Accuracy", "orders", mismatch & (orders["net_amount"] >= 0), detail="net_amount")
    check("Extreme order value", "Accuracy", "orders", iqr_outliers(orders["net_amount"]), "Warning", "net_amount")
    check("Non-standard region text", "Validity", "orders", orders["region"].notna() & ~orders["region"].isin(REGIONS), detail="region")
    check("Invalid shipment status", "Validity", "shipments", ~shipments["shipment_status"].isin(SHIPMENT_STATUSES), detail="shipment_status")
    for table, col, parent in [("orders", "customer_id", "customers"), ("orders", "product_id", "products"),
                               ("orders", "warehouse_id", "warehouses"), ("shipments", "order_id", "orders"),
                               ("shipments", "warehouse_id", "warehouses"), ("shipments", "partner_id", "delivery_partners")]:
        check(f"{col} not in {parent}", "Integrity", table,
              data[table][col].notna() & ~data[table][col].isin(data[parent][col]), detail=col)
    ship, deliver = parse_date(shipments["ship_date"]), parse_date(shipments["delivery_date"])
    check("Delivered before shipped", "Consistency", "shipments", deliver < ship, detail="delivery_date")
    ordered = shipments["order_id"].map(parse_date(orders.drop_duplicates("order_id").set_index("order_id")["order_date"]))
    check("Shipped before ordered", "Consistency", "shipments", ship < ordered, detail="ship_date")
    check("Delivered status without delivery date", "Consistency", "shipments", (shipments["shipment_status"] == "Delivered") & deliver.isna())
    check("Cancelled flag without cancel date", "Consistency", "orders", (orders["is_cancelled"] == 1) & orders["cancel_date"].isna())
    check("Cancelled order has a shipment", "Consistency", "orders",
          (orders["is_cancelled"] == 1) & orders["order_id"].isin(shipments["order_id"]))

    columns = ["check", "category", "table", "severity", "records_checked", "records_failed", "status"]
    empty = pd.DataFrame(columns=["table", "row_number", "record_id", "check", "category", "severity", "value"])
    return pd.DataFrame(summary, columns=columns), pd.concat(issues, ignore_index=True) if issues else empty


def scorecard(data, summary, issues) -> dict:
    """Headline numbers. A record with several errors is counted once; warnings are not invalid."""
    total = sum(len(data[t]) for t in TABLES)
    invalid = issues[issues["severity"] == "Error"].drop_duplicates(["table", "row_number"]).shape[0]
    rate = 1 - invalid / total
    threshold = settings()["validation"]["pass_threshold"]
    status = "PASS" if invalid == 0 else "PASS WITH WARNINGS" if rate >= threshold else "FAIL"
    return {"total_records": total, "valid_records": total - invalid, "invalid_records": invalid,
            "valid_rate": rate, "checks_run": len(summary), "checks_failed": int((summary["status"] == "FAIL").sum()), "status": status}


def kpi_variations(weekly: pd.DataFrame, window: int = 8) -> pd.DataFrame:
    """Weeks where a KPI sits more than kpi_zscore deviations from its trailing 8-week mean.

    These may be real business events: the point is that somebody checks before publishing."""
    limit, found = settings()["alerts"]["kpi_zscore"], []
    weekly = weekly.iloc[settings()["dates"]["warmup_weeks"]:]
    for kpi in ("orders", "revenue", "on_time_delivery_rate", "cancellation_rate", "return_rate", "backlog_orders"):
        history = weekly[kpi].shift(1).rolling(window)
        z = (weekly[kpi] - history.mean()) / history.std()
        for i in z.index[z.abs() > limit]:
            found.append((weekly.loc[i, "week_start"], kpi, weekly.loc[i, kpi], history.mean()[i], z[i]))
    return pd.DataFrame(found, columns=["week_start", "kpi", "value", "trailing_mean", "z_score"])


def write_report(raw_card, summary, issues, clean_card, cleaning_log, variations, impact) -> None:
    out = REPORTS / "data_quality"
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "validation_summary.csv", index=False)
    issues.to_csv(out / "validation_issues.csv", index=False)
    variations.to_csv(out / "kpi_variations.csv", index=False)
    pd.DataFrame([{"stage": "raw", **raw_card}, {"stage": "cleaned", **clean_card}]).to_csv(out / "scorecard.csv", index=False)
    failed = summary[summary["records_failed"] > 0].sort_values("records_failed", ascending=False)
    lines = ["# Data Quality Report", "", "> Simulated data. The faults were planted on purpose to test the validation framework.", "",
             "| Measure | Raw data | After cleaning |", "|---|---:|---:|"]
    for label, key, fmt in [("Total records checked", "total_records", "{:,}"), ("Valid records", "valid_records", "{:,}"),
                            ("Invalid records", "invalid_records", "{:,}"), ("Valid rate", "valid_rate", "{:.2%}"),
                            ("Checks run", "checks_run", "{}"), ("Checks failed", "checks_failed", "{}"), ("Validation status", "status", "**{}**")]:
        lines.append(f"| {label} | {fmt.format(raw_card[key])} | {fmt.format(clean_card[key])} |")
    lines += ["", "## Checks that found something (raw data)", "", "| Check | Category | Table | Severity | Failed |", "|---|---|---|---|---:|"]
    lines += [f"| {r.check} | {r.category} | {r.table} | {r.severity} | {r.records_failed:,} |" for r in failed.itertuples()]
    lines += ["", "## What was done about it", "", "Raw files are never modified. Removed rows are kept in `data/processed/quarantine_*.csv`.", "",
              "| Problem | Action | Rows | Reasoning |", "|---|---|---:|---|"]
    lines += [f"| {r.problem} | {r.action} | {r.rows:,} | {r.reasoning} |" for r in cleaning_log.itertuples()]
    lines += ["", f"**Effect on reporting:** {impact['orders']:,} distinct orders ({impact['share']:.2%}) are excluded from KPIs. "
              f"Their recorded value is INR {impact['value']:,.0f}.", "", "## Unexpected KPI movements", "",
              "Weeks more than 3 standard deviations from the trailing 8-week mean. These are prompts to check, not errors.", "",
              "| Week starting | KPI | Value | Trailing mean | Z-score |", "|---|---|---:|---:|---:|"]
    lines += [f"| {r.week_start:%Y-%m-%d} | {r.kpi} | {r.value:,.3f} | {r.trailing_mean:,.3f} | {r.z_score:+.1f} |" for r in variations.itertuples()]
    (out / "data_quality_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log.info("data quality: raw %s (%d invalid of %d), cleaned %s", raw_card["status"], raw_card["invalid_records"],
             raw_card["total_records"], clean_card["status"])
