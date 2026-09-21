"""Renders `ReportData` to an A4 PDF using matplotlib's `PdfPages` -- the only PDF-capable library
already installed in the `lumen` conda env (docs/briefs/S8-lumen-pilot.md: "generated with what is
already installed"; reportlab/weasyprint were not added). Two pages: a narrative/KPI summary page
and a survival-hours-per-tier bar chart (current practice vs this run's controller, when a compare
exists); a third page lists top gaps, agent actions, and the check-ins summary as plain text when
there is enough content to be worth a page.

Uses `matplotlib.figure.Figure` + `FigureCanvasAgg` directly, not `pyplot` (fix round 1 item 4):
`pyplot` keeps its current figure/state in module globals, which is not safe when this module is
called from more than one thread at once -- exactly what happens once `routes_pilot`'s report
endpoints run as plain `def`s in FastAPI's threadpool. `Figure`/`FigureCanvasAgg` carry no such
shared state. Each `_build_*_figure` function returns the `Figure` it built (rather than saving it
directly), so `sim/tests/test_report_pdf.py` can inspect a page's actual text-artist bounding boxes
without duplicating any of the "what goes on the page" logic.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: this module renders inside an API request handler, no display
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from lumen_sim.report.build import ReportData

A4_LANDSCAPE_IN = (11.69, 8.27)
LUMEN_ACCENT = "#1f6f5c"  # a single documented accent colour -- no design-system token file exists
LUMEN_WARN = "#b3541e"

TIER_ORDER = ("T0D", "T0", "T1", "T2", "T3", "T4")
TEXT_WRAP_WIDTH = 110  # chars; comfortably inside an A4-landscape page at 10-11pt monospace
NO_COMPARE_NOTE = "No current-practice comparison available for this scenario/controller pair."


def _new_figure() -> tuple[Figure, FigureCanvasAgg]:
    fig = Figure(figsize=A4_LANDSCAPE_IN)
    canvas = FigureCanvasAgg(fig)
    return fig, canvas


def _wrapped(text: str) -> str:
    """Wraps `text` at `TEXT_WRAP_WIDTH` chars, preserving existing blank lines/paragraph breaks
    (`textwrap.fill` on the whole multi-line blob would instead run every paragraph into one)."""
    return "\n".join(
        textwrap.fill(line, width=TEXT_WRAP_WIDTH) if line else "" for line in text.splitlines()
    )


def _draw_wrapped_text(ax, lines: list[str], *, fontsize: float) -> None:
    ax.axis("off")
    ax.text(
        0.02, 0.97, _wrapped("\n".join(lines)), va="top", ha="left", fontsize=fontsize,
        family="monospace", transform=ax.transAxes, wrap=False,
    )


def _build_summary_figure(data: ReportData) -> Figure:
    fig, canvas = _new_figure()
    ax = fig.add_subplot(111)
    lines = [
        f"Lumen exercise report -- {data.city_name}",
        f"Run {data.run_id} | scenario '{data.scenario_id}' | controller '{data.controller_name}'",
        f"Horizon: {data.horizon_h:.0f} h ({data.n_ticks} ticks) | "
        f"generated {data.generated_at:%Y-%m-%d %H:%M UTC}",
        "",
        data.narrative,
        "",
        "Survival hours by tier (time to first material shortfall):",
    ]
    for tier in TIER_ORDER:
        if tier in data.survival_hours_by_tier:
            line = f"  {tier}: {data.survival_hours_by_tier[tier]:.1f} h"
            if data.compare and tier in data.compare.survival_hours_by_tier:
                baseline_hours = data.compare.survival_hours_by_tier[tier]
                line += f"  (current practice '{data.compare.baseline_name}': {baseline_hours:.1f} h)"
            lines.append(line)
    if data.compare is None:
        lines.append(f"  ({NO_COMPARE_NOTE})")
    lines.append("")
    lines.append("Essential-load unserved energy by tier (kWh):")
    for tier in TIER_ORDER:
        if tier in data.essential_shed_kwh_by_tier:
            lines.append(f"  {tier}: {data.essential_shed_kwh_by_tier[tier]:,.0f} kWh")

    _draw_wrapped_text(ax, lines, fontsize=11)
    canvas.draw()
    return fig


def _build_survival_chart_figure(data: ReportData) -> Figure | None:
    tiers = [t for t in TIER_ORDER if t in data.survival_hours_by_tier]
    if not tiers:
        return None
    fig, canvas = _new_figure()
    ax = fig.add_subplot(111)
    x = range(len(tiers))
    run_values = [data.survival_hours_by_tier[t] for t in tiers]
    width = 0.35 if data.compare else 0.6

    ax.bar([i - width / 2 for i in x] if data.compare else list(x), run_values, width=width,
           color=LUMEN_ACCENT, label=f"this run ({data.controller_name})")
    if data.compare:
        baseline_values = [data.compare.survival_hours_by_tier.get(t, 0.0) for t in tiers]
        ax.bar([i + width / 2 for i in x], baseline_values, width=width, color=LUMEN_WARN,
               label=f"current practice ({data.compare.baseline_name})")
    else:
        ax.text(
            0.5, 1.05, NO_COMPARE_NOTE, transform=ax.transAxes, ha="center", va="bottom",
            fontsize=9, style="italic",
        )

    ax.set_xticks(list(x))
    ax.set_xticklabels(tiers)
    ax.set_ylabel("Survival hours")
    ax.set_title(f"Survival hours per tier -- {data.city_name}, {data.scenario_id}")
    ax.legend()
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    canvas.draw()
    return fig


def _build_findings_figure(data: ReportData) -> Figure | None:
    if not (data.top_gaps or data.actions or data.checkins):
        return None
    fig, canvas = _new_figure()
    ax = fig.add_subplot(111)
    lines = ["Top gaps:"]
    lines += [f"  - {gap}" for gap in data.top_gaps] or ["  (none identified)"]
    if data.top_gaps_total > len(data.top_gaps):
        lines.append(f"  ... and {data.top_gaps_total - len(data.top_gaps)} more")

    lines += ["", "Agent proposals and decisions:"]
    if data.actions:
        for a in data.actions:
            lines.append(f"  tick {a['tick']:>4}  {a['decision']:<9} {a['action_id']}  {a['note'] or ''}")
        if data.actions_total > len(data.actions):
            lines.append(f"  ... and {data.actions_total - len(data.actions)} more")
    else:
        lines.append("  (no agent proposals recorded for this run)")

    lines += ["", "Check-ins summary:"]
    if data.checkins:
        cells_reporting = data.checkins["cells_reporting"]
        lines.append(f"  {data.checkins['total_checkins']} check-in(s) across {cells_reporting} cell(s)")
        lines.append(f"  open need-help reports: {data.checkins['need_help_open']}")
        lines.append(f"  volunteer EVs offered: {data.checkins['volunteer_evs_offered']}")
    else:
        lines.append("  (no check-ins recorded for this run)")

    _draw_wrapped_text(ax, lines, fontsize=10)
    canvas.draw()
    return fig


def render_pdf(data: ReportData, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(out_path) as pdf:
        for fig in (
            _build_summary_figure(data),
            _build_survival_chart_figure(data),
            _build_findings_figure(data),
        ):
            if fig is not None:
                pdf.savefig(fig)
    return out_path


def text_bboxes_in_figure_fraction(fig: Figure) -> list[dict[str, float | str]]:
    """Test hook (fix round 1 item 4): every text artist's rendered bounding box in
    figure-fraction coordinates (`[0, 1] x [0, 1]` is the page). A wrapped-too-wide line -- the
    pre-fix bug, where the narrative ran roughly 2.3x past the right edge at a too-wide fixed
    width -- shows up here as `x1 > 1.0`.
    """
    canvas = fig.canvas
    renderer = canvas.get_renderer()
    boxes = []
    for ax in fig.axes:
        for artist in ax.texts:
            bbox = artist.get_window_extent(renderer=renderer).transformed(fig.transFigure.inverted())
            boxes.append(
                {
                    "text_preview": artist.get_text()[:40],
                    "x0": bbox.x0, "x1": bbox.x1, "y0": bbox.y0, "y1": bbox.y1,
                }
            )
    return boxes
