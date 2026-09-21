"""Assembles the plain-data content of an exercise / after-action report (docs/briefs/
S8-lumen-pilot.md deliverable 4) from a live `api.runs.Run` -- narrative, risk timeline, survival
hours vs current practice, top gaps, agent proposals/decisions, and a check-ins summary.

Deliberately has no PDF/JSON rendering in it: `report.pdf.render_pdf` and
`report.json_report.build_json` both take the same `ReportData` this module produces, so the two
output formats can never drift from each other or from what a test asserts about the content.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from lumen_sim.domain import Tier
from lumen_sim.scenarios.assets import build_baselines
from lumen_sim.scenarios.library import PRESETS

logger = logging.getLogger(__name__)

TOP_GAPS_LIMIT = 10
ACTIONS_LIMIT = 20


@dataclass(frozen=True)
class BaselineComparison:
    baseline_name: str
    survival_hours_by_tier: dict[str, float]


@dataclass(frozen=True)
class ReportData:
    run_id: str
    scenario_id: str
    controller_name: str
    city_name: str
    generated_at: datetime
    horizon_h: float
    n_ticks: int
    narrative: str
    survival_hours_by_tier: dict[str, float]
    essential_shed_kwh_by_tier: dict[str, float]
    comfort_shed_kwh_by_tier: dict[str, float]
    compare: BaselineComparison | None
    top_gaps: list[str]
    top_gaps_total: int  # before the TOP_GAPS_LIMIT truncation, so a renderer can say "...and N more"
    actions: list[dict[str, Any]]
    actions_total: int
    checkins: dict[str, Any] | None


def _narrative_for(scenario_id: str, controller_name: str) -> str:
    preset = PRESETS.get(scenario_id)
    if preset is None:
        return f"Custom run of scenario '{scenario_id}' under controller '{controller_name}'."
    return preset.narrative


def _compare_against_current_practice(run: Any) -> BaselineComparison | None:
    """Re-runs the scenario's own documented current-practice baseline (if this run used a
    different controller) for the same city/fleet/horizon, so the report can show the delta
    Lumen's coordinated dispatch makes -- not just this run's own numbers in isolation.

    Builds the `Stepper` through `api.runs.build_stepper` (not a hand-rolled one) so the
    comparison run gets exactly the same wiring a real run does -- damaged edges and, critically,
    the same `risk_signals_by_tick` a live run computes; a hand-rolled `Stepper` silently omitted
    both, which would have made `cyber_scada` baseline comparisons apples-to-oranges (M8). The
    baseline controller is also wrapped with `wrap_for_risk` for the same reason.
    """
    # Local import: `api.runs` is the framework-free run-registry module (no FastAPI import of its
    # own), but importing it from here would make `report.build` depend on the whole API layer at
    # module-import time; a local import keeps that dependency lazy for callers (e.g. tests) that
    # never need the compare path.
    from lumen_sim.api.runs import build_stepper, wrap_for_risk

    preset = PRESETS.get(run.scenario_id)
    if preset is None or run.ctx is None:
        return None
    baseline_id = preset.current_practice_baseline
    if baseline_id == run.controller_name:
        return None  # this run already *is* the current-practice baseline

    baselines = build_baselines(run.ctx.city, run.ctx.fleet)
    baseline_controller = baselines.get(baseline_id)
    if baseline_controller is None:
        return None

    stepper = build_stepper(run.ctx, run.n_ticks)
    wrapped_controller = wrap_for_risk(baseline_controller, run.ctx, run.n_ticks)
    baseline_result = stepper.run(wrapped_controller, n_ticks=run.n_ticks)
    return BaselineComparison(
        baseline_name=baseline_id,
        survival_hours_by_tier={t.value: h for t, h in baseline_result.survival_hours_by_tier.items()},
    )


def _top_gaps(run: Any) -> list[str]:
    """Critical (T0/T0-D) sites still unserved at the run's last tick, plus critical sites that
    carry no genset of their own and are not hosted by any dispatchable asset in the fleet --
    the same two gap categories docs/PILOT.md §3's KPI table names."""
    gaps: list[str] = []
    if run.ticks:
        last_tick = run.ticks[-1]
        shedding_cells = {
            row.cell_id for row in last_tick.cells if row.tier in ("T0", "T0D") and row.essential_shed_kw > 0
        }
        for site in run.ctx.city.sites if run.ctx else ():
            if site.tier in (Tier.T0, Tier.T0D) and site.cell_id in shedding_cells:
                gaps.append(f"{site.name} ({site.tier.value}) unserved at the run's final tick")

    if run.ctx:
        hosted_site_ids = set(run.ctx.fleet.host_site_ids.values())
        for site in run.ctx.city.sites:
            if site.tier in (Tier.T0, Tier.T0D) and not site.opaque and site.id not in hosted_site_ids:
                gaps.append(f"{site.name} ({site.tier.value}) has no backup generator or battery")

    return gaps[:TOP_GAPS_LIMIT], len(gaps)


