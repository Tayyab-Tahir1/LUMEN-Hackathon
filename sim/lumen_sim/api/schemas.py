"""Pydantic request/response schemas for the REST API. `TickRecord`, `City`, `EleringSnapshot` and
`WeatherSnapshot` are already pydantic models defined at their source (engine/records.py, domain,
data/elering.py, data/weather.py) and are used directly as response models -- they are not
redefined here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from lumen_sim.api.registry import CONTROLLER_NAMES


class CreateRunRequest(BaseModel):
    scenario_id: str
    controller_name: str = Field(description=f"one of {CONTROLLER_NAMES}")
    max_ticks: int | None = Field(
        default=None, ge=1, description="cap the run short of the scenario's full horizon (demo/smoke use)"
    )


class RunCreatedResponse(BaseModel):
    run_id: str
    status: str
    n_ticks: int


class RunStatusResponse(BaseModel):
    run_id: str
    scenario_id: str
    controller_name: str
    status: Literal["pending", "running", "completed", "failed"]
    n_ticks: int
    ticks_completed: int
    error: str | None = None
    kpis: dict | None = None


class ActionDecisionRequest(BaseModel):
    action_id: str
    decision: Literal["approved", "rejected"]
    tick: int = 0
    note: str | None = None


class ActionDecisionResponse(BaseModel):
    action_id: str
    decision: str
    tick: int
    note: str | None
    decided_at: datetime


class ActionProposal(BaseModel):
    """One readiness action the risk engine proposes at the run's current state (`risk.actions`),
    plus whether an operator has already decided on it (`POST /runs/{id}/actions`)."""

    action_id: str
    label: str
    target: str
    autonomy: Literal["L0", "L1", "L2", "L3"]
    risk_state: str
    decided: bool


class CellOverrideResponse(BaseModel):
    cell_id: str
    op: Literal["shed", "restore"]
    tick: int
    decided_at: datetime


class AlertRequest(BaseModel):
    segment: str
    text: str
    channel: Literal["pwa_push", "sms", "cell_broadcast", "radio"] = "pwa_push"


class AlertResponse(BaseModel):
    alert_id: str
    segment: str
    text: str
    channel: str
    created_at: datetime


class CitySummary(BaseModel):
    id: str
    name: str


class CapacityGapLever(BaseModel):
    """One documented, hand-worked lever against the worst-hour gap (docs/MODEL.md §10a)."""

    label: str
    added_kw: float
    closes_gap_alone: bool


class CapacityGapResponse(BaseModel):
    """`kpi.capacity_gap.CapacityGapResult`'s fields, as the standalone-endpoint response shape
    (M6): the critical-tier demand vs available DER power at the scenario's worst hour. `levers`
    is the docs/MODEL.md §10a lever breakdown when it's been worked out for this scenario
    (`tallinn_coldsnap` today), `None` otherwise -- exposed "where known", not fabricated."""

    worst_hour: int
    demand_kw: float
    gensets_kw: float
    v2g_kw: float
    backup_packs_kw: float
    gap_kw: float
    levers: list[CapacityGapLever] | None = None


class ScenarioSummary(BaseModel):
    id: str
    event_name: str
    source: str | None = None
    event_date: str | None = None
    narrative: str | None = None
    as_happened_summary: str | None = None
    current_practice_baseline: str | None = None


class CompareCreatedResponse(BaseModel):
    compare_id: str
    status: str
    controllers: list[str]


class CompareStatusResponse(BaseModel):
    compare_id: str
    scenario_id: str
    status: Literal["pending", "running", "completed", "failed"]
    error: str | None = None
    results: dict[str, dict] | None = None


class ConsumerPersonaResponse(BaseModel):
    persona: str
    outage_group: str
    share_ring: list[str]
    consumption_kwh_by_hour: list[float]
    price_eur_per_mwh_by_hour: list[float]
    off_peak_cost_eur: float
    peak_cost_eur: float
    ev_session: dict | None = None
    pv_production_kwh_by_hour: list[float] | None = None
    export_earnings_eur: float
    co2_avoided_kg: float
