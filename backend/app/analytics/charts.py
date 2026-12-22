"""Static charts for the documentation (matplotlib, light surface). Data comes from the services."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

INK, MUTED, GRID, NEUTRAL = "#191919", "#666666", "#e4e4e4", "#8a8a8a"
BLUE, ORANGE, RED = "#257de0", "#f47230", "#ec4647"
DIVERGING = LinearSegmentedColormap.from_list("margin", [RED, "#efefef", BLUE])
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 12,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "figure.facecolor": "white",
})


def _save(fig: plt.Figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def waterfall(data: dict[str, Any], title: str, path: Path) -> None:
    """Totals in gray, additions in blue, deductions in red; every bar is labelled with its value."""
    fig, ax = plt.subplots(figsize=(10, 4.6))
    level, tops = 0.0, []
    for i, s in enumerate(data["steps"]):
        v, is_step = s["value"], s["kind"] == "step"
        bottom = level if is_step else 0.0
        color = NEUTRAL if not is_step else BLUE if v >= 0 else RED
        level = level + v if is_step else v
        ax.bar(i, v, bottom=bottom, width=0.62, color=color)
        tops.append(level)
        above = is_step or v >= 0
        ax.annotate(f"{v:+,.2f}" if is_step else f"{v:,.2f}", (i, max(bottom, bottom + v) if above else bottom + v),
                    xytext=(0, 4 if above else -4), textcoords="offset points", ha="center", va="bottom" if above else "top", fontsize=9)
    for i, t in enumerate(tops[:-1]):
        ax.plot([i + 0.31, i + 0.69], [t, t], color=NEUTRAL, lw=0.8)
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_xticks(range(len(data["steps"])), [s["label"].replace(" ", "\n", 1) for s in data["steps"]], fontsize=9)
    ax.set_ylabel("INR per order")
    top, low = max(max(tops), 0.0), min(min(tops), 0.0)
    ax.set_ylim(low - 0.08 * (top - low), top + 0.1 * (top - low))
    ax.set_title(title)
    _save(fig, path)


def heatmap(data: dict[str, Any], title: str, xlabel: str, path: Path) -> None:
    v = np.array([[np.nan if x is None else x for x in r] for r in data["values"]], dtype=float)
    limit = float(np.nanmax(np.abs(v)))
    fig, ax = plt.subplots(figsize=(9.5, 0.42 * len(v) + 1.6))
    im = ax.imshow(v, cmap=DIVERGING, norm=TwoSlopeNorm(0, -limit, limit), aspect="auto")
    for (r, c), x in np.ndenumerate(v):
        ax.text(c, r, "–" if np.isnan(x) else f"{x:.1f}", ha="center", va="center", fontsize=8.5)
    ax.set_xticks(range(len(data["columns"])), data["columns"])
    ax.set_yticks(range(len(data["rows"])), data["rows"])
    ax.set_xticks(np.arange(-0.5, v.shape[1]), minor=True)
    ax.set_yticks(np.arange(-0.5, v.shape[0]), minor=True)
    ax.grid(which="minor", color="white", lw=2)
    ax.tick_params(which="both", length=0)
    ax.spines[:].set_visible(False)
    ax.set_xlabel(xlabel)
    fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02).set_label("INR per night order")
    ax.set_title(title)
    _save(fig, path)


def novelty(data: dict[str, Any], title: str, path: Path) -> None:
    w = data["weeks"]
    x = [r["week_since_launch"] for r in w]
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4))
    a.plot(x, [r["treatment_orders_per_user"] for r in w], color=BLUE, lw=2, marker="o", ms=6, label="Free delivery")
    a.plot(x, [r["control_orders_per_user"] for r in w], color=ORANGE, lw=2, marker="o", ms=6, label="Control")
    a.set_ylim(0)
    a.set_title("Night orders per assigned user")
    a.legend(frameon=False, loc="lower left")
    lift = np.array([r["lift_pct"] for r in w])
    ci = np.array([r["lift_ci_pct"] for r in w])
    b.axhline(0, color=INK, lw=0.8)
    b.errorbar(x, lift, yerr=[lift - ci[:, 0], ci[:, 1] - lift], color=BLUE, lw=2, marker="o", ms=6, elinewidth=1.2, capsize=3)
    b.set_title("Lift over control, % (95% interval)")
    for i in (0, len(x) - 1):
        b.annotate(f"{round(lift[i]) + 0:.0f}%", (x[i], lift[i]), xytext=(9, 4), textcoords="offset points")
    b.set_xlim(0.6, len(x) + 0.8)
    for ax in (a, b):
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.set_xlabel("Week since launch")
    fig.suptitle(title, x=0.07, ha="left", fontweight="bold", y=1.02)
    _save(fig, path)


def forecast(series: dict[str, Any], title: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(11, 4.2))
    h, t, p = (pd.DataFrame(series[k]) for k in ("history", "holdout", "points"))
    for d in (h, t, p):
        d["date"] = pd.to_datetime(d["date"])
    ax.plot(h["date"], h["actual"], color=NEUTRAL, lw=1.6, label="Actual")
    ax.plot(t["date"], t["forecast"], color=ORANGE, lw=2, label="Test forecast (trained on first 4 weeks)")
    ax.fill_between(p["date"], p["low_95"], p["high_95"], color=BLUE, alpha=0.15, lw=0, label="95% interval, single day")
    ax.plot(p["date"], p["forecast"], color=BLUE, lw=2, label="Forecast, next 4 weeks")
    ax.set_ylim(0)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.set_ylabel("Night orders per day")
    ax.legend(frameon=False, loc="lower left", ncols=2)
    ax.set_title(title)
    _save(fig, path)
