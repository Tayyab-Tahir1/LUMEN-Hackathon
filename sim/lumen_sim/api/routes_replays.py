"""Replay REST endpoints (S8 "Replays", docs/API.md): `POST /replays` starts a background compute
(or reuses a cached/in-flight one), `GET /replays` lists cache status for all 8 presets, `GET
/replays/{id}` polls/fetches one -- and **never solves** (bug fix, see `api.replays`'s module
docstring): it only reads `ReplayManager`'s in-memory job table or the on-disk cache, returning
202 while a compute is still running rather than blocking the request thread.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.replays import ReplayManager

# Shares `routes_runs.manager`'s concurrency semaphore (see `api.replays`'s module docstring) --
# imported directly rather than via a shared registry module, matching how `routes_citizen.py`
# already imports `routes_runs.manager` for the same reason (avoids a new shared-state module for
# one cross-router reference).
from lumen_sim.api.routes_runs import manager as _run_manager
from lumen_sim.api.schemas import (
    CreateReplayRequest,
    ReplayCreatedResponse,
    ReplayListEntry,
    ReplayPendingResponse,
)
from lumen_sim.scenarios.library import PRESETS

router = APIRouter(tags=["replays"])
replay_manager = ReplayManager(_run_manager)


@router.post("/replays", response_model=ReplayCreatedResponse, dependencies=[Depends(rate_limit)],
             operation_id="create_replay")
def create_replay(body: CreateReplayRequest) -> ReplayCreatedResponse:
    try:
        replay = replay_manager.get_or_start(body.preset_id)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"unknown preset {body.preset_id!r}") from exc
    return ReplayCreatedResponse(replay_id=replay.preset_id, status=replay.status)


@router.get("/replays", response_model=list[ReplayListEntry], operation_id="list_replays")
def list_replays() -> list[ReplayListEntry]:
    """Which of the 8 case-library presets already have a replay computed/cached -- no compute
    triggered, no in-memory job-table lookup (disk-only, so this reflects the committed cache even
    for a preset nobody has `POST`ed in this process yet)."""
    return [
        ReplayListEntry(
            preset_id=p.id, event_name=p.event_name, cached=replay_manager.is_cached(p.id),
            demo=p.demo, limitation=p.limitation, proxy=p.proxy,
        )
        for p in PRESETS.values()
    ]


@router.get("/replays/{preset_id}", operation_id="get_replay")
def get_replay(preset_id: str, response: Response) -> dict:
    """Never solves (see module docstring): `preset_id` unknown -> 404; no job started and nothing
    cached -> 404 (`POST /replays` first); a background compute is `pending`/`running` -> 202 with
    a coarse `progress`; `failed` -> 500 with the error detail; `completed` -> 200 with the full
    replay payload (docs/API.md "Replays" shape), read from memory if this process computed it or
    from the on-disk cache otherwise. No `response_model` -- the 200 body is an arbitrary-shaped
    replay payload, not one fixed schema, so it is returned as a plain dict rather than filtered
    through a pydantic model (the 202 body is still schema-shaped, via `.model_dump()`)."""
    if preset_id not in PRESETS:
        raise HTTPException(status_code=404, detail=f"unknown preset {preset_id!r}")

    replay = replay_manager.peek(preset_id)
    if replay is None:
        cached = replay_manager.load_cached(preset_id)
        if cached is None:
            raise HTTPException(
                status_code=404,
                detail=f"replay {preset_id!r} not computed yet -- POST /replays first",
            )
        return cached

    if replay.status == "completed":
        return replay.result
    if replay.status == "failed":
        raise HTTPException(status_code=500, detail=replay.error or "replay compute failed")

    response.status_code = 202
    pending = ReplayPendingResponse(replay_id=preset_id, status=replay.status, progress=replay.progress())
    return pending.model_dump()
