"""Replay job lifecycle + on-disk cache (S8 "Replays", docs/API.md). One `Replay` per case-library
preset id -- `replay_id` is always the preset id itself (one canonical replay per preset, unlike
`/runs`' fresh uuid per call).

Bug fix (Lumen supervisor fable, confirmed by the web worker's e2e suite): a replay must **never**
solve inside `GET /replays/{id}`'s request thread -- an earlier design ran the full-horizon MILP
synchronously on a cache miss and stalled the shared uvicorn process. `ReplayManager` instead
mirrors `api.runs.RunManager`'s background-thread + semaphore pattern.

Bug fix (Opus review, docs/briefs/S8-sim-fixes.md CRITICAL #1): `ReplayManager` used to read the
module-level `REPLAY_CACHE_DIR`/`run_replay_controller`/`assemble_replay` at call time inside
`_execute`, so a test that monkeypatches those names for its own duration could leak a background
thread past teardown -- once monkeypatch reverted, that thread resolved the *real* names and wrote
a test fake into the *real* `sim/data/replays/<preset_id>.json`, corrupting it
(`tests/test_api_replays.py`'s `aging_cable.json` corruption). `ReplayManager` now takes its cache
directory and compute functions **by injection** at construction (defaulting to the real ones),
captured as instance attributes -- a leaked thread from a test-constructed manager can only ever
reach that manager's own injected (test-local) cache dir and fake compute function, never the real
module-level state, regardless of monkeypatch timing. `tests/test_api_replays.py` also now joins
every job thread before a test returns, as defence in depth.

Bug fix (Opus review HIGH #7): a replay compute and a live run share `RunManager`'s concurrency
semaphore (so together they never exceed `MAX_CONCURRENT_RUNS` CPU-heavy solves), but nothing
previously stopped *two* replay jobs from both acquiring a permit and holding *every* slot,
starving every live run. `ReplayManager` now also holds its own dedicated `threading.Semaphore(1)`
that every job acquires before the shared one -- at most one replay computes at a time, so with the
default `MAX_CONCURRENT_RUNS=2` a live run always has at least one slot free. A `failed` job is
retried on the next `POST /replays` rather than staying permanently stuck (`get_or_start` below).

Bug fix (Opus review HIGH #3): cache entries are now versioned (`schema_version` + `inputs_hash`
over the preset id, the fixed narrative fields, every KPI assumption constant, and a bumped code
version) -- `load_cached` treats a mismatch, or invalid/partial JSON, as a cache miss rather than
serving stale or corrupt data. Writes are atomic (`.tmp` + `os.replace`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

from lumen_sim.api.replay_compute import ASSUMPTIONS, assemble_replay, run_replay_controller
from lumen_sim.api.runs import RunManager
from lumen_sim.data.snapshot_io import SNAPSHOT_DIR
from lumen_sim.scenarios.library import PRESETS, LibraryPreset

logger = logging.getLogger(__name__)

ReplayStatus = Literal["pending", "running", "completed", "failed"]
ReplayPhase = Literal["as_happened", "with_lumen"]

REPLAY_CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "replays"
_SEMAPHORE_POLL_S = 0.5
_PROGRESS_BY_PHASE: dict[ReplayPhase | None, float] = {None: 0.0, "as_happened": 0.1, "with_lumen": 0.55}

# Bumped whenever `replay_compute`'s payload shape or formulas change materially -- a cache entry
# written by older code is a guaranteed miss rather than being served as if it matched today's
# formulas (Opus review HIGH #3). REPLAY_SCHEMA_VERSION covers the *shape*; REPLAY_CODE_VERSION
# covers formula/constant changes that keep the same shape (e.g. a VoLL constant tweak) -- both
# feed `_inputs_hash` so either kind of change invalidates the cache.
REPLAY_SCHEMA_VERSION = 2
REPLAY_CODE_VERSION = "s8-fix-1-comfort-voll-split"


# S8 pilot fix round 2 item 7: `_inputs_hash` covered the preset's own fixed fields and every KPI
# assumption constant, but never the CITY PACK itself -- every preset `replays.py` handles runs on
# Tallinn (`scenarios.library`'s own module docstring: "Every preset here runs on the Tallinn
# twin"; the new climate presets in `scenarios.library_climate` are not in this module's `PRESETS`
# at all, hence item 14's "new presets are not replayable" doc note), so a Tallinn pack edit
# (`sites.geojson`/`cells.geojson`/`edges.json`) previously left every cached replay looking fresh
# even though the underlying city had changed. Verified today's cache was still fresh by mtime
# (last pack edit 21:20, cache regenerated 21:50-22:10) -- this closes the gap for the *next* edit.
_TALLINN_PACK_FILES = ("sites.geojson", "cells.geojson", "edges.json")


@lru_cache(maxsize=1)
def _tallinn_pack_fingerprint() -> str:
    """Size + sha256 of every file in `_TALLINN_PACK_FILES`, computed once per process (not once
    per cache read -- these files are only a few hundred KB to a couple MB, but this is still on
    the hot path for every `GET /replays/{id}` cache check). A process that edits the committed
    Tallinn pack on disk while it is already running would need a restart to see a fresh
    fingerprint here -- the same limitation `city_meta`'s own cache already documents."""
    hasher = hashlib.sha256()
    for filename in _TALLINN_PACK_FILES:
        path = SNAPSHOT_DIR / "tallinn" / filename
        data = path.read_bytes()
        hasher.update(f"{filename}:{len(data)}:".encode())
        hasher.update(hashlib.sha256(data).digest())
    return hasher.hexdigest()[:16]


