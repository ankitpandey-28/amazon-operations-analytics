"""KPIs checked against numbers worked out by hand on six orders."""
import pandas as pd
import pytest

from src.analytics.decomposition import decompose_rate, decompose_total, two_proportion_z, volume_value_effect
from src.kpi.engine import backlog_mask, build_fact, pooled, weekly_by, weekly_kpis

D = pd.Timestamp


@pytest.fixture(scope="module")
def tiny():
    # Week of Monday 5 January 2026
    orders = pd.DataFrame({
        "order_id": list("ABCDEF"), "product_id": "P1", "warehouse_id": "W1", "region": ["North"] * 3 + ["South"] * 3,
        "order_date": [D("2026-01-05")] * 4 + [D("2026-01-06"), D("2026-01-11")], "net_amount": [100., 200, 300, 400, 500, 600],
        "is_cancelled": [0, 0, 0, 1, 0, 0], "cancel_date": [pd.NaT] * 3 + [D("2026-01-06")] + [pd.NaT] * 2, "is_returned": [1, 0, 0, 0, 0, 0]})
    shipments = pd.DataFrame({
        "shipment_id": range(5), "order_id": list("ABCEF"), "warehouse_id": "W1", "partner_id": "D1",
        "promised_date": [D("2026-01-08")] * 3 + [D("2026-01-09"), D("2026-01-14")],
        "ship_date": [D("2026-01-06"), D("2026-01-06"), D("2026-01-08"), D("2026-01-07"), D("2026-01-12")],
        #                A on time          B late             C never delivered  E on time         F next week
        "delivery_date": [D("2026-01-08"), D("2026-01-10"), pd.NaT, D("2026-01-09"), D("2026-01-14")]})
    return build_fact({"orders": orders, "shipments": shipments,
                       "products": pd.DataFrame({"product_id": ["P1"], "category": ["Books"], "subcategory": ["Fiction"]}),
                       "warehouses": pd.DataFrame({"warehouse_id": ["W1"], "warehouse_name": ["Site"]}),
                       "delivery_partners": pd.DataFrame({"partner_id": ["D1"], "partner_name": ["Carrier"]})})


def test_weekly_kpis_by_hand(tiny):
    week = weekly_kpis(tiny).set_index("week_start").loc["2026-01-05"]
    assert week["orders"] == 6
    assert week["revenue"] == 1700                               # cancelled order D left out
    assert week["aov"] == pytest.approx(340)                     # 1700 / 5
    assert week["cancellation_rate"] == pytest.approx(1 / 6)
    assert week["on_time_delivery_rate"] == pytest.approx(2 / 4)  # A, E on time; B late; C undelivered counts as a miss
    assert week["delayed_shipment_pct"] == pytest.approx(1 / 3)   # B out of delivered A, B, E
    assert week["avg_delivery_days"] == pytest.approx((3 + 5 + 3) / 3)
    assert week["return_rate"] == pytest.approx(1 / 3)
    assert week["late_dispatch_rate"] == pytest.approx(1 / 4)     # C left after 3 days
    assert week["missed_late_dispatch"] == 1
    assert week["backlog_orders"] == 1                            # F ordered Sunday, shipped Monday


def test_backlog_excludes_cancelled_only_after_cancellation(tiny):
    assert set(tiny[backlog_mask(tiny, D("2025-12-29"))]["order_id"]) == set()
    assert set(tiny[backlog_mask(tiny, D("2026-01-05"))]["order_id"]) == {"F"}


def test_zero_denominator_is_blank_not_zero(tiny):
    empty = weekly_kpis(tiny).set_index("week_start").loc["2026-06-01"]
    assert pd.isna(empty["cancellation_rate"]) and pd.isna(empty["on_time_delivery_rate"])


def test_segments_add_up_to_network(fact, weekly):
    for dim in ("region", "warehouse_name", "partner_name", "category"):
        parts = weekly_by(fact, [dim]).groupby("week_start")[["due", "on_time", "delivered", "returned"]].sum()
        whole = weekly.set_index("week_start")[parts.columns]
        assert (parts == whole).all().all(), dim


def test_pooled_rate_is_ratio_of_sums(fact, weekly):
    weeks = weekly["week_start"].iloc[10:14]
    chosen = weekly[weekly["week_start"].isin(weeks)]
    result = pooled(fact.assign(all=1), weeks, ["all"]).iloc[0]["on_time_delivery_rate"]
    assert result == pytest.approx(chosen["on_time"].sum() / chosen["due"].sum())


def test_rate_decomposition_adds_up():
    base = pd.DataFrame({"s": ["a", "b"], "n": [90, 40], "d": [100, 50]})
    focus = pd.DataFrame({"s": ["a", "b", "c"], "n": [60, 90, 5], "d": [100, 100, 10]})   # c is a new segment
    table = decompose_rate(base, focus, "s", "n", "d")
    assert table["contribution"].sum() == pytest.approx(155 / 210 - 130 / 150)
    assert table["share_of_change"].sum() == pytest.approx(1)


def test_total_and_volume_value_decomposition():
    table = decompose_total(pd.Series({"a": 10., "b": 5}), pd.Series({"a": 4., "c": 2}), "s")
    assert table["contribution"].sum() == pytest.approx(-9)
    effect = volume_value_effect(100, 20, 80, 25)
    assert sum(effect.values()) == pytest.approx(80 * 25 - 100 * 20)


def test_two_proportion_z():
    z, p = two_proportion_z(50, 100, 65, 100)
    assert z == pytest.approx(2.1455, abs=1e-3) and p == pytest.approx(0.0319, abs=1e-3)
    assert two_proportion_z(0, 0, 1, 10) == (0.0, 1.0)
