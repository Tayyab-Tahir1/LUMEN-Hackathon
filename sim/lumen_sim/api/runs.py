"""Run lifecycle: build a `Stepper` for a scenario/controller pair, execute it off the event loop,
and keep its `TickRecord`s + KPIs in memory for the REST/WebSocket layer to serve. Framework-free
(no FastAPI import) so it is unit-testable without an HTTP client.
"""

from __future__ import annotations

import logging
import os
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from lumen_sim.api.registry import ScenarioContext, build_context, build_controller
from lumen_sim.domain import Site
from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.degraded import DegradedController
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.stepper import ScenarioResult, Stepper
from lumen_sim.kpi import compute_kpis
from lumen_sim.risk.signals import PrecursorSignal
from lumen_sim.risk.state_machine import degraded_mode
from lumen_sim.scenarios.assets import build_baselines
from lumen_sim.scenarios.library import PRESETS
from lumen_sim.scenarios.risk_timeline import risk_signals_by_tick

logger = logging.getLogger(__name__)

RunStatus = Literal["pending", "running", "completed", "failed"]

# M1: hackathon demo scope limits (docs/API.md "Run registry limits") -- a single process still
# needs *some* ceiling on concurrent MILP solves and total in-memory runs, even without real
# persistence or a job queue. Both are env-configurable so a deployed process can be tuned without
# a code change; each is read once at import time, matching how the rest of this module already
# treats these as process-wide constants.
MAX_CONCURRENT_RUNS = int(os.environ.get("LUMEN_MAX_CONCURRENT_RUNS", "2"))
MAX_RUNS = 20
# TTL reaper (docs/API.md "Run registry limits"): how long a run may sit unread before it is
# garbage-collected, keyed off `Run.last_accessed_at` rather than `created_at` so a run someone is
# actively polling never expires out from under them.
RUN_TTL_MIN = float(os.environ.get("LUMEN_RUN_TTL_MIN", "30"))
# How often a still-`pending` run's background thread rechecks whether it has been cancelled
# (deleted, or TTL-reaped) instead of blocking forever on the concurrency semaphore.
_SEMAPHORE_POLL_S = 0.5

# S4-fixes H2: a cyber attack corrupts the SCADA picture, so a real DSO falls back to manual/local
# control for the affected substations (docs/PLAN.md §6.5) -- an optimiser cannot trust corrupted
# telemetry. `cyber_scada` therefore always replays under its own baseline (already site-local)
# once the cyber precursor reaches Warning+ severity, regardless of the controller the caller
# requested; every other preset's requested controller is honoured as-is.
CYBER_DEGRADED_SCENARIO_ID = "cyber_scada"


def build_stepper(ctx: ScenarioContext, n_ticks: int) -> Stepper:
    """Mirrors `scenarios.run_compare.make_stepper`'s wiring exactly, plus the S4 risk engine:
    every scenario's precursor signals (`scenarios.risk_timeline`) are wired in so `TickRecord.risk`
    is populated for every real run, not just tests that build a `Stepper` by hand."""
    return Stepper(
        city=ctx.city,
        hazard_events=ctx.scenario.hazard_events,
        weather_by_tick=ctx.scenario.weather_series_c,
        start=ctx.scenario.start,
        gensets=ctx.fleet.gensets,
        ev_clusters=ctx.fleet.ev_clusters,
        batteries=ctx.fleet.batteries,
        autonomous_backup_ids=frozenset(b.id for b in ctx.fleet.batteries),
        asset_host_site_ids=ctx.fleet.host_site_ids,
        grid_import_cap_kw=ctx.grid_import_cap_kw,
        damaged_edges=ctx.scenario.damaged_edges,
        risk_signals_by_tick=risk_signals_by_tick(ctx.scenario_id, ctx.scenario, n_ticks),
    )


class CyberDegradedController:
    """Per-tick switch (docs/PLAN.md §6.5): defers to `normal` while the cyber precursor is below
    Warning severity; once it crosses Warning, this tick's decision instead comes from `manual`
    (a `DegradedController` wrapping the scenario's own current-practice baseline, so islanding is
    site-local and the affected cells' breaker/DER commands freeze at their last good reading)."""

    def __init__(
        self, normal: Controller, manual: DegradedController,
        risk_signals_by_tick: dict[int, tuple[PrecursorSignal, ...]],
    ) -> None:
        self.normal = normal
        self.manual = manual
        self.risk_signals_by_tick = risk_signals_by_tick

    def decide(self, state, forecast):
        signals = self.risk_signals_by_tick.get(state.tick, ())
        if degraded_mode(signals):
            return self.manual.decide(state, forecast)
        return self.normal.decide(state, forecast)


