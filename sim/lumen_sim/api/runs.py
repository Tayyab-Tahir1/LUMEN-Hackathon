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

from lumen_sim.api import live_state
from lumen_sim.api.registry import ScenarioContext, build_context, build_controller, is_milp
from lumen_sim.data import elering
from lumen_sim.domain import SHELTER_KINDS, Site
from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.degraded import DegradedController
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.stepper import ScenarioResult, Stepper
from lumen_sim.imports.apply import overlay_summary as _overlay_summary
from lumen_sim.kpi import compute_kpis
from lumen_sim.ml import loader as ml_loader
from lumen_sim.risk.signals import PrecursorSignal, inject_cyber_signals, inject_live_grid_signals
from lumen_sim.risk.state_machine import degraded_mode
from lumen_sim.scenarios.assets import build_baselines
from lumen_sim.scenarios.base import Scenario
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

# S7 fix round 2 item 1: `LUMEN_ML_FORECAST=1` opts a demo run's `MilpController` into the S7
# demand/PV forecast hooks (`optim.controller.MilpController.use_ml_forecast`, default off --
# `scenarios/assets.py.build_milp_controller` never sets it, so every existing quoted KPI stays
# reproducible unless this env var is explicitly set for the process). Read at call time, not
# import time, so tests can `monkeypatch.setenv` per-test without reloading this module.
_ML_FORECAST_ENV_VAR = "LUMEN_ML_FORECAST"
_ML_FORECAST_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _ml_forecast_enabled() -> bool:
    return os.environ.get(_ML_FORECAST_ENV_VAR, "").strip().lower() in _ML_FORECAST_TRUTHY


# S7 fix round 2 item 2: stand-in telemetry for `cyber_scada` (the engine has no telemetry-feature
# pipeline yet, docs/ML.md's honest limitation), ramped linearly from nominal at tick 0 to a
# "SCADA compromised" feature vector at the scenario's own hazard trigger tick and held there after
# -- the same lead-time-ramp shape `ramp_precursor` already uses for the scripted signal this
# replaces (`scenarios/risk_timeline.py.PRECURSOR_SPECS["cyber_scada"]`, lead_time_h=2.0, which for
# this preset equals its own trigger tick exactly, so the ramp spans tick 0..trigger_tick). The
# attack vector blends a command/frequency-jitter bump (flooded setpoints) with a reading/residual
# drift (spoofed readings) -- chosen empirically so the trained detector's live score crosses
# Warning partway through the ramp and reaches Emergency (>=0.9) at the trigger tick, matching what
# `sim/tests/test_api_risk_all_presets.py` already expects of every preset's precursor. Deterministic
# (no RNG): a demo run must reproduce the same score every time.
_CYBER_NOMINAL_FEATURES = {
    "reading_delta": 0.8, "command_rate": 1.2, "staleness_s": 12.0, "freq_jitter_hz": 0.02, "residual": 0.15,
}
_CYBER_ATTACK_FEATURES = {
    "reading_delta": 0.8 * 1.5,
    "command_rate": 1.2 * 3.0,
    "staleness_s": 12.0,
    "freq_jitter_hz": 0.02 * 1.5,
    "residual": 0.15 * 1.8,
}


def _cyber_telemetry_by_tick(scenario: Scenario, n_ticks: int) -> dict[int, dict[str, float]]:
    trigger_tick = scenario.hazard_events[0].trigger_tick if scenario.hazard_events else 0
    out: dict[int, dict[str, float]] = {}
    for tick in range(n_ticks):
        frac = 1.0 if trigger_tick <= 0 else min(1.0, tick / trigger_tick)
        out[tick] = {
            key: nominal + frac * (_CYBER_ATTACK_FEATURES[key] - nominal)
            for key, nominal in _CYBER_NOMINAL_FEATURES.items()
        }
    return out


def _live_grid_signals_if_on(
    signals: dict[int, tuple[PrecursorSignal, ...]], n_ticks: int
) -> dict[int, tuple[PrecursorSignal, ...]]:
    """S8 "live toggle" (docs/API.md): once `api.live_state.is_live()` (flipped on by a successful
    `POST /live/refresh`), every run's `grid_frequency_hz`/`grid_balance_mw` signals come from the
    live Elering snapshot instead of the scripted per-scenario ramp -- graceful no-op if live mode
    is off, or on but the snapshot file has somehow gone missing."""
    if not live_state.is_live():
        return signals
    try:
        snapshot = elering.fetch(live=False)
    except elering.EleringSnapshotError:
        return signals
    return inject_live_grid_signals(
        signals, frequency_hz=snapshot.frequency_hz, balance_mw=snapshot.balance_mw, n_ticks=n_ticks,
    )


