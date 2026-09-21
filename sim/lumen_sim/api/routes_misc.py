"""Cities, scenario library, live/offline data feeds, alerts, and consumer personas."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from lumen_sim.api import live_state, routes_citizen
from lumen_sim.api import personas as personas_module
from lumen_sim.api.der_inventory import DEFAULT_SCENARIO_ID, build_der_inventory
from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.registry import build_context, scenario_description, scenario_ids
from lumen_sim.api.schemas import (
    AlertRequest,
    AlertResponse,
    ArtifactProvenance,
    CapacityGapResponse,
    CellGroupResponse,
    CityGridLiveResponse,
    CitySummary,
    ConsumerPersonaResponse,
    DemandBandPoint,
    DerInventoryResponse,
    EleringFeedStatus,
    EvAvailabilitySeries,
    ForecastResponse,
    LiveFeedStatus,
    LiveRefreshFeedResult,
    LiveRefreshRequest,
    LiveRefreshResponse,
    LiveStatusResponse,
    ScenarioSummary,
)
from lumen_sim.data import elering, weather
from lumen_sim.data.elering import EleringSnapshot
from lumen_sim.data.loaders import available_city_ids, city_meta, load_city
from lumen_sim.data.weather import WeatherSnapshot
from lumen_sim.domain import City, FleetType
from lumen_sim.kpi.capacity_gap import capacity_gap, capacity_gap_levers
from lumen_sim.ml import forecast as ml_forecast
from lumen_sim.ml import loader as ml_loader
from lumen_sim.scenarios.applicability import ApplicabilityError
from lumen_sim.scenarios.assets import augment_with_synthetic_assets

router = APIRouter(tags=["misc"])


def _supported_cities() -> tuple[str, ...]:
    """Every committed city pack (S8 pilot fix round 1 Phase B item 13) -- discovered fresh each
    call from `sim/data/*/city.json` rather than a hardcoded tuple, so a new pack dropped in by
    `init_city.py` is reachable without a code change or process restart. A plain glob, called from
    a handful of low-traffic endpoints -- not worth caching."""
    return tuple(available_city_ids())


@router.get("/cities", response_model=list[CitySummary], operation_id="list_cities")
def list_cities() -> list[CitySummary]:
    return [
        CitySummary(id=city_id, name=city_meta(city_id).get("name", city_id.capitalize()))
        for city_id in _supported_cities()
    ]


@router.get("/cities/{city_id}", response_model=City, operation_id="get_city")
def get_city(city_id: str) -> City:
    if city_id not in _supported_cities():
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    try:
        return augment_with_synthetic_assets(load_city(city_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/cells/{cell_id}/group", response_model=CellGroupResponse, operation_id="get_cell_group")
def get_cell_group(cell_id: str) -> CellGroupResponse:
    """Static twin data (`Cell.group_id`/`district_id`), no run needed -- docs/API.md "Rotation
    timetable"."""
    city = load_city("tallinn")
    for cell in city.cells:
        if cell.id == cell_id:
            return CellGroupResponse(cell_id=cell.id, group_id=cell.group_id, district_id=cell.district_id)
    raise HTTPException(status_code=404, detail=f"no cell {cell_id}")