def wrap_for_risk(controller: Controller, ctx: ScenarioContext, n_ticks: int) -> Controller:
    """Applies `CyberDegradedController` for `cyber_scada`; every other scenario's controller
    passes through unchanged."""
    if ctx.scenario_id != CYBER_DEGRADED_SCENARIO_ID or not ctx.scenario.hazard_events:
        return controller
    affected = ctx.scenario.hazard_events[0].affected_cell_ids
    baseline_name = PRESETS[ctx.scenario_id].current_practice_baseline
    baseline = build_baselines(ctx.city, ctx.fleet)[baseline_name]
    manual = DegradedController(baseline, scada_lost_cell_ids=affected)
    return CyberDegradedController(
        controller, manual, risk_signals_by_tick(ctx.scenario_id, ctx.scenario, n_ticks)
    )


@dataclass
class ActionDecision:
    action_id: str
    decision: Literal["approved", "rejected"]
    tick: int
    note: str | None
    decided_at: datetime


@dataclass
class CellOverride:
    cell_id: str
    op: Literal["shed", "restore"]
    tick: int
    decided_at: datetime


@dataclass
class Run:
    id: str
    scenario_id: str
    controller_name: str
    n_ticks: int
    status: RunStatus = "pending"
    error: str | None = None
    ticks: list[TickRecord] = field(default_factory=list)
    result: ScenarioResult | None = None
    kpis: dict | None = None
    ctx: ScenarioContext | None = None
    actions_log: list[ActionDecision] = field(default_factory=list)
    cell_overrides: list[CellOverride] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_accessed_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    # Concurrency-slot bookkeeping (guarded by `RunManager._lock`, never read/written elsewhere):
    # `cancel_event` lets `delete()`/the TTL reaper tell a still-`pending` run's background thread
    # to stop waiting on the semaphore instead of leaking a thread blocked on it forever;
    # `slot_acquired`/`slot_released` make releasing that run's permit idempotent regardless of
    # whether the background thread or the manager gets there first.
    cancel_event: threading.Event = field(default_factory=threading.Event)
    slot_acquired: bool = False
    slot_released: bool = False

    def shelter_sites(self) -> list[Site]:
        return [s for s in self.ctx.city.sites if s.kind == "shelter"]


