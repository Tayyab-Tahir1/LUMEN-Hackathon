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
from lumen_sim.data.elering import EleringSnapshot


class CreateRunRequest(BaseModel):
    scenario_id: str
    controller_name: str = Field(description=f"one of {CONTROLLER_NAMES}")
    max_ticks: int | None = Field(
        default=None, ge=1, description="cap the run short of the scenario's full horizon (demo/smoke use)"
    )
    city_id: str = Field(default="tallinn", description="which committed city pack to run on")
    baseline: bool = Field(
        default=False,
        description="true skips this city's bring-your-data overlay and runs the untouched OSM pack",
    )
    force: bool = Field(
        default=False,
        description=(
            "true bypasses scenario_id/city_id applicability (scenarios.applicability) -- without "
            "it, a non-applicable pair (e.g. tallinn_coldsnap on valencia) 422s with the reason"
        ),
    )


class RunCreatedResponse(BaseModel):
    run_id: str
    status: str
    n_ticks: int
    city_id: str


class RunStatusResponse(BaseModel):
    run_id: str
    scenario_id: str
    controller_name: str
    status: Literal["pending", "running", "completed", "failed"]
    n_ticks: int
    ticks_completed: int
    error: str | None = None
    kpis: dict | None = None
    city_id: str | None = None
    overlay_summary: dict[str, int] | None = None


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


class CityGridLiveResponse(BaseModel):
    """Per-city wrapper around `EleringSnapshot` (S8 pilot fix round 1 Phase B item 13): Elering is
    Estonia's TSO and has no equivalent public feed integrated for Helsinki (Fingrid) or Valencia
    (REE) yet, so `grid_live` is `null` with `note` explaining why for every city but Tallinn,
    instead of the endpoint 404ing or fabricating a number."""

    city_id: str
    tso: str | None
    grid_live: EleringSnapshot | None
    note: str | None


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
    title: str = Field(
        description="city-neutral display name for a scenario picker, city-parameterised when "
        "`?city_id=` is given (e.g. \"Cold snap (−26 °C)\" for Helsinki) -- unlike "
        "`event_name`/`id`, never names a specific city on its own"
    )
    source: str | None = None
    event_date: str | None = None
    narrative: str | None = None
    as_happened_summary: str | None = None
    current_practice_baseline: str | None = None
    applicable: bool = Field(
        default=True,
        description="whether this preset makes sense for the `?city_id=` given (scenarios.applicability)",
    )
    reason: str | None = Field(
        default=None, description="why `applicable` is false, e.g. 'not a cold-climate design condition'"
    )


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


class WeekOnWeek(BaseModel):
    """Illustrative week-over-week usage comparison -- no real multi-week meter history exists in
    this project (docs/API.md "Everyday-mode data"), same documented-synthetic convention as
    `personas._LOAD_SHAPE`."""

    this_week_kwh: float
    last_week_kwh: float
    delta_pct: float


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
    # S8 additions (docs/API.md "Everyday-mode data")
    carbon_g_per_kwh_by_hour: list[float]
    pv_forecast_kw: list[float] | None = None
    week_on_week: WeekOnWeek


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
    # S8 vulnerable segment: server-computed only (not a `CheckinRequest` field a client can set) --
    # true iff `profile_id` resolves to a stored profile with `medical_dependency: true`.
    priority: bool = False


class VulnerableSegmentCellCount(BaseModel):
    cell_id: str
    count: int


class VulnerableSegmentResponse(BaseModel):
    """`GET /citizen/segments/vulnerable`: the real audience behind the `vulnerable` alert segment --
    every stored profile with `medical_dependency: true` (docs/API.md "Vulnerable segment").

    S8 bug fix (Opus review CRITICAL #2): this endpoint is unauthenticated (an operator preview),
    so it must never return per-person identifiers -- the old `profile_ids: list[str]` field let
    anyone call it, collect every vulnerable citizen's `profile_id`, and then read/delete their full
    PII via `GET`/`DELETE /citizen/profiles/{id}` (also unauthenticated until this fix). Aggregate
    counts per cell instead -- an operator still learns "how many, where" without a per-person key.
    """

    count: int
    by_cell: list[VulnerableSegmentCellCount]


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


class CitizenProfileCreatedResponse(CitizenProfileResponse):
    """`POST /citizen/profiles`'s response only (S8 bug fix, Opus review CRITICAL #2):
    `profile_token` is the per-profile secret the caller must echo back as `X-Profile-Token` for
    every `GET`/`DELETE /citizen/profiles/{id}`, `GET .../everyday`, and any check-in carrying this
    `profile_id` -- issued once, here, and never re-served by `GET /citizen/profiles/{id}` (which
    still returns the plain `CitizenProfileResponse`, so reading a profile back can never leak the
    token needed to read/delete it)."""

    profile_token: str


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


