"""WebSocket /runs/{id}/stream: tick playback with play/pause/speed/seek control.

Protocol (docs/API.md): the server sends one JSON `TickRecord` per delivered tick. The client may
send control messages at any time: `{"action": "play"}`, `{"action": "pause"}`,
`{"action": "seek", "tick": N}`, `{"action": "speed", "value": X}` (X > 0, ticks/second multiplier
on `BASE_INTERVAL_S`). The stream ends by sending `{"event": "end"}` once every completed tick has
been delivered and the run has finished; it waits (without spamming) for ticks not yet computed by
a still-`running` run.
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from lumen_sim.api.routes_runs import manager

router = APIRouter()

BASE_INTERVAL_S = 0.25  # wall-clock seconds per tick at speed=1.0
POLL_INTERVAL_S = 0.1  # while paused, or waiting for a still-running run to produce more ticks


class PlaybackState:
    def __init__(self) -> None:
        self.tick = 0
        self.playing = True
        self.speed = 1.0


async def _receive_controls(websocket: WebSocket, state: PlaybackState) -> None:
    while True:
        msg = await websocket.receive_json()
        action = msg.get("action")
        if action == "play":
            state.playing = True
        elif action == "pause":
            state.playing = False
        elif action == "seek":
            state.tick = max(0, int(msg.get("tick", 0)))
        elif action == "speed":
            state.speed = max(0.05, float(msg.get("value", 1.0)))


@router.websocket("/runs/{run_id}/stream")
async def stream_run(websocket: WebSocket, run_id: str) -> None:
    run = manager.get(run_id)
    if run is None:
        await websocket.close(code=4404, reason=f"no run {run_id}")
        return

    await websocket.accept()
    state = PlaybackState()
    receiver = asyncio.create_task(_receive_controls(websocket, state))
    # Give a client's opening control burst (e.g. "pause" sent right after connect, before any
    # ticks) a chance to land before the send loop below acts on `state` for the first time.
    await asyncio.sleep(POLL_INTERVAL_S)
    try:
        while True:
            if state.tick >= len(run.ticks):
                if run.status in ("completed", "failed"):
                    await websocket.send_json({"event": "end", "status": run.status})
                    break
                await asyncio.sleep(POLL_INTERVAL_S)
                continue
            if not state.playing:
                await asyncio.sleep(POLL_INTERVAL_S)
                continue
            await websocket.send_json(run.ticks[state.tick].model_dump(mode="json"))
            state.tick += 1
            await asyncio.sleep(BASE_INTERVAL_S / state.speed)
    except WebSocketDisconnect:
        pass
    finally:
        receiver.cancel()
        with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect):
            await receiver
