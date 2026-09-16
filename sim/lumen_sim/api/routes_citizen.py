"""Citizen PWA endpoints (S7): the alert feed the PWA polls, welfare check-ins, a bus/van depot
inventory view, and citizen household profiles.

Deliberately one-way dependency-wise: this module imports only `schemas`, `routes_runs` (for the
live run registry -- see `get_run_welfare`'s docstring), `der_inventory`, `registry`,
`data.loaders`, `scenarios.assets` and `rate_limit`. It never imports `routes_misc`, so
`routes_misc` importing this module (to log every alert it creates, see `log_alert` below) is a
safe one-way edge, not a cycle.

Every store here (`_ALERT_LOG`, `_CHECKINS`, `_PROFILES`) is a plain in-memory, single-process,
demo-scoped list/dict -- lost on API restart, matching this project's existing "hackathon session,
one process, no persistence" scope (see `api/runs.py`'s `RunManager` docstring for the same
tradeoff made elsewhere).
"""

from __future__ import annotations

import os
import uuid
from collections import OrderedDict, deque
from datetime import UTC, datetime
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Response

from lumen_sim.api import der_inventory
from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.registry import build_context
from lumen_sim.api.routes_runs import manager as run_manager
from lumen_sim.api.schemas import (
    AlertResponse,
    CheckinRequest,
    CheckinResponse,
    CitizenProfileRequest,
    CitizenProfileResponse,
    DepotInventoryResponse,
    DerInventorySummary,
    WelfareCellCount,
    WelfareResponse,
)
from lumen_sim.data.loaders import load_city
from lumen_sim.domain import City
from lumen_sim.scenarios.assets import augment_with_synthetic_assets

router = APIRouter(tags=["citizen"])

# Bounded (S7 fix round item 2): this is a demo-scoped in-memory store, but an unbounded list/dict
# fed by public POST endpoints is an unbounded-memory-growth footgun even in a demo. `deque(maxlen=)`
# silently drops the oldest entry once full; `_PROFILES` uses an `OrderedDict` so we can evict the
# oldest key the same way (plain dicts don't expose insertion-order eviction as cheaply).
_STORE_MAXLEN = 5000
_ALERT_LOG: deque[AlertResponse] = deque(maxlen=_STORE_MAXLEN)
_CHECKINS: deque[CheckinResponse] = deque(maxlen=_STORE_MAXLEN)
_PROFILES: OrderedDict[str, CitizenProfileResponse] = OrderedDict()

_DEPOT_FLEET_TYPES = frozenset({"bus", "van"})


def log_alert(alert: AlertResponse) -> None:
    """Called by `routes_misc.create_alert` right before it returns, so `GET /alerts` can serve
    what `POST /alerts` already logged -- `routes_misc` itself has no persistence layer of its
    own, and this module is the one-way edge that gives it one without a circular import."""
    _ALERT_LOG.append(alert)


def reset_citizen_store() -> None:
    """Test-only: clears the alert log, checkins, and profiles so test order doesn't bleed
    across tests (mirrors `rate_limit.reset_rate_limits`'s own test-only reset)."""
    _ALERT_LOG.clear()
    _CHECKINS.clear()
    _PROFILES.clear()


def _tallinn_city() -> City:
    # No caching layer, matching how `routes_misc.get_city` already loads+augments per request
    # rather than memoizing -- this module doesn't introduce a caching convention the rest of the
    # API layer doesn't already have.
    return augment_with_synthetic_assets(load_city("tallinn"))


@lru_cache(maxsize=1)
def _tallinn_cell_ids() -> frozenset[str]:
    # The twin's cell set is static per process (S7 fix round item 2, LOW) -- rebuilding it via
    # `_tallinn_city()` on every check-in/profile POST was pure repeated work for an answer that
    # never changes for the process lifetime.
    return frozenset(c.id for c in _tallinn_city().cells)


def _validate_cell_id(cell_id: str) -> None:
    if cell_id not in _tallinn_cell_ids():
        raise HTTPException(status_code=404, detail=f"no cell {cell_id} in the tallinn twin")


@router.get("/alerts", response_model=list[AlertResponse], operation_id="list_alerts")
def list_alerts(segment: str | None = None, since: datetime | None = None) -> list[AlertResponse]:
    """Every alert `POST /alerts` (`routes_misc.create_alert`) has logged so far, newest first,
    optionally filtered to an exact `segment` match and/or `created_at >= since`."""
    alerts = _ALERT_LOG
    if segment is not None:
        alerts = [a for a in alerts if a.segment == segment]
    if since is not None:
        alerts = [a for a in alerts if a.created_at >= since]
    return sorted(alerts, key=lambda a: a.created_at, reverse=True)


@router.post("/citizen/checkins", response_model=CheckinResponse, dependencies=[Depends(rate_limit)],
             operation_id="create_checkin")
def create_checkin(body: CheckinRequest) -> CheckinResponse:
    _validate_cell_id(body.cell_id)
    if body.profile_id is not None:
        # S7 fix round item 3: a `profile_id` claims to speak for a real onboarded household, so it
        # must actually exist, and the check-in's cell must be the profile's own cell -- otherwise
        # anyone could post a `need_help` for someone else's cell under a real profile's identity.
        # `outage` + a note is the one legitimate exception (reporting an outage witnessed away from
        # home, e.g. at work or a hub, is still a real signal worth keeping attributable).
        profile = _PROFILES.get(body.profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail=f"no profile {body.profile_id}")
        if body.cell_id != profile.cell_id and not (body.kind == "outage" and body.note):
            raise HTTPException(
                status_code=400,
                detail="cell_id must match the profile's own cell unless kind is 'outage' with a note",
            )
    checkin = CheckinResponse(**body.model_dump(), checkin_id=str(uuid.uuid4()), created_at=datetime.now(UTC))
    _CHECKINS.append(checkin)
    return checkin


