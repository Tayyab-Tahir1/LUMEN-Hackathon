"""Plant-port REST endpoints: live sessions, telemetry ingestion, quality and commands.

A session id **is** a run id (`plant/session.py`), so everything the console already does with
`GET /runs/{id}`, `GET /runs/{id}/ticks/{n}` and `WS /runs/{id}/stream` works against a live
session unchanged. The endpoints here add only what a run has no concept of: how fresh the
telemetry is, and what was sent to the plant.

**Every route that changes plant state needs a token.** `LUMEN_PLANT_TOKEN` gates
`POST /plant/sessions`, `DELETE /plant/sessions/{id}` and `POST /plant/telemetry`, and it **fails
closed**: with no token configured those routes return 503 rather than running unauthenticated.
This router is the one part of the API that can reach a real system, so it does not inherit the
rest of the demo API's open posture (docs/API.md "Known limitations"); the read-only routes do,
and a deployment still belongs behind the city's own network boundary (docs/LIVE.md §8).
"""

from __future__ import annotations

import os
import secrets
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.registry import CONTROLLER_NAMES, scenario_ids
from lumen_sim.api.routes_runs import manager as run_manager
from lumen_sim.engine.records import TickRecord
from lumen_sim.plant.drivers import adapters_table, point_from_row
from lumen_sim.plant.point_map import MAX_POINT_MAP_BYTES, PointMapError
from lumen_sim.plant.safety import LiveMode
from lumen_sim.plant.session import PLANT_KINDS, PlantSession, PlantSessionManager
from lumen_sim.plant.telemetry import TelemetryRejected

router = APIRouter(tags=["plant"], prefix="/plant")
sessions = PlantSessionManager(run_manager=run_manager)

#: Shared secret the pusher presents. Unset means ingestion is closed, not open.
PLANT_TOKEN_ENV = "LUMEN_PLANT_TOKEN"
#: Points accepted in one POST. A city's whole point map is normally far below this.
MAX_TELEMETRY_POINTS = 2_000
#: Ceiling on the DER allow-list a session may be created with.
MAX_ALLOW_LIST = 5_000
#: Telemetry is a *machine* feed: a historian transmits cyclically, several times per tick, and at
#: demo acceleration that is a few pushes a second. The shared `api/rate_limit` bucket is sized for
#: human-driven POSTs (20 per 10 s) and a real feed trips it, so this endpoint gets its own, wider
#: budget. Still bounded: one misbehaving pusher cannot monopolise the process.
TELEMETRY_MAX_REQUESTS = 600
TELEMETRY_WINDOW_S = 60.0
#: Replay exports may only be read from under this directory. A session request names a file on
#: the server's disk, so it is confined to one place rather than trusted -- override per
#: deployment with `LUMEN_REPLAY_DIR`.
REPLAY_DIR_ENV = "LUMEN_REPLAY_DIR"
_DEFAULT_REPLAY_DIR = Path(__file__).resolve().parents[2] / "data"


def replay_root() -> Path:
    return Path(os.environ.get(REPLAY_DIR_ENV, _DEFAULT_REPLAY_DIR)).resolve()


def _checked_replay_path(raw: str | None) -> str | None:
    """Confines a requested export to `replay_root()`; symlinks are resolved before the check."""
    if raw is None:
        return None
    root = replay_root()
    try:
        candidate = Path(raw).expanduser().resolve()
        candidate.relative_to(root)
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"replay_path must be a file under {root} (set {REPLAY_DIR_ENV} to change)",
        ) from exc
    if not candidate.is_file():
        raise HTTPException(status_code=400, detail=f"no telemetry export at {raw}")
    return str(candidate)


# --- schemas --------------------------------------------------------------------------------


class CreateSessionRequest(BaseModel):
    scenario_id: str = "tallinn_coldsnap"
    controller_name: str = "lumen_milp"
    plant_kind: Literal["simulated", "replay", "gateway"] = "gateway"
    mode: Literal["shadow", "advisory", "closed_loop_der"] = "advisory"
    #: The city's point map, as YAML **text** (never a path -- see `PointMap.from_yaml_text`).
    #: Omit it and the twin supplies every field.
    point_map: str | None = Field(default=None, max_length=MAX_POINT_MAP_BYTES)
    #: Path to a recorded telemetry export (`plant_kind="replay"` only).
    replay_path: str | None = None
    #: DER asset ids that `closed_loop_der` may command. Empty means nothing may be commanded.
    allow_list: list[str] = Field(default_factory=list, max_length=MAX_ALLOW_LIST)
    max_ticks: int = Field(default=96, ge=1, le=672)
    #: Wall-clock acceleration for a demo. 1.0 is real time (a 15-minute tick).
    accel: float = Field(default=1.0, gt=0, le=10_000.0)


class SessionResponse(BaseModel):
    model_config = {"extra": "allow"}

    session_id: str
    run_id: str
    status: str
    mode: str


class TelemetryRow(BaseModel):
    tag: str = Field(min_length=1, max_length=256)
    value: float | bool | str
    ts: datetime | float | str
    quality: str = "good"


