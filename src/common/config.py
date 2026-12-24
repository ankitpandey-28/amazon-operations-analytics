"""Paths, settings and logging shared by every module."""
from __future__ import annotations

import logging
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
TABLEAU = ROOT / "data" / "tableau_exports"
REPORTS = ROOT / "reports"
EXCEL = ROOT / "excel"
DOCS = ROOT / "docs"
IMAGES = DOCS / "images"
DATABASE = ROOT / "database"
LOGS = ROOT / "logs"

TABLES = ["customers", "products", "warehouses", "delivery_partners", "orders", "shipments"]


@lru_cache
def settings() -> dict:
    return yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))


def extract_date() -> pd.Timestamp:
    return pd.Timestamp(settings()["dates"]["extract"])


def last_week() -> pd.Timestamp:
    """Monday of the last complete reporting week."""
    return week_start(pd.Timestamp(settings()["dates"]["last_reporting_day"]))


def week_start(values):
    """Monday of the ISO week, for a scalar or a Series (NaT stays NaT)."""
    if isinstance(values, pd.Series):
        return values - pd.to_timedelta(values.dt.weekday, unit="D")
    return values - pd.Timedelta(days=values.weekday())


def reporting_weeks() -> pd.DatetimeIndex:
    return pd.date_range(settings()["dates"]["start"], last_week(), freq="7D")


def wbr_weeks() -> pd.DatetimeIndex:
    return reporting_weeks()[settings()["dates"]["warmup_weeks"]:]


def week_label(week) -> str:
    iso = pd.Timestamp(week).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def get_logger(name: str) -> logging.Logger:
    root = logging.getLogger("ops")
    if not root.handlers:
        LOGS.mkdir(exist_ok=True)
        root.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s | %(message)s", "%H:%M:%S")
        for handler in (logging.StreamHandler(sys.stdout),
                        logging.FileHandler(LOGS / "pipeline.log", encoding="utf-8")):
            handler.setFormatter(fmt)
            root.addHandler(handler)
    return root.getChild(name)
