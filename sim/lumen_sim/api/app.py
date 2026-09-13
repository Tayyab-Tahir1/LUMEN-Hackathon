"""FastAPI app: REST + WebSocket for the Lumen simulator (docs/briefs/S4-lumen-api.md).

`uvicorn lumen_sim.api.app:app --reload` (via `make api` in the root Makefile). CORS is
env-configurable so the deployed web console's Vercel origin doesn't have to be hardcoded.
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from lumen_sim.api import routes_compare, routes_misc, routes_runs, ws

app = FastAPI(
    title="Lumen API",
    description="Blackout-survivability simulator: run lifecycle, KPIs, risk state, "
    "case library and live grid/weather feeds.",
    version="0.1.0",
)

_DEFAULT_ORIGINS = ["http://localhost:3000"]
_extra_origin = os.environ.get("LUMEN_WEB_ORIGIN")  # the deployed Vercel origin, set at deploy time
allow_origins = [*_DEFAULT_ORIGINS, _extra_origin] if _extra_origin else _DEFAULT_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_runs.router)
app.include_router(routes_compare.router)
app.include_router(routes_misc.router)
app.include_router(ws.router)


@app.get("/health", response_model=dict[str, str], operation_id="health_check")
def health() -> dict:
    return {"status": "ok"}
