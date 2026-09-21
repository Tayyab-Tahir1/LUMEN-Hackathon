"""Run lifecycle REST endpoints: create, poll, ticks, powerflow, actions, cell overrides."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException

from lumen_sim.api import powerflow_glue
from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.runs import ActionDecision, CellOverride, Run, RunManager
from lumen_sim.api.schemas import (
    ActionDecisionRequest,
    ActionDecisionResponse,
    ActionProposal,
    CapacityGapResponse,
    CellOverrideResponse,
    CreateRunRequest,
    RunCreatedResponse,
    RunStatusResponse,
    ScheduleBlockResponse,
    ScheduleResponse,
)
from lumen_sim.data.loaders import InvalidCityIdError
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.rotation_schedule import group_schedule_blocks
from lumen_sim.kpi.capacity_gap import capacity_gap, capacity_gap_levers
from lumen_sim.powerflow.validate import PowerflowResult
from lumen_sim.risk.actions import actions_for_state
from lumen_sim.risk.state_machine import RiskState
from lumen_sim.scenarios.applicability import ApplicabilityError

router = APIRouter(tags=["runs"])
manager = RunManager()


def _get_run(run_id: str) -> Run:
    run = manager.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no run {run_id}")
    return run


def _status_response(run: Run) -> RunStatusResponse:
    return RunStatusResponse(
        run_id=run.id, scenario_id=run.scenario_id, controller_name=run.controller_name,
        status=run.status, n_ticks=run.n_ticks, ticks_completed=len(run.ticks),
        error=run.error, kpis=run.kpis,
        city_id=run.ctx.city.id if run.ctx else None, overlay_summary=run.overlay_summary or None,
    )


def _check_tick_bounds(run: Run, tick: int) -> None:
    """404 for a tick that is never valid (negative) or an already-known-missing run; 425 (Too
    Early) for a tick within the run's horizon that just hasn't been computed yet -- distinguishing
    "will never exist" from "not ready yet" (docs/briefs/S4-fixes.md)."""
    if tick < 0:
        raise HTTPException(status_code=404, detail=f"tick {tick} is never valid")
    if tick >= len(run.ticks):
        raise HTTPException(
            status_code=425, detail=f"tick {tick} not computed yet (have {len(run.ticks)})"
        )


@router.post("/runs", response_model=RunCreatedResponse, dependencies=[Depends(rate_limit)],
             operation_id="create_run")
def create_run(body: CreateRunRequest) -> RunCreatedResponse:
    try:
        run = manager.create(
            body.scenario_id, body.controller_name, body.max_ticks,
            city_id=body.city_id, baseline=body.baseline, force=body.force,
        )
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InvalidCityIdError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApplicabilityError as exc:
        raise HTTPException(status_code=422, detail=exc.reason) from exc
    return RunCreatedResponse(run_id=run.id, status=run.status, n_ticks=run.n_ticks, city_id=body.city_id)


@router.get("/runs/{run_id}", response_model=RunStatusResponse, operation_id="get_run")
def get_run(run_id: str) -> RunStatusResponse:
    return _status_response(_get_run(run_id))


@router.delete("/runs/{run_id}", status_code=204, operation_id="delete_run")
def delete_run(run_id: str) -> None:
    if not manager.delete(run_id):
        raise HTTPException(status_code=404, detail=f"no run {run_id}")


@router.get("/runs/{run_id}/ticks/{tick}", response_model=TickRecord, operation_id="get_run_tick")
def get_run_tick(run_id: str, tick: int) -> TickRecord:
    run = _get_run(run_id)
    _check_tick_bounds(run, tick)
    return run.ticks[tick]


@router.get("/runs/{run_id}/powerflow/{tick}", response_model=PowerflowResult,
            operation_id="get_run_powerflow")
def get_run_powerflow(run_id: str, tick: int) -> PowerflowResult:
    run = _get_run(run_id)
    _check_tick_bounds(run, tick)
    return powerflow_glue.validate_run_tick(run_id, run.ctx.city, run.ticks[tick])


@router.get("/runs/{run_id}/capacity-gap", response_model=CapacityGapResponse,
            operation_id="get_run_capacity_gap")
def get_run_capacity_gap(run_id: str) -> CapacityGapResponse:
    """The capacity-gap KPI (docs/MODEL.md §10a) for this run's already-built scenario/fleet --
    needs no `TickRecord`s, so it works even while the run is still `"pending"`/`"running"` or has
    computed zero ticks so far."""
    run = _get_run(run_id)
    gap = capacity_gap(
        run.ctx.city, run.ctx.fleet.ev_clusters, run.ctx.fleet.gensets, run.ctx.fleet.batteries,
        run.ctx.scenario.weather_series_c, run.ctx.scenario.start,
    )
    levers = capacity_gap_levers(run.scenario_id)
    return CapacityGapResponse(**asdict(gap), levers=[asdict(lv) for lv in levers] if levers else None)


@router.get("/runs/{run_id}/actions", response_model=list[ActionProposal],
            operation_id="list_run_actions")
def list_run_actions(run_id: str) -> list[ActionProposal]:
    """Readiness actions proposed at the run's latest computed tick's risk state (empty before the
    risk engine has stepped, or for a scenario with no precursors declared -- `risk` stays `{}`)."""
    run = _get_run(run_id)
    if not run.ticks:
        return []
    state_ordinal = int(run.ticks[-1].risk.get("state", 0))
    state = list(RiskState)[state_ordinal]
    decided_ids = {d.action_id for d in run.actions_log}
    return [
        ActionProposal(
            action_id=a.id, label=a.label, target=a.target, autonomy=a.autonomy,
            risk_state=state.value, decided=a.id in decided_ids,
        )
        for a in actions_for_state(state)
    ]


@router.post("/runs/{run_id}/actions", response_model=ActionDecisionResponse,
             dependencies=[Depends(rate_limit)], operation_id="decide_run_action")
def decide_action(run_id: str, body: ActionDecisionRequest) -> ActionDecisionResponse:
    """Records an operator's approve/reject decision on a proposed readiness action
    (`risk.actions.ReadinessAction`). Logged for audit (docs/PLAN.md §6.10's approval log); does
    NOT re-run the simulation with the action applied -- ticks are computed once, up front, when
    the run is created (see docs/API.md's "Known limitations"). Applying an approved action to a
    live, re-solving run is future work (an interactive per-tick stepping mode)."""
    run = _get_run(run_id)
    decision = ActionDecision(
        action_id=body.action_id, decision=body.decision, tick=body.tick, note=body.note,
        decided_at=datetime.now(UTC),
    )
    run.actions_log.append(decision)
    return ActionDecisionResponse(
        action_id=decision.action_id, decision=decision.decision, tick=decision.tick,
        note=decision.note, decided_at=decision.decided_at,
    )


@router.get("/runs/{run_id}/schedule", response_model=ScheduleResponse, operation_id="get_run_schedule")
def get_run_schedule(run_id: str, group: str) -> ScheduleResponse:
    """The rotating-outage schedule's real on/reduced/off blocks for `group` over this run's
    computed ticks so far (docs/API.md "Rotation timetable") -- derived from `TickRecord.cells`'
    real served/shed kW (S8 bug fix, Opus review HIGH #6: NOT from a controller's self-reported
    `forced_off_cell_ids`/`tier_exempt`, which `lumen_milp` never sets and which misrepresented a
    tier-exempt cell's partial service as fully "off"), honest for whichever controller actually
    ran. 404 for an unknown run or a `group` with zero matching cells in this run's city."""
    run = _get_run(run_id)
    cell_ids = frozenset(c.id for c in run.ctx.city.cells if c.group_id == group)
    if not cell_ids:
        raise HTTPException(status_code=404, detail=f"no cells in group {group!r}")
    # Snapshot once (S8 bug fix, Opus review MEDIUM #11): `run.ticks` is a plain list the run's own
    # background thread appends to while `status == "running"`, with no lock. Reading it twice
    # (once to build `blocks`, once via `len()`) could observe two different lengths if a tick
    # lands in between, making `ticks_completed` disagree with what `blocks` actually covers.
    ticks = list(run.ticks)
    blocks = group_schedule_blocks(ticks, cell_ids)
    return ScheduleResponse(
        run_id=run_id, group_id=group, cell_ids=sorted(cell_ids),
        ticks_completed=len(ticks), horizon_ticks=run.n_ticks,
        blocks=[ScheduleBlockResponse(**asdict(b)) for b in blocks],
    )


@router.post("/runs/{run_id}/cells/{cell_id}/shed", response_model=CellOverrideResponse,
             dependencies=[Depends(rate_limit)], operation_id="shed_cell")
def shed_cell(run_id: str, cell_id: str, tick: int = 0) -> CellOverrideResponse:
    return _record_cell_override(run_id, cell_id, "shed", tick)


@router.post("/runs/{run_id}/cells/{cell_id}/restore", response_model=CellOverrideResponse,
             dependencies=[Depends(rate_limit)], operation_id="restore_cell")
def restore_cell(run_id: str, cell_id: str, tick: int = 0) -> CellOverrideResponse:
    return _record_cell_override(run_id, cell_id, "restore", tick)


def _record_cell_override(run_id: str, cell_id: str, op: str, tick: int) -> CellOverrideResponse:
    run = _get_run(run_id)
    if cell_id not in {c.id for c in run.ctx.city.cells}:
        raise HTTPException(status_code=404, detail=f"no cell {cell_id} in this run's city")
    override = CellOverride(cell_id=cell_id, op=op, tick=tick, decided_at=datetime.now(UTC))
    run.cell_overrides.append(override)
    return CellOverrideResponse(cell_id=cell_id, op=op, tick=tick, decided_at=override.decided_at)