class RunManager:
    """In-memory run store. One process, one demo: no persistence -- a hackathon session's runs
    comfortably fit in memory for its lifetime (documented scope limit, matching
    `powerflow.PowerflowCache`'s same call). Three scope limits keep a single process from being
    overwhelmed (docs/API.md "Run registry limits"):

    - At most `MAX_CONCURRENT_RUNS` runs actually execute (build a `Stepper`, possibly solve a
      MILP) at once; `create()` still returns immediately regardless -- only the run's own
      background thread waits on the semaphore before doing real work, so a run created while at
      the cap starts life as `status="pending"` and flips to `"running"` once it acquires a slot.
    - At most `MAX_RUNS` runs are kept in memory; creating one past that cap evicts the
      least-recently-created run that is already `"completed"` or `"failed"`. A `"pending"` or
      `"running"` run is never evicted -- if every run in the registry is still live, the registry
      is allowed to briefly exceed `MAX_RUNS` rather than drop in-flight work.
    - `reap_stale()` (invoked opportunistically on every `create()`) drops `completed`/`failed`
      runs whose `last_accessed_at` is older than `RUN_TTL_MIN` minutes, and cancels any `pending`
      run stale by the same clock so its background thread gives up waiting on the semaphore
      instead of queuing forever. `running` runs are left alone -- there is no safe way to
      interrupt a `Stepper` mid-solve from another thread.
    """

    def __init__(self) -> None:
        self._runs: dict[str, Run] = {}
        self._lock = threading.Lock()
        self._semaphore = threading.Semaphore(MAX_CONCURRENT_RUNS)
        self._tick_hooks: list[Callable[[Run], None]] = []

    def add_tick_hook(self, hook: Callable[[Run], None]) -> None:
        """Registers a callback invoked after every tick any run in this manager completes (S6
        addendum: this is how the agent watcher gets wired into the run loop instead of only being
        reachable by a caller polling it by hand). Generic and agent-agnostic on purpose -- this
        module stays framework/agent-free (see the module docstring); `api/routes_agent.py` is what
        actually registers the agent watcher here, once both modules are already loaded, rather
        than this module importing `agent.*` and creating a cycle (`agent.runtime` imports
        `RunManager`)."""
        self._tick_hooks.append(hook)

    def _on_tick(self, run: Run, record: TickRecord) -> None:
        run.ticks.append(record)
        for hook in self._tick_hooks:
            try:
                hook(run)
            except Exception:  # noqa: BLE001 -- a hook's own failure must never break a run's ticks
                logger.exception("tick hook failed for run %s", run.id)

    def create(self, scenario_id: str, controller_name: str, max_ticks: int | None = None) -> Run:
        ctx = build_context(scenario_id)  # raises KeyError for an unknown scenario id
        build_controller(controller_name, ctx)  # validates controller_name eagerly
        total_ticks = len(ctx.scenario.weather_series_c)
        n_ticks = total_ticks if max_ticks is None else max(1, min(max_ticks, total_ticks))
        run = Run(id=str(uuid.uuid4()), scenario_id=scenario_id, controller_name=controller_name,
                  n_ticks=n_ticks, ctx=ctx)
        self.reap_stale()
        with self._lock:
            self._evict_oldest_finished_if_full()
            self._runs[run.id] = run
        # Status stays "pending" (the Run dataclass default) until the background thread actually
        # acquires a concurrency slot in `_execute` -- creation itself never blocks the caller.
        thread = threading.Thread(target=self._execute, args=(run,), daemon=True)
        thread.start()
        return run

    def _evict_oldest_finished_if_full(self) -> None:
        """Caller must hold `_lock`. No-op if under `MAX_RUNS` or if every run is still live."""
        if len(self._runs) < MAX_RUNS:
            return
        finished = [r for r in self._runs.values() if r.status in ("completed", "failed")]
        if not finished:
            return
        oldest = min(finished, key=lambda r: r.created_at)
        del self._runs[oldest.id]

    def reap_stale(self) -> int:
        """TTL sweep (docs/API.md "Run registry limits"): drops `completed`/`failed` runs whose
        `last_accessed_at` is older than `RUN_TTL_MIN` minutes, and cancels (see `delete()`) any
        `pending` run stale by the same clock -- a run nobody has polled in `RUN_TTL_MIN` minutes
        is presumed abandoned. `running` runs are never touched. Returns the number of runs
        dropped. Called opportunistically from `create()` rather than off a background timer
        thread -- matching this module's existing "no scheduler, no persistence" demo scope."""
        cutoff = datetime.now(UTC) - timedelta(minutes=RUN_TTL_MIN)
        with self._lock:
            stale = [
                run for run in self._runs.values()
                if run.last_accessed_at < cutoff and run.status in ("completed", "failed", "pending")
            ]
            for run in stale:
                del self._runs[run.id]
        for run in stale:
            run.cancel_event.set()
            self._release_slot(run)
        return len(stale)

    def _execute(self, run: Run) -> None:
        while True:
            if self._semaphore.acquire(timeout=_SEMAPHORE_POLL_S):
                break
            if run.cancel_event.is_set():
                return  # deleted/reaped while still queued -- never acquired a slot, never ran
        with self._lock:
            run.slot_acquired = True
            cancelled = run.cancel_event.is_set()
        if cancelled:
            # Cancelled in the instant between the acquire above and this check -- release the
            # slot we just took and stop before doing any real (and now-pointless) work.
            self._release_slot(run)
            return
        try:
            run.status = "running"
            controller = build_controller(run.controller_name, run.ctx)
            controller = wrap_for_risk(controller, run.ctx, run.n_ticks)
            stepper = build_stepper(run.ctx, run.n_ticks)
            result = stepper.run(
                controller, run.n_ticks, on_tick=lambda record: self._on_tick(run, record),
            )
            run.result = result
            run.kpis = compute_kpis(
                city=run.ctx.city, result=result, ticks=run.ticks,
                ev_clusters=run.ctx.fleet.ev_clusters, gensets=run.ctx.fleet.gensets,
                batteries=run.ctx.fleet.batteries, shelter_sites=run.shelter_sites(),
                weather_series_c=run.ctx.scenario.weather_series_c, start=run.ctx.scenario.start,
            )
            run.status = "completed"
        except Exception as exc:  # noqa: BLE001 -- surfaced via GET /runs/{id}, not swallowed
            logger.exception("run %s failed", run.id)
            run.status = "failed"
            run.error = str(exc)
        finally:
            self._release_slot(run)

    def _release_slot(self, run: Run) -> None:
        """Releases `run`'s concurrency-semaphore permit at most once, whichever of `_execute`'s
        own `finally` or an external `delete()`/`reap_stale()` call gets here first -- idempotent
        so a run torn down early can never double-release into the semaphore."""
        with self._lock:
            if not run.slot_acquired or run.slot_released:
                return
            run.slot_released = True
        self._semaphore.release()

    def get(self, run_id: str) -> Run | None:
        run = self._runs.get(run_id)
        if run is not None:
            run.last_accessed_at = datetime.now(UTC)
        return run

    def get_or_404(self, run_id: str) -> Run:
        run = self.get(run_id)
        if run is None:
            raise KeyError(run_id)
        return run

    def delete(self, run_id: str) -> bool:
        """Removes a run regardless of its status, and immediately releases its concurrency slot
        (docs/API.md "Run registry limits") rather than waiting for an orphaned background thread
        to finish naturally: a `running` run's slot is freed right away for a queued `pending` run
        to take, and a `pending` run's own thread is told (`cancel_event`) to stop waiting on the
        semaphore instead of ever starting real work. Returns whether the run existed."""
        with self._lock:
            run = self._runs.pop(run_id, None)
        if run is None:
            return False
        run.cancel_event.set()
        self._release_slot(run)
        return True
