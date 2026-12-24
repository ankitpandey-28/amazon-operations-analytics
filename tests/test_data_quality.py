import pandas as pd
import pytest

from src.common.config import TABLES
from src.data_cleaning import cleaner
from src.data_generation.generator import generate
from src.pipeline_data import as_text_dates
from src.validation import validator

FAULT_TO_CHECK = {
    "missing_customer_id": "Missing customer_id", "missing_region": "Missing region", "invalid_order_date": "Invalid order_date",
    "negative_revenue": "Negative revenue", "revenue_extra_zero": "Revenue does not match price x qty", "unknown_product_id": "product_id not in products",
    "category_case_region": "Non-standard region text", "invalid_shipment_status": "Invalid shipment status",
    "delivery_before_ship": "Delivered before shipped", "duplicate_order_row": "Duplicate order_id",
}


@pytest.fixture(scope="module")
def cleaned(raw):
    return cleaner.clean({t: raw[t] for t in TABLES})


def test_generator_is_reproducible(raw):
    again = generate(n_orders=8000)["orders"]
    assert again["order_id"].tolist() == raw["orders"]["order_id"].tolist()


def test_every_planted_fault_is_found_exactly(raw):
    summary, _ = validator.validate(raw)
    found = summary.set_index("check")["records_failed"]
    for fault in raw["_fault_manifest"].itertuples():
        assert found[FAULT_TO_CHECK[fault.fault]] == fault.rows_injected, fault.fault


def test_cleaning_loses_no_row_silently(raw, cleaned):
    data, held, _ = cleaned
    for table in ("orders", "shipments"):
        assert len(data[table]) + len(held[table]) == len(raw[table])
    assert held["orders"]["quarantine_reason"].notna().all()


def test_cleaning_does_not_change_raw(raw):
    before = raw["orders"].copy()
    cleaner.clean({t: raw[t] for t in TABLES})
    pd.testing.assert_frame_equal(before, raw["orders"])


def test_only_accepted_issue_remains(cleaned):
    summary, _ = validator.validate(as_text_dates(cleaned[0]))
    assert summary.loc[summary["status"] == "FAIL", "check"].tolist() == ["Missing customer_id"]


def test_conflicting_duplicates_are_quarantined(raw):
    data = {t: raw[t].copy() for t in TABLES}
    row = data["orders"][data["orders"]["order_date"].str.startswith("202", na=False)].iloc[[0]].assign(quantity=99)
    data["orders"] = pd.concat([data["orders"], row], ignore_index=True)
    order_id = row["order_id"].iloc[0]
    clean, held, _ = cleaner.clean(data)
    assert order_id not in set(clean["orders"]["order_id"])
    assert (held["orders"]["order_id"] == order_id).sum() >= 2


def test_scorecard_counts_a_record_once():
    issues = pd.DataFrame({"table": ["orders"] * 3, "row_number": [2, 2, 3], "severity": ["Error", "Error", "Warning"]})
    summary = pd.DataFrame({"status": ["FAIL", "FAIL", "WARN"]})
    card = validator.scorecard({t: pd.DataFrame(index=range(100)) for t in TABLES}, summary, issues)
    assert card["invalid_records"] == 1 and card["total_records"] == 600