class LiveFeedStatus(BaseModel):
    last_fetch: datetime | None
    age_s: float | None
    ok: bool
    # S8 bug fix (Opus review MEDIUM #9): `ok` alone can't tell a caller "this feed loaded fine but
    # the snapshot is old" -- `stale` is true when the feed failed to load at all, OR its age
    # exceeds `routes_misc.LIVE_FEED_STALE_THRESHOLD_S` (a documented demo threshold, not a real SLA).
    stale: bool


class EleringFeedStatus(LiveFeedStatus):
    live_mode: bool


class LiveStatusResponse(BaseModel):
    """`GET /live/status` (docs/API.md "Live toggle")."""

    elering: EleringFeedStatus
    weather: LiveFeedStatus


class LiveRefreshFeedResult(BaseModel):
    ok: bool
    stale: bool
    error: str | None = None


class LiveRefreshRequest(BaseModel):
    # S8 bug fix (Opus review MEDIUM #9): `enable: false` turns live mode back off without a
    # process restart -- previously the only way to leave live mode was to restart the API
    # (`live_state`'s module docstring's "no explicit off switch" was a real gap, not just stale
    # wording). Omitted/`true` behaves exactly as before: refetch both feeds, flip live mode on if
    # either succeeds.
    enable: bool | None = None


class LiveRefreshResponse(BaseModel):
    """`POST /live/refresh` (docs/API.md "Live toggle"): each feed refreshed independently, one's
    failure never blocks the other."""

    elering: LiveRefreshFeedResult
    weather: LiveRefreshFeedResult
    live_mode: bool


class HubVehicleAssignmentResponse(BaseModel):
    vehicle_id: str
    source: Literal["checkin", "synthetic"]
    distance_km: float
    soc_arrival_pct: float
    kw_committed: float
    kwh_committed: float


class HubQueueEntry(BaseModel):
    vehicle_id: str
    distance_km: float


class HubResponse(BaseModel):
    hub_id: str
    site_id: str
    name: str
    cell_id: str
    tier: str
    v2g_capable: bool
    powered: bool
    chargers: int
    assigned: list[HubVehicleAssignmentResponse]
    kw_committed: float
    kwh_committed: float
    queue: list[HubQueueEntry]


class RunHubsResponse(BaseModel):
    """`GET /runs/{id}/hubs` (docs/API.md "Mobile hub assignment")."""

    run_id: str
    tick: int
    hubs: list[HubResponse]


class CellGroupResponse(BaseModel):
    """`GET /cells/{cell_id}/group`: static twin data, no run needed."""

    cell_id: str
    group_id: str
    district_id: str


class ScheduleBlockResponse(BaseModel):
    start_tick: int
    start_time: datetime
    end_tick: int
    end_time: datetime
    # S8 bug fix (Opus review HIGH #6): "reduced" added -- a group derived from real per-tick
    # served/shed data (not a controller's self-reported forced_off_cells/tier_exempt, which
    # `lumen_milp` never sets and Lviv's tier_exempt selective shedding misrepresented as fully
    # "off") can be partially curtailed without being fully dark.
    state: Literal["on", "reduced", "off"]
    fraction_off_at_start: float


class ScheduleResponse(BaseModel):
    """`GET /runs/{id}/schedule?group=`: the rotating-outage schedule's real on/off blocks for one
    hashed cell-group, derived from the run's own computed ticks (docs/API.md "Rotation
    timetable")."""

    run_id: str
    group_id: str
    cell_ids: list[str]
    ticks_completed: int
    horizon_ticks: int
    blocks: list[ScheduleBlockResponse]


class CreateReplayRequest(BaseModel):
    preset_id: str


class ReplayCreatedResponse(BaseModel):
    """`POST /replays` (docs/API.md "Replays"): starts (or reuses, if already cached/in-flight) a
    background replay compute -- never blocks the caller, mirroring `RunCreatedResponse`."""

    replay_id: str
    status: Literal["pending", "running", "completed", "failed"]


class ReplayListEntry(BaseModel):
    preset_id: str
    event_name: str
    cached: bool
    # S8 bug fix (Opus review decision, Lumen supervisor fable): `estlink_import_cap` is the one
    # preset where Lumen's DER dispatch has a genuine, documented architectural gap (see
    # docs/ENGINE.md "Known limitations") rather than a real Lumen-vs-baseline comparison -- `demo`
    # false plus `limitation` lets a caller warn a viewer instead of presenting it as a normal win.
    demo: bool = True
    limitation: str | None = None
    # S8 bug fix (Opus review MEDIUM #10): `chp_loss` runs the exact same scenario as
    # `tallinn_coldsnap` (no CHP asset exists in the domain model yet) -- `proxy: true` says so
    # explicitly instead of letting a viewer discover two presets are byte-identical on their own.
    proxy: bool = False


class ReplayPendingResponse(BaseModel):
    """`GET /replays/{id}` (HTTP 202) while a replay compute is still in flight -- see docs/API.md
    "Replays": this route never solves, so an in-progress compute is reported, not awaited."""

    replay_id: str
    status: Literal["pending", "running"]
    progress: float