@router.get("/runs/{run_id}/welfare", response_model=WelfareResponse, operation_id="get_run_welfare")
def get_run_welfare(run_id: str) -> WelfareResponse:
    """Aggregates every stored check-in (`POST /citizen/checkins`) into per-cell counts plus the
    `need_help`/`volunteer_evs` worklists, newest first.

    Checkins are a single in-memory demo store, not partitioned per run; `run_id` is validated to
    exist (reusing the same live `RunManager` `POST /runs` and `GET /runs/{id}` share) purely so
    this endpoint's shape matches every other `/runs/{id}/...` route -- but two concurrent runs
    would share one welfare picture. Acceptable for a single-demo-run hackathon session; a real
    deployment would key check-ins by run/city rather than pooling them globally.
    """
    if run_manager.get(run_id) is None:
        raise HTTPException(status_code=404, detail=f"no run {run_id}")

    tallies: dict[str, dict[str, int]] = {}
    for checkin in _CHECKINS:
        cell_tally = tallies.setdefault(
            checkin.cell_id, {"ok": 0, "need_help": 0, "outage": 0, "volunteer_ev": 0}
        )
        cell_tally[checkin.kind] += 1
    counts_by_cell = [
        WelfareCellCount(cell_id=cell_id, **kinds) for cell_id, kinds in sorted(tallies.items())
    ]
    need_help = sorted(
        (c for c in _CHECKINS if c.kind == "need_help"), key=lambda c: c.created_at, reverse=True
    )
    volunteer_evs = sorted(
        (c for c in _CHECKINS if c.kind == "volunteer_ev"), key=lambda c: c.created_at, reverse=True
    )
    return WelfareResponse(
        run_id=run_id, counts_by_cell=counts_by_cell, need_help=need_help, volunteer_evs=volunteer_evs,
    )


@router.get("/depots/{city_id}", response_model=DepotInventoryResponse, operation_id="get_city_depots")
def get_city_depots(
    city_id: str, scenario_id: str = der_inventory.DEFAULT_SCENARIO_ID
) -> DepotInventoryResponse:
    """`GET /cities/{id}/ders` (see `der_inventory.build_der_inventory`), filtered to the bus/van
    fleet -- the depot-operator view of the same run-invariant twin inventory, cluster-level like
    every other DER row (`domain/ders.py`: "the MILP dispatches clusters, not individual
    vehicles")."""
    if city_id != "tallinn":
        raise HTTPException(status_code=404, detail=f"no city {city_id}")
    try:
        ctx = build_context(scenario_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    inventory = der_inventory.build_der_inventory(city_id, ctx)
    depots = [row for row in inventory.ders if row.fleet_type in _DEPOT_FLEET_TYPES]
    by_fleet_type = [t for t in inventory.summary.by_fleet_type if t.fleet_type in _DEPOT_FLEET_TYPES]
    # Batteries/gensets are never bus/van fleet assets, so the depot-scoped summary carries none --
    # zeroed rather than omitted, matching `DerInventorySummary`'s "always present" convention.
    summary = DerInventorySummary(
        by_fleet_type=by_fleet_type, battery_capacity_kwh=0.0, battery_power_kw=0.0,
        genset_power_kw=0.0, genset_count=0, pv_capacity_kwp=0.0,
    )
    return DepotInventoryResponse(
        city_id=city_id, scenario_id=ctx.scenario_id, depots=depots, summary=summary,
    )


@router.post("/citizen/profiles", response_model=CitizenProfileResponse, dependencies=[Depends(rate_limit)],
             operation_id="create_citizen_profile")
def create_citizen_profile(body: CitizenProfileRequest) -> CitizenProfileResponse:
    _validate_cell_id(body.cell_id)
    now = datetime.now(UTC)
    profile_id = str(uuid.uuid4())
    profile = CitizenProfileResponse(
        **body.model_dump(), profile_id=profile_id, created_at=now, updated_at=now,
    )
    if len(_PROFILES) >= _STORE_MAXLEN:
        _PROFILES.popitem(last=False)  # evict oldest (S7 fix round item 2)
    _PROFILES[profile_id] = profile
    return profile


@router.get("/citizen/profiles/{profile_id}", response_model=CitizenProfileResponse,
            operation_id="get_citizen_profile")
def get_citizen_profile(profile_id: str) -> CitizenProfileResponse:
    profile = _PROFILES.get(profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"no profile {profile_id}")
    return profile


@router.delete("/citizen/profiles/{profile_id}", status_code=204, operation_id="delete_citizen_profile")
def delete_citizen_profile(profile_id: str) -> Response:
    """Backs the Settings screen's "delete my data" (S7 fix round item 11): removes the profile
    from this demo-scoped store. Idempotent -- deleting an already-gone profile is still a 204,
    since the caller's goal ("this data should not exist") is already satisfied."""
    _PROFILES.pop(profile_id, None)
    return Response(status_code=204)


@router.post("/citizen/_reset", status_code=204, operation_id="reset_citizen_store_endpoint")
def reset_citizen_store_endpoint() -> Response:
    """Test-only (S7 fix round item 21): lets e2e specs reset the shared demo store between runs
    without restarting the API process. 404s unless `LUMEN_TEST=1` so this never ships reachable
    in a normal run."""
    if os.environ.get("LUMEN_TEST") != "1":
        raise HTTPException(status_code=404, detail="not found")
    reset_citizen_store()
    return Response(status_code=204)