def _actions(run: Any) -> tuple[list[dict[str, Any]], int]:
    all_actions = [
        {
            "action_id": a.action_id,
            "decision": a.decision,
            "tick": a.tick,
            "note": a.note,
            "decided_at": a.decided_at.isoformat(),
        }
        for a in run.actions_log
    ]
    return all_actions[:ACTIONS_LIMIT], len(all_actions)


def _checkins_summary(run: Any) -> dict[str, Any] | None:
    """Best-effort reuse of `routes_citizen.get_run_welfare`'s tally -- returns `None` (not an
    error) if the citizen router isn't wired up in whatever process calls this, so a report can
    still be built for a run with no citizen check-ins at all.

    Only `HTTPException` (the documented "no run with this id" 404 `get_run_welfare` itself raises)
    is swallowed into `None`; anything else is a real bug and is logged, not hidden (fix round 1
    item 11 -- a bare `except Exception` previously hid a genuine `AttributeError`/`TypeError` the
    same way it hid an expected 404).
    """
    from fastapi import HTTPException

    try:
        from lumen_sim.api.routes_citizen import get_run_welfare
    except ImportError:
        return None
    try:
        welfare = get_run_welfare(run.id)
    except HTTPException:
        return None
    except Exception:
        logger.exception("get_run_welfare failed unexpectedly for run %s; omitting checkins", run.id)
        return None
    total_checkins = sum(
        c.ok + c.need_help + c.outage + c.volunteer_ev for c in welfare.counts_by_cell
    )
    return {
        "total_checkins": total_checkins,
        "cells_reporting": len(welfare.counts_by_cell),
        "need_help_open": len(welfare.need_help),
        "volunteer_evs_offered": len(welfare.volunteer_evs),
    }


# Per-run cache (fix round 1 item 3): `.report.json` and `.report.pdf` both call
# `build_report_data`, which recomputes a full `_compare_against_current_practice` simulation --
# without this, viewing both formats for one run silently doubled the compute cost, and refreshing
# either page re-ran it again. Keyed by run id; a completed run's data is immutable (a `Run`'s
# `result`/`ctx`/`actions_log` are never mutated after `status` flips to `"completed"`), so there
# is no invalidation to do beyond process lifetime -- the same "one process, one demo" scope
# `api.runs.RunManager` already documents for itself.
_REPORT_DATA_CACHE: dict[str, ReportData] = {}


def build_report_data(run: Any) -> ReportData:
    """`run` is an `api.runs.Run` (typed loosely as `Any` here to avoid a hard import-time
    dependency on the API layer from a module `citypack`/tests may want to exercise standalone)."""
    if run.status != "completed" or run.result is None:
        raise ValueError(f"run '{run.id}' is not completed yet (status={run.status!r})")

    cached = _REPORT_DATA_CACHE.get(run.id)
    if cached is not None:
        return cached

    result = run.result
    top_gaps, top_gaps_total = _top_gaps(run)
    actions, actions_total = _actions(run)
    data = ReportData(
        run_id=run.id,
        scenario_id=run.scenario_id,
        controller_name=run.controller_name,
        city_name=run.ctx.city.name if run.ctx else run.scenario_id,
        generated_at=datetime.now(UTC),
        horizon_h=run.ctx.scenario.horizon_h if run.ctx else run.n_ticks / 4,
        n_ticks=run.n_ticks,
        narrative=_narrative_for(run.scenario_id, run.controller_name),
        survival_hours_by_tier={t.value: h for t, h in result.survival_hours_by_tier.items()},
        essential_shed_kwh_by_tier={t.value: v for t, v in result.essential_shed_kwh_by_tier.items()},
        comfort_shed_kwh_by_tier={t.value: v for t, v in result.comfort_shed_kwh_by_tier.items()},
        compare=_compare_against_current_practice(run),
        top_gaps=top_gaps,
        top_gaps_total=top_gaps_total,
        actions=actions,
        actions_total=actions_total,
        checkins=_checkins_summary(run),
    )
    _REPORT_DATA_CACHE[run.id] = data
    return data
