"""Elering dashboard API client (docs/PLAN.md sec 6.3, sec 7): grid frequency, production,
consumption, system balance and the Nord Pool day-ahead spot price for Estonia. No API key.

`fetch()` loads the offline snapshot by default -- the runtime one under `sim/data/live/runtime/`
if `POST /live/refresh` has written one this deployment, else the committed one under
`sim/data/live/` -- so replays never touch the network. `fetch(live=True)` refetches from the real
API and writes ONLY to the runtime path.

S8 bug fix (Opus review HIGH #3): `live=True` used to overwrite the COMMITTED snapshot directly --
a live fetch mid-demo (a flaky network, a rate limit, an API shape change) could permanently
clobber the offline fallback every other replay/test depends on, with no way back short of `git
checkout`. The runtime path is git-ignored (`.gitignore`), so it can never end up committed, and a
missing/corrupt runtime file just falls back to the committed snapshot rather than failing. Reserve
margin (docs/PLAN.md's other grid precursor) has no direct field in this API and is left for the
risk engine to derive from `balance_mw`/`production_mw`, not invented here.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from pydantic import BaseModel

from lumen_sim.data.osm_fetch import SIM_ROOT

SNAPSHOT_PATH = SIM_ROOT / "data" / "live" / "elering_snapshot.json"
RUNTIME_SNAPSHOT_PATH = SIM_ROOT / "data" / "live" / "runtime" / "elering_snapshot.json"
SYSTEM_URL = "https://dashboard.elering.ee/api/system/with-plan"
PRICE_URL = "https://dashboard.elering.ee/api/nps/price"
PRICE_AREA = "ee"
DEFAULT_WINDOW_HOURS = 2.0
REQUEST_TIMEOUT_S = 15.0


class EleringSnapshotError(RuntimeError):
    """The offline Elering snapshot is missing or unreadable."""


class EleringSnapshot(BaseModel):
    """The most recent real (not planned) system reading, plus the matching NPS spot price."""

    fetched_at: datetime
    timestamp: datetime
    frequency_hz: float
    production_mw: float
    consumption_mw: float
    balance_mw: float
    nps_price_eur_per_mwh: float | None = None


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_elering_response(system_raw: dict, price_raw: dict, fetched_at: datetime) -> EleringSnapshot:
    """Builds a snapshot from the two raw API responses: `system/with-plan`'s most recent "real"
    (not planned) row, and the matching-or-latest `nps/price` row for `PRICE_AREA`."""
    latest = system_raw["data"]["real"][-1]
    price_rows = price_raw["data"].get(PRICE_AREA, [])
    price = price_rows[-1]["price"] if price_rows else None
    return EleringSnapshot(
        fetched_at=fetched_at,
        timestamp=datetime.fromtimestamp(latest["timestamp"], tz=UTC),
        frequency_hz=latest["frequency"],
        production_mw=latest["production"],
        consumption_mw=latest["consumption"],
        balance_mw=latest["system_balance"],
        nps_price_eur_per_mwh=price,
    )


def _fetch_live(window_hours: float) -> EleringSnapshot:
    fetched_at = datetime.now(UTC)
    start = fetched_at - timedelta(hours=window_hours)
    params = f"start={_fmt(start)}&end={_fmt(fetched_at)}"

    system_resp = httpx.get(f"{SYSTEM_URL}?{params}", timeout=REQUEST_TIMEOUT_S)
    system_resp.raise_for_status()
    price_resp = httpx.get(f"{PRICE_URL}?{params}", timeout=REQUEST_TIMEOUT_S)
    price_resp.raise_for_status()

    return parse_elering_response(system_resp.json(), price_resp.json(), fetched_at)


def fetch(
    *, live: bool = False, window_hours: float = DEFAULT_WINDOW_HOURS, path: Path | None = None
) -> EleringSnapshot:
    """Loads the offline snapshot by default -- runtime-then-committed (see module docstring);
    `live=True` refetches and writes only to the runtime path, never the committed one. `path`
    overrides both (exact-file callers: tests, one-off scripts) -- no runtime/committed fallback
    when given explicitly."""
    if path is not None:
        if not live:
            return _load_snapshot(path)
        snapshot = _fetch_live(window_hours)
        _write_snapshot(snapshot, path)
        return snapshot

    if live:
        snapshot = _fetch_live(window_hours)
        _write_snapshot(snapshot, RUNTIME_SNAPSHOT_PATH)
        return snapshot
    if RUNTIME_SNAPSHOT_PATH.exists():
        return _load_snapshot(RUNTIME_SNAPSHOT_PATH)
    return _load_snapshot(SNAPSHOT_PATH)


def _load_snapshot(path: Path) -> EleringSnapshot:
    if not path.exists():
        raise EleringSnapshotError(f"no Elering snapshot at {path}; run fetch(live=True) once")
    return EleringSnapshot.model_validate(json.loads(path.read_text()))


def _write_snapshot(snapshot: EleringSnapshot, path: Path) -> None:
    # S8 bug fix (Opus review HIGH #3): atomic write (tmp file + os.replace, matching
    # `api.replays.write_cache`) -- a plain `write_text` lets a reader observe a truncated/partial
    # file if it reads mid-write, which `_load_snapshot`/`_feed_status` would then surface as a
    # hard 500 instead of a clean "feed unavailable".
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(snapshot.model_dump_json())
    os.replace(tmp_path, path)