def _risk_signals_for(ctx: ScenarioContext, n_ticks: int) -> dict[int, tuple[PrecursorSignal, ...]]:
    """`risk_signals_by_tick(...)` plus, for `cyber_scada` only and only when
    `sim/models/cyber_iforest.pkl` is present, the anomaly detector's live score in place of the
    scripted `security_cyber_indicator` ramp (S7 fix round 2 item 2 -- `inject_cyber_signals` was
    written in fix round 1 but nothing on the real run path called it). Graceful no-op -- today's
    scripted-ramp behaviour, completely unchanged -- without the artifact: `ml.anomaly.score`'s
    heuristic fallback would otherwise quietly substitute a *different* number than the documented
    demo ramp for a run with no trained model, which is not "no-op". Also applies the S8 live-grid
    override (see `_live_grid_signals_if_on`) regardless of scenario id."""
    signals = risk_signals_by_tick(ctx.scenario_id, ctx.scenario, n_ticks)
    signals = _live_grid_signals_if_on(signals, n_ticks)
    if ctx.scenario_id != CYBER_DEGRADED_SCENARIO_ID or ml_loader.load_cyber() is None:
        return signals
    telemetry = _cyber_telemetry_by_tick(ctx.scenario, n_ticks)
    return inject_cyber_signals(signals, telemetry)


def build_stepper(ctx: ScenarioContext, n_ticks: int) -> Stepper:
    """Mirrors `scenarios.run_compare.make_stepper`'s wiring exactly, plus the S4 risk engine:
    every scenario's precursor signals (`scenarios.risk_timeline`, `_risk_signals_for` above) are
    wired in so `TickRecord.risk` is populated for every real run, not just tests that build a
    `Stepper` by hand."""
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
        risk_signals_by_tick=_risk_signals_for(ctx, n_ticks),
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
    return CyberDegradedController(controller, manual, _risk_signals_for(ctx, n_ticks))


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
    # S8 pilot fix round 1 Phase B item 14: row counts per overlay kind this city had at creation
    # time (`imports.apply.overlay_summary`), frozen onto the run rather than read live so a run's
    # own metadata never changes retroactively if the city re-imports data after this run started.
    overlay_summary: dict[str, int] = field(default_factory=dict)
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
        """`domain.sites.SHELTER_KINDS` (school/community_centre/sports_hall), not a literal
        `kind == "shelter"` -- no real OSM pipeline (Tallinn, Helsinki, or Valencia) ever tags a
        site that way; this was silently zeroing people-hours-sheltered for every city until the
        domain-level fix landed (S8 pilot fix round 1 Phase B: no `kind == "shelter"` caller was
        updated to match, so this one was still stale)."""
        return [s for s in self.ctx.city.sites if s.kind in SHELTER_KINDS]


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
        # Public alias (S8): `api.replays.ReplayManager` shares this exact semaphore so a replay
        # compute draws from the same `MAX_CONCURRENT_RUNS` budget a live run does -- one job
        # queue, not two independent caps that could together run `2 * MAX_CONCURRENT_RUNS` CPU-
        # heavy solves at once.
        self.semaphore = self._semaphore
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

    def create(
        self, scenario_id: str, controller_name: str, max_ticks: int | None = None,
        city_id: str = "tallinn", baseline: bool = False, force: bool = False,
    ) -> Run:
        # KeyError: unknown scenario id. FileNotFoundError (via `load_city`): unknown city id.
        # ApplicabilityError: scenario_id not applicable to city_id and force=False.
        ctx = build_context(scenario_id, city_id, baseline=baseline, force=force)
        build_controller(controller_name, ctx)  # validates controller_name eagerly
        total_ticks = len(ctx.scenario.weather_series_c)
        n_ticks = total_ticks if max_ticks is None else max(1, min(max_ticks, total_ticks))
        # S8 pilot fix round 2 item 9: `?baseline=true` builds `ctx` from the untouched OSM pack
        # (`build_context` never applies the overlay for that run), so a baseline run reporting
        # non-zero overlay row counts would falsely imply imported data shaped it. Empty here keeps
        # `overlay_summary` an honest answer to "what overlay data actually fed this specific run".
        run_overlay_summary = {} if baseline else _overlay_summary(city_id)
        run = Run(id=str(uuid.uuid4()), scenario_id=scenario_id, controller_name=controller_name,
                  n_ticks=n_ticks, ctx=ctx, overlay_summary=run_overlay_summary)
        self.reap_stale()
        with self._lock:
            self._evict_oldest_finished_if_full()
            self._runs[run.id] = run
        # Status stays "pending" (the Run dataclass default) until the background thread actually
        # acquires a concurrency slot in `_execute` -- creation itself never blocks the caller.
        thread = threading.Thread(target=self._execute, args=(run,), daemon=True)
        thread.start()
        return run

    def register(self, run: Run) -> None:
        """Adopts a `Run` this manager did not build itself (docs/LIVE.md §7 item 3) -- makes it
        visible to every `GET /runs/{id}` consumer exactly as `create()`'s own inserted `Run`
        would be, minus the scenario/controller construction and background-thread dispatch
        `create()` also does (the caller already ran/owns that; `plant.session` is today's only
        caller, publishing a live plant session as a run). Does not call `reap_stale()` first --
        that is `create()`'s own opportunistic-sweep call site, not a `register()` concern."""
        with self._lock:
            self._evict_oldest_finished_if_full()
            self._runs[run.id] = run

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
            if is_milp(controller) and _ml_forecast_enabled():
                controller.use_ml_forecast = True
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
