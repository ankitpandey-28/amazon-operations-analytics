"""Chart style and helpers. One accent colour, grey context, red only for problems."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from matplotlib.ticker import FuncFormatter

from src.common.config import settings
from src.kpi.definitions import BY_KEY

BLUE, ORANGE, AQUA, RED, GREEN = "#257de0", "#f47230", "#00b894", "#dc3c3d", "#0aac23"
INK, MUTED, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#b9bec5"

sns.set_theme(style="white", rc={
    "font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"], "font.size": 9, "axes.titlesize": 10.5,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "text.color": INK,
    "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": .7, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "figure.facecolor": "white"})


def axis_format(key: str) -> FuncFormatter:
    fmt = BY_KEY[key].fmt
    if fmt == "pct":
        return FuncFormatter(lambda v, _: f"{v:.0%}")
    if fmt == "money":
        return FuncFormatter(lambda v, _: f"{v / 1e6:.1f}M" if abs(v) >= 1e5 else f"{v:,.0f}")
    return FuncFormatter(lambda v, _: f"{v:,.1f}" if fmt == "days" else f"{v:,.0f}")


def trend(ax, weekly: pd.DataFrame, key: str, title: str, focus=None, base=None, mark_last=False, column=None):
    """Weekly line with target, and optional shaded comparison periods."""
    y = weekly[column or key]
    ax.plot(weekly["week_start"], y, color=BLUE, lw=2)
    target = settings()["targets"].get(key, {}).get("target")
    if target is not None:
        ax.axhline(target, color=MUTED, lw=1, ls=(0, (4, 3)))
        ax.annotate(f"Target {axis_format(key)(target, 0)}", (0, target), xycoords=("axes fraction", "data"), xytext=(2, 3),
                    textcoords="offset points", fontsize=8, color=MUTED, zorder=1.9,
                    bbox={"fc": "white", "ec": "none", "alpha": .8, "pad": .6})
    for weeks, colour, name in ((base, NEUTRAL, "Baseline"), (focus, RED, "Focus")):
        if weeks is not None:
            ax.axvspan(weeks[0], weeks[-1] + pd.Timedelta(days=6), color=colour, alpha=.16, lw=0, label=name)
    if focus is not None:
        ax.legend(frameon=False, fontsize=8, loc="best")
    if mark_last and y.notna().any():
        i = y.last_valid_index()
        ax.plot(weekly.loc[i, "week_start"], y[i], "o", ms=7, color=BLUE, mec="white", mew=1.5)
    if BY_KEY[key].fmt in ("int", "money"):
        ax.set_ylim(0, y.max() * 1.12)
    ax.set_title(title)
    ax.yaxis.set_major_formatter(axis_format(key))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=7))
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(ax.xaxis.get_major_locator()))
    ax.grid(axis="x", visible=False)


def bars(ax, labels, values, title: str, formatter, highlight=None, colour=BLUE, target=None):
    """Horizontal bars, largest on top, with the value written at the end of each bar."""
    labels, values = list(labels), list(values)
    colours = [RED if highlight is not None and flag else colour for flag in (highlight if highlight is not None else [False] * len(values))]
    ax.barh(range(len(values)), values, color=colours, height=.62)
    ax.set_yticks(range(len(values)), labels, color=INK)
    ax.invert_yaxis()
    low, high = min(0, *values), max(0, *values)
    pad = (high - low or 1) * .02
    for i, v in enumerate(values):
        ax.text(v + (pad if v >= 0 else -pad), i, formatter(v), va="center", ha="left" if v >= 0 else "right", fontsize=8.5, color=INK, zorder=4,
                bbox={"fc": "white", "ec": "none", "pad": .8})
    ax.set_xlim(low - (pad * 12 if low < 0 else 0), high + pad * 12)
    if target is not None:
        ax.axvline(target, color=MUTED, lw=1, ls=(0, (4, 3)))
    ax.set_title(title)
    ax.grid(visible=False)
    ax.xaxis.set_visible(False)
    ax.tick_params(length=0)


def save(fig, path, dpi=130):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=dpi)
    plt.close(fig)
    return path