class TelemetryRequest(BaseModel):
    points: list[TelemetryRow] = Field(max_length=MAX_TELEMETRY_POINTS)
    #: Which session to feed. Optional when exactly one session is accepting telemetry.
    session_id: str | None = None


class TelemetryResponse(BaseModel):
    session_id: str
    accepted: int
    submitted: int
    buffer_tags: int


class QualityResponse(BaseModel):
    session_id: str
    tick: int
    counts: dict[str, int]
    degraded_cell_ids: list[str]
    watchdog_tripped: bool
    directive: str | None
    points: list[dict[str, Any]]


class CommandRow(BaseModel):
    tick: int
    command_id: str
    command_class: str
    asset_id: str
    status: str
    reason: str | None = None
    sink: str | None = None
    at: datetime | None = None


class CommandsResponse(BaseModel):
    session_id: str
    counts: dict[str, int]
    commands: list[CommandRow]


# --- helpers ---------------------------------------------------------------------------------


_telemetry_hits: dict[str, list[float]] = defaultdict(list)
_telemetry_lock = threading.Lock()


def telemetry_rate_limit(request: Request) -> None:
    """Per-IP fixed window for `POST /plant/telemetry`, wider than the shared one (see above)."""
    now = time.monotonic()
    key = request.client.host if request.client else "unknown"
    with _telemetry_lock:
        hits = [t for t in _telemetry_hits[key] if now - t < TELEMETRY_WINDOW_S]
        if len(hits) >= TELEMETRY_MAX_REQUESTS:
            raise HTTPException(
                status_code=429,
                detail=f"telemetry rate limit: at most {TELEMETRY_MAX_REQUESTS} pushes per "
                f"{TELEMETRY_WINDOW_S:g}s; batch more points per request instead",
            )
        hits.append(now)
        _telemetry_hits[key] = hits


def reset_telemetry_rate_limit() -> None:
    """Test-only, mirroring `rate_limit.reset_rate_limits`."""
    with _telemetry_lock:
        _telemetry_hits.clear()


def _session_or_404(session_id: str) -> PlantSession:
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"no plant session {session_id}")
    return session


def _require_token(supplied: str | None) -> None:
    """Fails closed: an unconfigured token means the endpoint is shut, not open."""
    expected = os.environ.get(PLANT_TOKEN_ENV, "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail=f"the plant control plane is disabled: set {PLANT_TOKEN_ENV} to enable it",
        )
    presented = (supplied or "").removeprefix("Bearer ").strip()
    # Constant-time: a plain `!=` leaks the shared secret's prefix through response timing.
    if not secrets.compare_digest(presented, expected):
        raise HTTPException(status_code=401, detail="invalid plant token")


def plant_token(
    authorization: Annotated[str | None, Header()] = None,
    x_lumen_plant_token: Annotated[str | None, Header()] = None,
) -> None:
    """FastAPI dependency form of `_require_token`, for the state-changing routes."""
    _require_token(x_lumen_plant_token or authorization)


def _ingestable(session_id: str | None) -> PlantSession:
    if session_id is not None:
        session = _session_or_404(session_id)
        if not hasattr(session.plant, "ingest"):
            raise HTTPException(
                status_code=409, detail=f"session {session_id} does not accept pushed telemetry"
            )
        return session
    candidates = [s for s in sessions.list() if hasattr(s.plant, "ingest") and s.status == "running"]
    if len(candidates) != 1:
        raise HTTPException(
            status_code=400,
            detail=f"{len(candidates)} sessions accept telemetry; name one with `session_id`",
        )
    return candidates[0]


# --- endpoints ---------------------------------------------------------------------------------


@router.post("/sessions", response_model=SessionResponse,
             dependencies=[Depends(rate_limit), Depends(plant_token)],
             operation_id="create_plant_session")
def create_session(body: CreateSessionRequest) -> SessionResponse:
    """Starts a live session. Its id doubles as a run id for every existing `/runs/{id}` route."""
    if body.scenario_id not in scenario_ids():
        raise HTTPException(status_code=400, detail=f"unknown scenario {body.scenario_id!r}")
    if body.controller_name not in CONTROLLER_NAMES:
        raise HTTPException(status_code=400, detail=f"unknown controller {body.controller_name!r}")
    if body.plant_kind not in PLANT_KINDS:
        raise HTTPException(status_code=400, detail=f"unknown plant kind {body.plant_kind!r}")
    try:
        session = sessions.create(
            scenario_id=body.scenario_id,
            controller_name=body.controller_name,
            plant_kind=body.plant_kind,
            mode=LiveMode(body.mode),
            point_map_yaml=body.point_map,
            replay_path=_checked_replay_path(body.replay_path),
            allow_list=frozenset(body.allow_list),
            max_ticks=body.max_ticks,
            accel=body.accel,
        )
    except PointMapError as exc:
        raise HTTPException(status_code=400, detail=f"point map: {exc}") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return SessionResponse(**session.describe())


