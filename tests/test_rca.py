"""Does the root cause engine find what the generator planted? Only this test reads both sides."""
import inspect

import pandas as pd
import pytest

from src.data_generation.generator import PARTNERS, WAREHOUSES, load_scenarios
from src.root_cause_analysis import engine

PARTNER, SITE = {p[0]: p[1] for p in PARTNERS}, {w[0]: w[1] for w in WAREHOUSES}


@pytest.fixture(scope="module")
def found(fact, weekly):
    return {i.key: i for i in engine.run_all(fact, weekly)}


def overlaps(inv, spec):
    return inv.focus[0] <= pd.Timestamp(spec["end"]) and inv.focus[-1] + pd.Timedelta(days=6) >= pd.Timestamp(spec["start"])


def test_engine_does_not_read_the_answers():
    code = inspect.getsource(engine).split('"""', 2)[2]     # skip the module docstring
    assert "simulation_scenarios" not in code and "load_scenarios" not in code


def test_drivers_match_planted_incidents(found):
    s = load_scenarios()["incidents"]
    c, o, r, d, w = (s[k] for k in ("carrier_breakdown", "stockout", "sizing_defect", "demand_drop", "labour_shortage"))
    expected = {"on_time_delivery": (c, {f"{c['region']} / {PARTNER[c['partner_id']]}"}),
                "cancellation": (o, {f"{SITE[o['warehouse_id']]} / {cat}" for cat in o["categories"]}),
                "returns": (r, {r["category"]}), "revenue": (d, {f"{d['region']} / {d['category']}"}), "backlog": (w, {SITE[w["warehouse_id"]]})}
    for key, (spec, drivers) in expected.items():
        assert set(found[key].hot) == drivers, key
        assert overlaps(found[key], spec), key


def test_each_investigation_is_complete(found):
    assert len(found) == 5
    for inv in found.values():
        for part in ("problem", "observation", "approach", "evidence", "hypotheses", "root_cause", "confirm", "impact", "action", "sql_ref"):
            assert getattr(inv, part), f"{inv.key}: {part}"
        assert inv.impact_value > 0


def test_contributions_explain_the_whole_change(found):
    for inv in found.values():
        for name, table in inv.tables.items():
            if "share_of_change" in table:
                assert table["share_of_change"].sum() == pytest.approx(1), f"{inv.key}: {name}"