@router.get("/cities/{city_id}/ders", response_model=DerInventoryResponse, operation_id="get_city_ders")
def get_city_ders(city_id: str, scenario_id: str = DEFAULT_SCENARIO_ID) -> DerInventoryResponse:
    """DER inventory for the twin (docs/API.md): run-invariant, built fresh from `scenario_id`'s
    static fleet -- no run needs to exist. Defaults to the cold-snap preset, the same fleet the
    Tallinn twin's runs use by default; gensets/backup batteries are sized off that scenario's
    coldest hour, so a different `scenario_id` can return different genset/battery rows (the EV
    fleet itself does not vary by scenario)."""
    if city_id not in _supported_cities():
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    try:
        ctx = build_context(scenario_id, city_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApplicabilityError as exc:
        raise HTTPException(status_code=422, detail=exc.reason) from exc
    return build_der_inventory(city_id, ctx)


@router.get("/scenarios", response_model=list[ScenarioSummary], operation_id="list_scenarios")
def list_scenarios(city_id: str = "tallinn") -> list[ScenarioSummary]:
    """`city_id` (docs/briefs/S8-pilot-scenarios.md item 4) drives each preset's `applicable`/
    `reason`/city-parameterised `title` -- defaults to `"tallinn"` so an existing caller that does
    not pass one keeps seeing exactly what it saw before this round.

    S8 pilot fix round 2 item 1: an unknown/malformed `city_id` used to 500 (`scenario_description`
    -> `applicability.evaluate` -> `city_meta` raising uncaught) -- checked upfront like every other
    `city_id`-taking endpoint in this file, for a clean 404 instead."""
    if city_id not in _supported_cities():
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    return [ScenarioSummary(**scenario_description(sid, city_id)) for sid in scenario_ids()]


@router.get("/scenarios/{scenario_id}/capacity-gap", response_model=CapacityGapResponse,
            operation_id="get_scenario_capacity_gap")
def get_scenario_capacity_gap(scenario_id: str, city_id: str = "tallinn") -> CapacityGapResponse:
    """The capacity-gap KPI (docs/MODEL.md §10a) for a scenario with no run required at all -- the
    pitch-slide number the demo can hit instantly instead of waiting on a multi-minute MILP run.

    S8 pilot fix round 2 item 2: `dana_flood`'s capacity-gap with the default `city_id="tallinn"`
    (the web app's own call shape) used to 500 -- `ApplicabilityError` (not applicable) now maps to
    422 with the reason, same as every other scenario/city-pair-checking endpoint."""
    if city_id not in _supported_cities():
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    try:
        ctx = build_context(scenario_id, city_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApplicabilityError as exc:
        raise HTTPException(status_code=422, detail=exc.reason) from exc
    gap = capacity_gap(
        ctx.city, ctx.fleet.ev_clusters, ctx.fleet.gensets, ctx.fleet.batteries,
        ctx.scenario.weather_series_c, ctx.scenario.start,
    )
    levers = capacity_gap_levers(scenario_id)
    return CapacityGapResponse(**asdict(gap), levers=[asdict(lv) for lv in levers] if levers else None)


@router.get("/weather/{city_id}", response_model=WeatherSnapshot, operation_id="get_weather")
def get_weather(city_id: str, live: bool = False) -> WeatherSnapshot:
    if city_id not in _supported_cities():
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    city = load_city(city_id)
    try:
        return weather.fetch(city, live=live)
    except weather.WeatherSnapshotError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# S8 pilot fix round 1 Phase B item 13: Elering is Estonia's TSO -- no equivalent live grid feed is
# integrated for any other city, so this is the one city that ever gets a real `grid_live` snapshot.
_ESTONIA_CITY_ID = "tallinn"
_NO_LIVE_GRID_NOTE = (
    "Live grid telemetry (frequency/balance/spot price) is Estonia-only (Elering); no equivalent "
    "feed is integrated for this city yet."
)


@router.get(
    "/cities/{city_id}/grid-live", response_model=CityGridLiveResponse, operation_id="get_city_grid_live"
)
def get_city_grid_live(city_id: str, live: bool = False) -> CityGridLiveResponse:
    """Per-city wrapper (see `CityGridLiveResponse`) -- `/grid/live` below is unchanged and still
    Estonia-only for every existing caller; this is the new per-city shape `lumen-s8-web` gets for
    a city picker that needs to know whether live grid data even exists for the selected city."""
    if city_id not in _supported_cities():
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    tso = city_meta(city_id).get("tso") or ("Elering" if city_id == _ESTONIA_CITY_ID else None)
    if city_id != _ESTONIA_CITY_ID:
        return CityGridLiveResponse(city_id=city_id, tso=tso, grid_live=None, note=_NO_LIVE_GRID_NOTE)
    try:
        snapshot = elering.fetch(live=live)
    except elering.EleringSnapshotError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return CityGridLiveResponse(city_id=city_id, tso=tso, grid_live=snapshot, note=None)


@router.get("/grid/live", response_model=EleringSnapshot, operation_id="get_grid_live")
def get_grid_live(live: bool = False) -> EleringSnapshot:
    try:
        return elering.fetch(live=live)
    except elering.EleringSnapshotError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# S8 bug fix (Opus review MEDIUM #9): how old a feed's `fetched_at` can be before `stale: true` --
# a documented demo threshold (this is not a real-time control system's freshness SLA), chosen as
# "long enough that the committed offline snapshot won't spuriously read stale in a normal demo
# session, short enough that a `POST /live/refresh` a caller forgot to re-run gets flagged".
LIVE_FEED_STALE_THRESHOLD_S = 6 * 3600.0


def _is_stale(age_s: float | None, ok: bool) -> bool:
    return (not ok) or age_s is None or age_s > LIVE_FEED_STALE_THRESHOLD_S


def _feed_status(fetch) -> tuple[datetime | None, float | None, bool]:
    # S8 bug fix (Opus review HIGH #3): a corrupt/truncated snapshot file raises `json.JSONDecodeError`
    # or a pydantic `ValidationError` (both `ValueError` subclasses) out of `_load_snapshot`, not
    # `EleringSnapshotError`/`WeatherSnapshotError` -- uncaught, that turned `GET /live/status` into
    # a hard 500 instead of the "feed unavailable" it reports for every other failure mode.
    try:
        snapshot = fetch()
    except (elering.EleringSnapshotError, weather.WeatherSnapshotError, ValueError):
        return None, None, False
    age_s = (datetime.now(UTC) - snapshot.fetched_at).total_seconds()
    return snapshot.fetched_at, age_s, True


@router.get("/live/status", response_model=LiveStatusResponse, operation_id="get_live_status")
def get_live_status() -> LiveStatusResponse:
    """Per-feed last-fetch/age/ok/stale, plus whether live mode is currently on (docs/API.md "Live
    toggle") -- reads the committed/runtime/last-refreshed snapshot; never fetches over the
    network. `stale` (S8, Opus review MEDIUM #9) is independent of `ok`: a feed can load fine
    (`ok: true`) yet still be old enough to warn about (`age_s > LIVE_FEED_STALE_THRESHOLD_S`)."""
    elering_fetch_at, elering_age_s, elering_ok = _feed_status(lambda: elering.fetch(live=False))
    city = load_city("tallinn")
    weather_fetch_at, weather_age_s, weather_ok = _feed_status(lambda: weather.fetch(city, live=False))
    return LiveStatusResponse(
        elering=EleringFeedStatus(
            last_fetch=elering_fetch_at, age_s=elering_age_s, ok=elering_ok,
            stale=_is_stale(elering_age_s, elering_ok), live_mode=live_state.is_live(),
        ),
        weather=LiveFeedStatus(
            last_fetch=weather_fetch_at, age_s=weather_age_s, ok=weather_ok,
            stale=_is_stale(weather_age_s, weather_ok),
        ),
    )


_LIVE_FETCH_ERRORS = (httpx.HTTPError, KeyError, IndexError, ValueError)


def _refresh_elering() -> LiveRefreshFeedResult:
    try:
        elering.fetch(live=True)
        return LiveRefreshFeedResult(ok=True, stale=False)
    except _LIVE_FETCH_ERRORS as exc:
        return LiveRefreshFeedResult(ok=False, stale=True, error=str(exc))


def _refresh_weather() -> LiveRefreshFeedResult:
    try:
        weather.fetch(load_city("tallinn"), live=True)
        return LiveRefreshFeedResult(ok=True, stale=False)
    except _LIVE_FETCH_ERRORS as exc:
        return LiveRefreshFeedResult(ok=False, stale=True, error=str(exc))


@router.post("/live/refresh", response_model=LiveRefreshResponse, dependencies=[Depends(rate_limit)],
             operation_id="refresh_live_feeds")
def refresh_live_feeds(body: LiveRefreshRequest | None = None) -> LiveRefreshResponse:
    """Refetches Elering + Open-Meteo live, independently (one's failure doesn't block the other) --
    a failed feed leaves its committed snapshot untouched and reports `stale: true` (docs/API.md
    "Live toggle"). Flips process-wide live mode on once at least one feed actually refreshed.

    S8 bug fix (Opus review MEDIUM #9): `{"enable": false}` turns live mode back off WITHOUT
    refetching anything -- previously the only way off was a process restart. Both feeds report
    `ok: true, stale: false` in that case (nothing was attempted, nothing failed; their existing
    snapshots are untouched and still valid)."""
    if body is not None and body.enable is False:
        live_state.set_live(False)
        untouched = LiveRefreshFeedResult(ok=True, stale=False)
        return LiveRefreshResponse(elering=untouched, weather=untouched, live_mode=False)

    elering_result = _refresh_elering()
    weather_result = _refresh_weather()
    if elering_result.ok or weather_result.ok:
        live_state.set_live(True)
    return LiveRefreshResponse(
        elering=elering_result, weather=weather_result, live_mode=live_state.is_live(),
    )


@router.post("/alerts", response_model=AlertResponse, dependencies=[Depends(rate_limit)],
             operation_id="create_alert")
def create_alert(body: AlertRequest) -> AlertResponse:
    """Logs a targeted alert (docs/PLAN.md §6.3/§6.7's audience x channel model). This is a demo
    sink -- it does not actually deliver to PWA push/SMS/cell-broadcast/radio, matching the S4
    brief's scope (delivery integrations are a later session's work)."""
    response = AlertResponse(
        alert_id=str(uuid.uuid4()), segment=body.segment, text=body.text, channel=body.channel,
        created_at=datetime.now(UTC),
    )
    routes_citizen.log_alert(response)
    return response


@router.get("/consumers/{persona}", response_model=ConsumerPersonaResponse,
            operation_id="get_consumer_persona")
def get_consumer_persona(persona: str) -> ConsumerPersonaResponse:
    try:
        return ConsumerPersonaResponse(**personas_module.build_persona(persona))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/forecasts/{city_id}", response_model=ForecastResponse, operation_id="get_forecasts",
    dependencies=[Depends(rate_limit)],
)
def get_forecasts(
    city_id: str,
    horizon_h: int = Query(72, ge=1, le=168, description="forecast horizon in hours, 1-168"),
    start: datetime | None = None,
) -> ForecastResponse:
    """S7 (docs/ML.md): demand p10/p50/p90, PV kW-per-kWp, and EV plug-in availability per fleet
    type -- data source for the console capacity-runway chart and the PWA PV card. Falls back to a
    documented synthetic climatology when `sim/models/` is empty; the response shape is identical
    either way (`demand_source` says which). `horizon_h` is bounded to 1-168 h (a week) -- S7 fix
    round 1 item 5: unbounded `horizon_h` let `?horizon_h=0` 500 and `?horizon_h=100000` return a
    21 MB body."""
    if city_id not in _supported_cities():
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    anchor = start or datetime.now(UTC)
    anchor = anchor.replace(tzinfo=UTC) if anchor.tzinfo is None else anchor.astimezone(UTC)
    band = ml_forecast.demand_band(anchor, horizon_h=horizon_h)
    pv = ml_forecast.pv_kw_per_kwp(anchor, horizon_h=horizon_h)
    ev_series = [
        EvAvailabilitySeries(
            fleet_type=fleet_type.value,
            share=list(ml_forecast.ev_availability(fleet_type, anchor, horizon_h=horizon_h)),
        )
        for fleet_type in FleetType
    ]
    artifacts = {
        name: ArtifactProvenance(present=info.present, sha256_short=info.sha256_short)
        for name, info in ml_loader.artifact_status().items()
    }
    return ForecastResponse(
        city_id=city_id,
        start=anchor,
        horizon_h=horizon_h,
        demand=[
            DemandBandPoint(hour=hour, p10_mw=p10, p50_mw=p50, p90_mw=p90)
            for hour, p10, p50, p90 in zip(band.hours, band.p10_mw, band.p50_mw, band.p90_mw, strict=True)
        ],
        demand_source=band.source,
        pv_kw_per_kwp=list(pv),
        ev_availability=ev_series,
        artifacts=artifacts,
    )