@router.get("/sessions", response_model=list[SessionResponse], operation_id="list_plant_sessions")
def list_sessions() -> list[SessionResponse]:
    return [SessionResponse(**session.describe()) for session in sessions.list()]


@router.get("/sessions/{session_id}", response_model=SessionResponse, operation_id="get_plant_session")
def get_session(session_id: str) -> SessionResponse:
    return SessionResponse(**_session_or_404(session_id).describe())


@router.delete("/sessions/{session_id}", status_code=204,
               dependencies=[Depends(plant_token)], operation_id="delete_plant_session")
def delete_session(session_id: str) -> None:
    if not sessions.delete(session_id):
        raise HTTPException(status_code=404, detail=f"no plant session {session_id}")


@router.get("/sessions/{session_id}/ticks/{tick}", response_model=TickRecord,
            operation_id="get_plant_session_tick")
def get_session_tick(session_id: str, tick: int) -> TickRecord:
    """The same payload `GET /runs/{id}/ticks/{n}` serves -- this route exists so a client that
    has only the session id does not have to know the two are the same thing."""
    session = _session_or_404(session_id)
    if tick < 0:
        raise HTTPException(status_code=404, detail=f"tick {tick} is never valid")
    if tick >= len(session.run.ticks):
        raise HTTPException(
            status_code=425,
            detail=f"tick {tick} not computed yet (have {len(session.run.ticks)})",
        )
    return session.run.ticks[tick]


@router.get("/sessions/{session_id}/shadow/{tick}", response_model=TickRecord,
            operation_id="get_plant_session_shadow_tick")
def get_session_shadow_tick(session_id: str, tick: int) -> TickRecord:
    """The counterfactual for one tick: what this tick would have looked like had the plant done
    what Lumen said. 404 in `closed_loop_der`, where the plant record already is that."""
    session = _session_or_404(session_id)
    shadow = [t for t in session.runner.ticks if t.tick == tick and t.shadow_record is not None]
    if not shadow:
        raise HTTPException(
            status_code=404, detail=f"no shadow record for tick {tick} in session {session_id}"
        )
    return shadow[0].shadow_record


@router.get("/sessions/{session_id}/quality", response_model=QualityResponse,
            operation_id="get_plant_session_quality")
def get_session_quality(session_id: str) -> QualityResponse:
    """Per-point freshness at the latest tick: what is measured, what is stale, what is modelled."""
    session = _session_or_404(session_id)
    latest = session.runner.ticks[-1] if session.runner.ticks else None
    return QualityResponse(
        session_id=session_id,
        tick=latest.tick if latest else -1,
        counts=session.runner.quality_counts(),
        degraded_cell_ids=sorted(latest.degraded_cell_ids) if latest else [],
        watchdog_tripped=bool(latest and latest.watchdog_tripped),
        directive=latest.directive if latest else None,
        points=session.runner.quality_rows(),
    )


@router.get("/sessions/{session_id}/commands", response_model=CommandsResponse,
            operation_id="get_plant_session_commands")
def get_session_commands(session_id: str, limit: int = 200) -> CommandsResponse:
    """Every command this session produced and what became of it -- the audit log."""
    session = _session_or_404(session_id)
    rows = [
        CommandRow(
            tick=tick.tick, command_id=result.command_id,
            command_class=result.command_class.value, asset_id=result.asset_id,
            status=result.status, reason=result.reason, sink=result.sink, at=result.at,
        )
        for tick in session.runner.ticks
        for result in tick.results
    ]
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
    return CommandsResponse(
        session_id=session_id, counts=counts, commands=rows[-max(1, limit) :]
    )


@router.post("/telemetry", response_model=TelemetryResponse,
             dependencies=[Depends(telemetry_rate_limit)],
             operation_id="ingest_plant_telemetry")
def ingest_telemetry(
    body: TelemetryRequest,
    authorization: Annotated[str | None, Header()] = None,
    x_lumen_plant_token: Annotated[str | None, Header()] = None,
) -> TelemetryResponse:
    """Batch telemetry from the plant. Token-authenticated, size-capped, rate-limited."""
    _require_token(x_lumen_plant_token or authorization)
    session = _ingestable(body.session_id)
    try:
        points = [point_from_row(row.model_dump()) for row in body.points]
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as exc:
        # OverflowError/OSError: an absurd epoch value (1e30) out of `datetime.fromtimestamp`.
        raise HTTPException(status_code=400, detail=f"malformed telemetry row: {exc}") from exc
    try:
        accepted = session.plant.ingest(points, received_at=datetime.now(UTC))
    except TelemetryRejected as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    return TelemetryResponse(
        session_id=session.id, accepted=accepted, submitted=len(points),
        buffer_tags=len(session.plant.buffer),
    )


@router.get("/adapters", response_model=list[dict[str, Any]], operation_id="list_plant_adapters")
def list_adapters() -> list[dict[str, Any]]:
    """Which protocols are wired, which are designed but not installed, and what each would cost.

    Rendered straight into docs/LIVE.md §3; served here so a city engineer can read it from a
    running system rather than a document.
    """
    return adapters_table()
