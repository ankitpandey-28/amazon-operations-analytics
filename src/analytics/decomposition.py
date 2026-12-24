"""Explain a KPI change: which segment moved it, and could it be chance?"""
from __future__ import annotations

import math

import pandas as pd


def decompose_rate(base: pd.DataFrame, focus: pd.DataFrame, segment: str, num: str, den: str) -> pd.DataFrame:
    """Split the change of an overall rate into segment contributions that add up exactly.

    rate effect = focus weight x (segment's focus rate - its base rate)      -> the segment got better or worse
    mix effect  = change in weight x (segment's base rate - overall base)    -> volume moved between segments
    """
    a, b = (f.groupby(segment, observed=True)[[num, den]].sum() for f in (base, focus))
    a, b = a.align(b, fill_value=0)
    overall = a[num].sum() / a[den].sum()
    w0, w1 = a[den] / a[den].sum(), b[den] / b[den].sum()
    r0, r1 = (a[num] / a[den].where(a[den] > 0)).fillna(overall), b[num] / b[den].where(b[den] > 0)
    r1 = r1.fillna(r0)
    out = pd.DataFrame({"base_volume": a[den], "focus_volume": b[den], "base_rate": r0, "focus_rate": r1,
                        "rate_effect": w1 * (r1 - r0), "mix_effect": (w1 - w0) * (r0 - overall)})
    out["contribution"] = out["rate_effect"] + out["mix_effect"]
    total = out["contribution"].sum()
    out["share_of_change"] = out["contribution"] / total if total else 0.0
    return out.rename_axis(segment).reset_index()


def decompose_total(base: pd.Series, focus: pd.Series, segment: str) -> pd.DataFrame:
    """Additive version for totals such as revenue or backlog (inputs: per-week averages by segment)."""
    a, b = base.align(focus, fill_value=0)
    out = pd.DataFrame({"base_value": a, "focus_value": b, "contribution": b - a})
    out["pct_change"] = out["contribution"] / a.where(a > 0)
    total = out["contribution"].sum()
    out["share_of_change"] = out["contribution"] / total if total else 0.0
    return out.rename_axis(segment).reset_index()


def volume_value_effect(orders0, aov0, orders1, aov1) -> dict:
    """Revenue change = volume effect + value (AOV) effect, exactly."""
    return {"volume_effect": (orders1 - orders0) * aov0, "value_effect": orders1 * (aov1 - aov0)}


def two_proportion_z(x0, n0, x1, n1) -> tuple[float, float]:
    """z statistic and two-sided p-value for a difference between two rates."""
    if min(n0, n1) == 0:
        return 0.0, 1.0
    p = (x0 + x1) / (n0 + n1)
    se = math.sqrt(p * (1 - p) * (1 / n0 + 1 / n1))
    if se == 0:
        return 0.0, 1.0
    z = (x1 / n1 - x0 / n0) / se
    return z, math.erfc(abs(z) / math.sqrt(2))
