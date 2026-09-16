"""Matplotlib theme for S7 ML figures (docs/ML.md): OriginPro-style mechanics (boxed axes, inward
ticks on all sides, 400 dpi PNG + vector PDF, `originpro-plots` skill) with Lumen's own design
tokens (`web/styles/tokens.css`) swapped in for font and palette -- addendum item 8 asked for
"matplotlib in the Lumen design tokens (IBM Plex Sans, tier/status colours)", not OriginPro's
default Arial/CVD palette.

Usage
-----
    from lumen_plot_style import apply_style, save, TIER, STATUS, SOURCE, W_SINGLE, W_DOUBLE
    apply_style()
    fig, ax = plt.subplots(figsize=(W_DOUBLE, 3.2))
    ax.plot(x, y, color=SOURCE["private_ev"], marker="o", mfc="white")
    save(fig, out_dir, "fig1_name")
"""

from __future__ import annotations

from pathlib import Path

import matplotlib as mpl

# --- palette, ported verbatim from web/styles/tokens.css (single source of truth for colour) ---
TIER = {
    "t0d": "#d55181", "t0": "#3987e5", "t1": "#d95926", "t2": "#199e70", "t3": "#9085e9", "t4": "#c98500",
}
STATUS = {"good": "#2fa84f", "warn": "#fab219", "serious": "#ec835a", "crit": "#e0474a"}
SOURCE = {
    "private_ev": "#8ad6ea", "buses": "#4db5d6", "taxi": "#2492b5",
    "batteries": "#186f8c", "gensets": "#124f66", "pv": "#e3c766",
}
INK = "#1d1a17"  # --citizen-ink, used for print-figure text/frame (white-background figures)
GRID = "#d8d3c8"

CATEGORICAL = [TIER["t0"], TIER["t1"], TIER["t2"], TIER["t3"], TIER["t4"], TIER["t0d"]]
MARKERS = ["o", "s", "D", "^", "v", "P"]

W_SINGLE, W_DOUBLE = 3.5, 7.16  # IEEE column widths (inches)


def apply_style() -> None:
    mpl.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["IBM Plex Sans", "Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 8, "axes.labelsize": 9, "axes.titlesize": 9,
        "axes.labelweight": "bold", "axes.titleweight": "bold",
        "axes.linewidth": 0.8, "axes.edgecolor": INK,
        "axes.spines.top": True, "axes.spines.right": True,
        "axes.grid": False,
        "xtick.direction": "in", "ytick.direction": "in",
        "xtick.top": True, "ytick.right": True,
        "xtick.minor.visible": True, "ytick.minor.visible": True,
        "xtick.major.size": 3.5, "ytick.major.size": 3.5,
        "xtick.minor.size": 2.0, "ytick.minor.size": 2.0,
        "xtick.major.width": 0.8, "ytick.major.width": 0.8,
        "xtick.minor.width": 0.6, "ytick.minor.width": 0.6,
        "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
        "legend.frameon": True, "legend.edgecolor": INK,
        "legend.framealpha": 1.0, "legend.fancybox": False, "legend.fontsize": 7,
        "lines.linewidth": 1.4, "lines.markersize": 4.5, "lines.markeredgewidth": 0.9,
        "grid.color": GRID, "grid.linewidth": 0.5,
        "figure.dpi": 150, "savefig.dpi": 300,
        "figure.facecolor": "white", "savefig.facecolor": "white",
        "pdf.fonttype": 42, "ps.fonttype": 42,
    })


def save(fig, out_dir, name, formats=("png", "pdf")) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext in formats:
        fig.savefig(out_dir / f"{name}.{ext}", bbox_inches="tight")
    print("saved", name)