def _inputs_hash(preset_id: str) -> str:
    """Cheap proxy for "would this preset's replay compute differently now": the preset's own
    fixed narrative fields (not a rebuilt `Scenario`/`City` -- that needs a full city load, too
    expensive to pay on every cache read) plus every KPI assumption constant `assemble_replay`
    exposes in `assumptions`, plus `REPLAY_CODE_VERSION`, plus the Tallinn pack's own fingerprint
    (item 7). A scenario-parameter change that isn't also a code-version bump won't be caught by
    this hash alone; `REPLAY_CODE_VERSION` is the documented place to bump for that too."""
    preset = PRESETS[preset_id]
    payload = {
        "preset_id": preset.id,
        "event_date": preset.event_date,
        "current_practice_baseline": preset.current_practice_baseline,
        "narrative": preset.narrative,
        "as_happened_summary": preset.as_happened_summary,
        "assumptions": ASSUMPTIONS,
        "code_version": REPLAY_CODE_VERSION,
        "pack_fingerprint": _tallinn_pack_fingerprint(),
    }
    blob = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _cache_path(preset_id: str, cache_dir: Path) -> Path:
    if preset_id not in PRESETS:
        raise KeyError(preset_id)
    return cache_dir / f"{preset_id}.json"


def is_cached(preset_id: str, cache_dir: Path = REPLAY_CACHE_DIR) -> bool:
    path = _cache_path(preset_id, cache_dir)
    return path.exists() and load_cached(preset_id, cache_dir) is not None


def load_cached(preset_id: str, cache_dir: Path = REPLAY_CACHE_DIR) -> dict | None:
    path = _cache_path(preset_id, cache_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, ValueError, OSError):
        logger.warning("replay cache %s is unreadable -- treating as a miss", path)
        return None
    if not isinstance(data, dict):
        return None
    stale = (
        data.get("schema_version") != REPLAY_SCHEMA_VERSION
        or data.get("inputs_hash") != _inputs_hash(preset_id)
    )
    if stale:
        return None
    return data


def write_cache(preset_id: str, payload: dict, cache_dir: Path = REPLAY_CACHE_DIR) -> dict:
    """Atomic write (`.tmp` + `os.replace`, Opus review HIGH #3): a reader can never observe a
    partially-written file. Returns the annotated payload (with `schema_version`/`inputs_hash`
    added) actually written, so the caller's in-memory `Replay.result` matches what a later
    process restart would load back from disk."""
    annotated = {**payload, "schema_version": REPLAY_SCHEMA_VERSION, "inputs_hash": _inputs_hash(preset_id)}
    cache_dir.mkdir(parents=True, exist_ok=True)
    final_path = _cache_path(preset_id, cache_dir)
    tmp_path = final_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(annotated))
    os.replace(tmp_path, final_path)
    return annotated


@dataclass
class Replay:
    preset_id: str
    status: ReplayStatus = "pending"
    phase: ReplayPhase | None = None
    error: str | None = None
    result: dict | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    cancel_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = field(default=None, repr=False, compare=False)
    slot_acquired: bool = False
    slot_released: bool = False

    def progress(self) -> float:
        """Coarse two-phase estimate: 0.0 queued, 0.1 solving `as_happened`, 0.55 solving
        `with_lumen` (the MILP half is the slower one), 1.0 once `status == "completed"`. Not a
        per-tick fraction -- `run_replay_controller` reports no finer progress than "which
        controller is currently solving"."""
        if self.status == "completed":
            return 1.0
        return _PROGRESS_BY_PHASE[self.phase]


