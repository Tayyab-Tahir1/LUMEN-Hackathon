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


class DerAssetRow(BaseModel):
    """One DER asset in the twin's inventory (`GET /cities/{id}/ders`). Fields that don't apply to
    `kind` are `None` -- same convention as `engine.records.DerAssetRecord`."""

    asset_id: str
    cell_id: str
    kind: Literal["ev_cluster", "battery", "genset", "pv"]
    fleet_type: Literal["private", "bus", "van", "taxi"] | None = None
    n_vehicles: int | None = None
    capacity_kwh: float | None = None
    v2g_share: float | None = None
    v2g_pool_kwh: float | None = None
    charger_kw: float | None = None  # ev_cluster only: per-vehicle charger rating
    power_kw: float | None = None  # rated discharge/output
    fuel_hours: float | None = None
    site_id: str | None = None


class DerFleetTypeTotals(BaseModel):
    fleet_type: str
    n_vehicles: int
    capacity_kwh: float
    power_kw: float  # total rated V2G discharge/output power across the fleet type


class DerInventorySummary(BaseModel):
    by_fleet_type: list[DerFleetTypeTotals]
    battery_capacity_kwh: float
    battery_power_kw: float
    genset_power_kw: float
    genset_count: int
    pv_capacity_kwp: float  # always 0.0 today -- see DerInventoryResponse's docstring


class DerInventoryResponse(BaseModel):
    """`GET /cities/{id}/ders`: the twin's DER inventory, run-invariant (built fresh from a
    scenario's static fleet, not any particular run's state). No PV asset is synthesised anywhere
    in the engine today (`data.synth_fleet.build_pv_and_batteries` is a documented S8 placeholder
    that always returns `()`) -- `ders` has no `pv` rows and `summary.pv_capacity_kwp` is `0.0`."""

    city_id: str
    scenario_id: str
    ders: list[DerAssetRow]
    summary: DerInventorySummary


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
