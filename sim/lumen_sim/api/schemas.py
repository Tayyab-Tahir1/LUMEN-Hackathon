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
    cell_id: str  # S7 addition (docs/API.md): the persona's assigned cell, not just its group
    district_id: str  # S7 addition: the cell's district, for the onboarding "load this profile" path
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


class CheckinRequest(BaseModel):
    """One citizen welfare check-in from the PWA (docs/briefs/S7-lumen-web.md): a lightweight
    "I'm ok" / "I need help" / "there's an outage here" / "I can volunteer my EV" signal, tied to
    the cell the citizen is reporting from."""

    persona: str | None = Field(default=None, max_length=80)
    profile_id: str | None = Field(default=None, max_length=80)
    cell_id: str = Field(max_length=80)
    kind: Literal["ok", "need_help", "outage", "volunteer_ev"]
    note: str | None = Field(default=None, max_length=280)
    hub_id: str | None = Field(default=None, max_length=80)
    car_kwh: float | None = None


class CheckinResponse(CheckinRequest):
    checkin_id: str
    created_at: datetime


class WelfareCellCount(BaseModel):
    cell_id: str
    ok: int
    need_help: int
    outage: int
    volunteer_ev: int


class WelfareResponse(BaseModel):
    """`GET /runs/{id}/welfare`'s aggregated view of every checked-in citizen (see
    `routes_citizen.get_run_welfare`'s docstring for the honest "single global demo store, not
    partitioned per run" caveat)."""

    run_id: str
    counts_by_cell: list[WelfareCellCount]
    need_help: list[CheckinResponse]
    volunteer_evs: list[CheckinResponse]


class DepotInventoryResponse(BaseModel):
    """`GET /depots/{city}`: `DerInventoryResponse` pre-filtered to fleet types `bus`/`van` for the
    depot-operator view -- same cluster-level shapes, not individual vehicles (`domain/ders.py`'s
    "the MILP dispatches clusters, not individual vehicles" doctrine)."""

    city_id: str
    scenario_id: str
    depots: list[DerAssetRow]
    summary: DerInventorySummary


class CitizenVehicleProfile(BaseModel):
    model_id: str
    make: str
    model: str
    year: int
    battery_kwh: float = Field(gt=0)
    ac_kw: float = Field(gt=0)
    dc_kw: float | None = None
    v2g_capable: bool
    home_charger: Literal["none", "ac11", "ac22", "bidirectional"]
    usual_departure_time: str
    min_soc_at_departure_pct: float = Field(ge=0, le=100)


class CitizenV2GConsent(BaseModel):
    participation: Literal["home_only", "crisis_only", "always"]
    reserve_soc_pct: float = Field(ge=10, le=80)
    opt_in: bool
    notification: Literal["push", "in_app"]
    contact_preference: Literal["push", "sms", "call"] = "push"


class CitizenProfileRequest(BaseModel):
    """A citizen's PWA household profile: identity/location, dwelling and vehicle/V2G details used
    to personalise crisis guidance. In-memory/demo-scoped (see `routes_citizen.py`'s module
    docstring) -- not a real customer registry."""

    name: str = Field(min_length=1, max_length=80)
    address: str = Field(min_length=1, max_length=160)
    cell_id: str = Field(max_length=80)
    district_id: str = Field(max_length=80)
    outage_group: str = Field(max_length=80)
    language: Literal["et", "ru", "en", "uk"]
    household_size: int = Field(ge=1, le=20)
    medical_dependency: bool
    home_type: Literal["flat", "house"]
    heating: Literal["district", "heat_pump", "electric", "gas"]
    has_pv: bool
    pv_kwp: float | None = Field(default=None, ge=0)
    has_battery: bool
    battery_kwh: float | None = Field(default=None, ge=0)
    vehicle: CitizenVehicleProfile | None = None
    v2g: CitizenV2GConsent | None = None


class CitizenProfileResponse(CitizenProfileRequest):
    profile_id: str
    created_at: datetime
    updated_at: datetime


class DemandBandPoint(BaseModel):
    hour: datetime
    p10_mw: float
    p50_mw: float
    p90_mw: float


class EvAvailabilitySeries(BaseModel):
    fleet_type: str
    share: list[float]


class ArtifactProvenance(BaseModel):
    """One `sim/models/*.pkl`'s on-stage provenance (S7 fix round 1 item 13) -- lets the console
    show "live model" vs "fallback" with a hash a reviewer can match against `docs/ML.md`."""

    present: bool
    sha256_short: str | None = None


class ForecastResponse(BaseModel):
    """S7 (docs/ML.md): demand p10/p50/p90 band, PV kW-per-kWp, and EV plug-in-availability share
    per fleet type, one point per hour of `horizon_h`. `demand_source` is "model" when
    `sim/models/demand_lgbm.pkl` was loaded, "fallback_climatology" otherwise -- the response shape
    is identical either way (docs/briefs/S7-lumen-ml.md's graceful-fallback requirement).
    `artifacts` reports every S7 model's presence + content hash, regardless of whether this
    particular response used it."""

    city_id: str
    start: datetime
    horizon_h: int
    demand: list[DemandBandPoint]
    demand_source: str
    pv_kw_per_kwp: list[float]
    ev_availability: list[EvAvailabilitySeries]
    artifacts: dict[str, ArtifactProvenance]
