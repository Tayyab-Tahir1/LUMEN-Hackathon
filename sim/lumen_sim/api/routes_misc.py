"""Cities, scenario library, live/offline data feeds, alerts, and consumer personas."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException

from lumen_sim.api import personas as personas_module
from lumen_sim.api.der_inventory import DEFAULT_SCENARIO_ID, build_der_inventory
from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.registry import build_context, scenario_description, scenario_ids
from lumen_sim.api.schemas import (
    AlertRequest,
    AlertResponse,
    CapacityGapResponse,
    CitySummary,
    ConsumerPersonaResponse,
    DerInventoryResponse,
    ScenarioSummary,
)
from lumen_sim.data import elering, weather
from lumen_sim.data.elering import EleringSnapshot
from lumen_sim.data.loaders import load_city
from lumen_sim.data.weather import WeatherSnapshot
from lumen_sim.domain import City
from lumen_sim.kpi.capacity_gap import capacity_gap, capacity_gap_levers
from lumen_sim.scenarios.assets import augment_with_synthetic_assets

router = APIRouter(tags=["misc"])

_SUPPORTED_CITIES = ("tallinn",)


@router.get("/cities", response_model=list[CitySummary], operation_id="list_cities")
def list_cities() -> list[CitySummary]:
    return [CitySummary(id=city_id, name=city_id.capitalize()) for city_id in _SUPPORTED_CITIES]


@router.get("/cities/{city_id}", response_model=City, operation_id="get_city")
def get_city(city_id: str) -> City:
    if city_id not in _SUPPORTED_CITIES:
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    try:
        return augment_with_synthetic_assets(load_city(city_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/cities/{city_id}/ders", response_model=DerInventoryResponse, operation_id="get_city_ders")
def get_city_ders(city_id: str, scenario_id: str = DEFAULT_SCENARIO_ID) -> DerInventoryResponse:
    """DER inventory for the twin (docs/API.md): run-invariant, built fresh from `scenario_id`'s
    static fleet -- no run needs to exist. Defaults to the cold-snap preset, the same fleet the
    Tallinn twin's runs use by default; gensets/backup batteries are sized off that scenario's
    coldest hour, so a different `scenario_id` can return different genset/battery rows (the EV
    fleet itself does not vary by scenario)."""
    if city_id not in _SUPPORTED_CITIES:
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    try:
        ctx = build_context(scenario_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return build_der_inventory(city_id, ctx)


@router.get("/scenarios", response_model=list[ScenarioSummary], operation_id="list_scenarios")
def list_scenarios() -> list[ScenarioSummary]:
    return [ScenarioSummary(**scenario_description(sid)) for sid in scenario_ids()]


@router.get("/scenarios/{scenario_id}/capacity-gap", response_model=CapacityGapResponse,
            operation_id="get_scenario_capacity_gap")
def get_scenario_capacity_gap(scenario_id: str) -> CapacityGapResponse:
    """The capacity-gap KPI (docs/MODEL.md §10a) for a scenario with no run required at all -- the
    pitch-slide number the demo can hit instantly instead of waiting on a multi-minute MILP run."""
    try:
        ctx = build_context(scenario_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    gap = capacity_gap(
        ctx.city, ctx.fleet.ev_clusters, ctx.fleet.gensets, ctx.fleet.batteries,
        ctx.scenario.weather_series_c, ctx.scenario.start,
    )
    levers = capacity_gap_levers(scenario_id)
    return CapacityGapResponse(**asdict(gap), levers=[asdict(lv) for lv in levers] if levers else None)


@router.get("/weather/{city_id}", response_model=WeatherSnapshot, operation_id="get_weather")
def get_weather(city_id: str, live: bool = False) -> WeatherSnapshot:
    if city_id not in _SUPPORTED_CITIES:
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    city = load_city(city_id)
    try:
        return weather.fetch(city, live=live)
    except weather.WeatherSnapshotError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/grid/live", response_model=EleringSnapshot, operation_id="get_grid_live")
def get_grid_live(live: bool = False) -> EleringSnapshot:
    try:
        return elering.fetch(live=live)
    except elering.EleringSnapshotError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/alerts", response_model=AlertResponse, dependencies=[Depends(rate_limit)],
             operation_id="create_alert")
def create_alert(body: AlertRequest) -> AlertResponse:
    """Logs a targeted alert (docs/PLAN.md §6.3/§6.7's audience x channel model). This is a demo
    sink -- it does not actually deliver to PWA push/SMS/cell-broadcast/radio, matching the S4
    brief's scope (delivery integrations are a later session's work)."""
    return AlertResponse(
        alert_id=str(uuid.uuid4()), segment=body.segment, text=body.text, channel=body.channel,
        created_at=datetime.now(UTC),
    )


@router.get("/consumers/{persona}", response_model=ConsumerPersonaResponse,
            operation_id="get_consumer_persona")
def get_consumer_persona(persona: str) -> ConsumerPersonaResponse:
    try:
        return ConsumerPersonaResponse(**personas_module.build_persona(persona))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