class ReplayManager:
    """In-memory job tracker, backed by the on-disk cache. `get_or_start` is `POST /replays`'s
    only entry point: cache hit -> `status="completed"` immediately, no thread spawned; cache miss
    and no job in flight -> starts one; cache miss and a job already running -> returns the
    in-flight `Replay` as-is (idempotent -- a second `POST` for the same preset never starts a
    second compute); a previously `failed` job is retried (a fresh `Replay`, fresh attempt) rather
    than staying stuck. `peek` is `GET /replays{,/{id}}`'s only entry point -- read-only, starts
    nothing, so a poll can never itself trigger a solve.

    `cache_dir`/`compute_controller`/`assemble` are injected (default: the real ones) specifically
    so a test can construct an isolated manager whose background thread can *never* reach the real
    cache directory or run a real engine solve, even if that thread outlives the test that started
    it (see the module docstring's CRITICAL #1 bug-fix note)."""

    def __init__(
        self, run_manager: RunManager, *,
        cache_dir: Path = REPLAY_CACHE_DIR,
        compute_controller=run_replay_controller,
        assemble=assemble_replay,
    ) -> None:
        self._run_semaphore = run_manager.semaphore
        # Dedicated cap (Opus review HIGH #7): at most one replay computes at a time, so a replay
        # can hold at most one of `run_manager.semaphore`'s permits -- it can never take every
        # slot and starve every live run.
        self._replay_semaphore = threading.Semaphore(1)
        self._cache_dir = cache_dir
        self._compute_controller = compute_controller
        self._assemble = assemble
        self._jobs: dict[str, Replay] = {}
        self._lock = threading.Lock()

    def is_cached(self, preset_id: str) -> bool:
        return is_cached(preset_id, self._cache_dir)

    def load_cached(self, preset_id: str) -> dict | None:
        return load_cached(preset_id, self._cache_dir)

    def get_or_start(self, preset_id: str) -> Replay:
        if preset_id not in PRESETS:
            raise KeyError(preset_id)
        with self._lock:
            existing = self._jobs.get(preset_id)
            if existing is not None and existing.status != "failed":
                return existing
            cached = self.load_cached(preset_id)
            if cached is not None:
                replay = Replay(preset_id=preset_id, status="completed", result=cached)
                self._jobs[preset_id] = replay
                return replay
            replay = Replay(preset_id=preset_id)  # fresh attempt, including retry-after-failure
            self._jobs[preset_id] = replay
        thread = threading.Thread(target=self._execute, args=(replay,), daemon=True)
        replay.thread = thread
        thread.start()
        return replay

    def peek(self, preset_id: str) -> Replay | None:
        """Read-only lookup against the in-memory job table only -- does **not** fall back to the
        disk cache (the route layer does that, see `routes_replays.get_replay`), so this method
        alone never does file I/O and is safe to call from a hot poll loop."""
        return self._jobs.get(preset_id)

    def _acquire_both(self, replay: Replay) -> bool:
        """Acquires the dedicated replay slot, then a shared run-manager slot, both via the same
        cancellable poll loop `RunManager._execute` uses. Returns `False` (and releases whatever
        it already holds) if `replay.cancel_event` fires while waiting -- mirrors `RunManager`,
        even though nothing cancels a replay job today."""
        while True:
            if self._replay_semaphore.acquire(timeout=_SEMAPHORE_POLL_S):
                break
            if replay.cancel_event.is_set():
                return False
        while True:
            if self._run_semaphore.acquire(timeout=_SEMAPHORE_POLL_S):
                return True
            if replay.cancel_event.is_set():
                self._replay_semaphore.release()
                return False

    def _execute(self, replay: Replay) -> None:
        if not self._acquire_both(replay):
            return
        replay.slot_acquired = True
        try:
            replay.status = "running"
            preset: LibraryPreset = PRESETS[replay.preset_id]
            replay.phase = "as_happened"
            as_happened = self._compute_controller(preset, preset.current_practice_baseline)
            replay.phase = "with_lumen"
            with_lumen = self._compute_controller(preset, "lumen_milp")
            payload = self._assemble(preset, as_happened, with_lumen)
            annotated = write_cache(replay.preset_id, payload, self._cache_dir)
            replay.result = annotated
            replay.status = "completed"
        except Exception as exc:  # noqa: BLE001 -- surfaced via GET /replays/{id}, not swallowed
            logger.exception("replay %s failed", replay.preset_id)
            replay.status = "failed"
            replay.error = str(exc)
        finally:
            if not replay.slot_released:
                replay.slot_released = True
                self._run_semaphore.release()
                self._replay_semaphore.release()
