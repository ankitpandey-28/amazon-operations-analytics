"""Shared steps: raw -> validated -> cleaned -> fact table."""
from __future__ import annotations

from src.common.config import get_logger
from src.data_cleaning import cleaner
from src.kpi import engine
from src.validation import validator

log = get_logger("pipeline")


def as_text_dates(data):
    """Validator reads dates as text, exactly as they appear in the CSV files."""
    out = {}
    for name, frame in data.items():
        dates = [c for c in frame if str(frame[c].dtype).startswith("datetime")]
        out[name] = frame.assign(**{c: frame[c].dt.strftime("%Y-%m-%d") for c in dates})
    return out


def clean_and_report():
    raw = validator.load()
    summary, issues = validator.validate(raw)
    data, quarantined, actions = cleaner.clean(raw)
    cleaner.save(data, quarantined, actions)
    summary2, issues2 = validator.validate(as_text_dates(data))
    weekly = engine.weekly_kpis(engine.build_fact(data))
    validator.write_report(validator.scorecard(raw, summary, issues), summary, issues, validator.scorecard(data, summary2, issues2),
                           actions, validator.kpi_variations(weekly), cleaner.exclusion_impact(raw, data))
    return data


def load_fact():
    return engine.build_fact(cleaner.load_clean())
