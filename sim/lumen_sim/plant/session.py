"""Live session lifecycle: one plant, one controller, one wall clock (docs/LIVE.md §5).

A session is to a live plant what `api/runs.Run` is to a batch run, and deliberately so: its id
**is** a run id. Every record the runner produces is appended to a `Run` published into the
existing `RunManager`, so `GET /runs/{id}`, `GET /runs/{id}/ticks/{n}` and the
`WS /runs/{id}/stream` playback the console already speaks work against a live session with no
change beyond which id you hand them. That is the stage proof: the same console, fed by something
that is not the simulator.

Framework-free (no FastAPI import), matching `api/runs.py`'s split, so it is testable without an
HTTP client.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from lumen_sim.api.registry import build_context, build_controller
from lumen_sim.api.runs import Run
from lumen_sim.engine.clock import TICK_MINUTES
from lumen_sim.plant.estimator import StateEstimator
from lumen_sim.plant.gateway import GatewayPlant
from lumen_sim.plant.kpis import scenario_result_from_records
from lumen_sim.plant.point_map import PointMap
from lumen_sim.plant.port import CommandClass, PlantPort
from lumen_sim.plant.replay import ReplayPlant
from lumen_sim.plant.runner import LiveRunner, LiveTick
from lumen_sim.plant.safety import LiveMode, SafetyGate
from lumen_sim.plant.simulated import SimulatedPlant
from lumen_sim.plant.sinks import AdvisorySink, OcppSink, aggregate_charger_fleets
from lumen_sim.plant.twin import TwinPrior
from lumen_sim.scenarios.assets import build_baselines
from lumen_sim.scenarios.library import PRESETS

logger = logging.getLogger(__name__)

__all__ = ["PlantKind", "PlantSession", "PlantSessionManager"]

PlantKind = str  # "simulated" | "replay" | "gateway"
PLANT_KINDS: frozenset[str] = frozenset({"simulated", "replay", "gateway"})

#: A live session holds a city twin and a runner thread; a demo process runs a handful at most.
MAX_SESSIONS = 4
#: Ticks a session runs before stopping on its own, so a forgotten demo cannot run for a week.
DEFAULT_MAX_TICKS = 96
#: What a simulated plant does when Lumen is not driving it -- the scenario's own current practice.
FALLBACK_PLANT_CONTROLLER = "tallinn_line_rotation"


@dataclass
class PlantSession:
    """One live session. `run` is the same object the `RunManager` serves under this id."""

    id: str
    scenario_id: str
    controller_name: str
    plant_kind: PlantKind
    mode: LiveMode
    runner: LiveRunner
    plant: PlantPort
    twin: TwinPrior
    run: Run
    max_ticks: int
    accel: float
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    _finalised: bool = field(default=False, init=False, repr=False)
    _finalise_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    @property
    def status(self) -> str:
        """Mirrors the `Run`'s own status, so `/plant/sessions/{id}` and `/runs/{id}` never
        disagree -- including during the moment between the last tick and the KPIs being ready."""
        if self._finalised:
            return self.run.status
        return "running" if (self.runner.running or self.runner.ticks) else "pending"

    def stop(self) -> None:
        self.runner.stop()
        self.finalise()

    def finalise(self, _runner: LiveRunner | None = None) -> None:
        """Flips the mirrored `Run` out of `"running"` and publishes its KPIs.

        Called both by `stop()` and, via `LiveRunner.on_finish`, when the session reaches
        `max_ticks` on its own -- otherwise `GET /runs/{id}` would report a finished session as
        still running and the console's WebSocket stream would wait forever for ticks that are
        never coming.
        """
        with self._finalise_lock:
            if self._finalised:
                return
            self._finalised = True
        # KPIs first, status last: a consumer that sees `"completed"` must already be able to read
        # everything that goes with it, and the WebSocket stream ends the moment it sees that.
        self._publish_kpis()
        self.run.error = self.runner.error
        self.run.status = "completed" if self.runner.ticks else "failed"

    def _publish_kpis(self) -> None:
        """Rebuilds a `ScenarioResult` from the records so `GET /runs/{id}` carries real KPIs."""
        if not self.runner.ticks:
            return
        from lumen_sim.kpi import compute_kpis

        fleet = self.twin.ctx.fleet
        result = scenario_result_from_records(
            self.runner.records(), ev_clusters=fleet.ev_clusters, batteries=fleet.batteries,
            gensets=fleet.gensets, n_ticks=len(self.runner.ticks),
        )
        try:
            self.run.kpis = compute_kpis(
                city=self.twin.city, result=result, ticks=self.run.ticks,
                ev_clusters=fleet.ev_clusters, gensets=fleet.gensets, batteries=fleet.batteries,
                shelter_sites=self.run.shelter_sites(),
                weather_series_c=self.twin.ctx.scenario.weather_series_c,
                start=self.twin.ctx.scenario.start,
            )
        except Exception:  # noqa: BLE001 -- a KPI failure must not lose the session's records
            logger.exception("KPI computation failed for plant session %s", self.id)

    def describe(self) -> dict:
        capabilities = self.plant.capabilities()
        latest: LiveTick | None = self.runner.ticks[-1] if self.runner.ticks else None
        return {
            "session_id": self.id,
            "run_id": self.id,
            "scenario_id": self.scenario_id,
            "controller_name": self.controller_name,
            "plant_kind": self.plant_kind,
            "plant_id": capabilities.plant_id,
            "plant_description": capabilities.description,
            "accepts": sorted(c.value for c in capabilities.accepts),
            "read_only": capabilities.read_only,
            "mode": self.mode.value,
            "status": self.status,
            "error": self.runner.error,
            "ticks_completed": len(self.runner.ticks),
            "max_ticks": self.max_ticks,
            "tick_seconds": capabilities.tick_seconds,
            "accel": self.accel,
            "created_at": self.created_at.isoformat(),
            "degraded_cell_ids": sorted(latest.degraded_cell_ids) if latest else [],
            "watchdog_tripped": bool(latest and latest.watchdog_tripped),
            "directive": latest.directive if latest else None,
            "quality_counts": self.runner.quality_counts(),
            "mapped_point_count": len(self.point_map.points),
        }

    @property
    def point_map(self) -> PointMap:
        """The map this session is estimating with -- empty for a plant with its own physics."""
        estimator = getattr(self.plant, "estimator", None)
        return estimator.point_map if estimator is not None else PointMap(city_id=self.twin.city.id)


class PlantSessionManager:
    """In-memory session store, mirroring `api/runs.RunManager`'s demo-scope tradeoffs."""

    def __init__(self, run_manager=None) -> None:
        self._sessions: dict[str, PlantSession] = {}
        self._lock = threading.Lock()
        self._reserved = 0  # slots taken by a create() still building its twin
        self._run_manager = run_manager

    # --- lifecycle --------------------------------------------------------------------------

    def create(
        self,
        *,
        scenario_id: str,
        controller_name: str,
        plant_kind: PlantKind = "gateway",
        mode: LiveMode = LiveMode.advisory,
        point_map_yaml: str | None = None,
        replay_path: str | Path | None = None,
        allow_list: frozenset[str] = frozenset(),
        max_ticks: int = DEFAULT_MAX_TICKS,
        accel: float = 1.0,
        start: datetime | None = None,
        autostart: bool = True,
    ) -> PlantSession:
        if plant_kind not in PLANT_KINDS:
            raise KeyError(f"unknown plant kind {plant_kind!r}; expected one of {sorted(PLANT_KINDS)}")
        for finished in self._reserve_slot():
            finished.stop()  # release its plant's threads before the reference is dropped
        try:
            return self._build(
                scenario_id=scenario_id, controller_name=controller_name, plant_kind=plant_kind,
                mode=mode, point_map_yaml=point_map_yaml, replay_path=replay_path,
                allow_list=allow_list, max_ticks=max_ticks, accel=accel, start=start,
                autostart=autostart,
            )
        except BaseException:
            self._release_slot()
            raise

    def _build(
        self,
        *,
        scenario_id: str,
        controller_name: str,
        plant_kind: PlantKind,
        mode: LiveMode,
        point_map_yaml: str | None,
        replay_path: str | Path | None,
        allow_list: frozenset[str],
        max_ticks: int,
        accel: float,
        start: datetime | None,
        autostart: bool,
    ) -> PlantSession:
        """Builds and registers one session. The caller already holds a reserved slot."""
        session_start = start or datetime.now(UTC)
        twin = TwinPrior.from_scenario(
            scenario_id,
            start=session_start,
            horizon_ticks=max(max_ticks + 8, 48),
            hazard_aware=plant_kind == "simulated",
        )
        point_map = _load_point_map(point_map_yaml, twin)
        plant = _build_plant(
            plant_kind, twin, point_map, mode=mode, replay_path=replay_path, n_ticks=max_ticks
        )
        session_id = str(uuid.uuid4())
        run = Run(
            id=session_id, scenario_id=scenario_id, controller_name=controller_name,
            n_ticks=max_ticks, status="running", ctx=twin.ctx,
        )
        runner = LiveRunner(
            plant=plant,
            controller=build_controller(controller_name, twin.ctx),
            twin=twin,
            gate=SafetyGate(
                mode=mode,
                allow_list=allow_list,
                commandable_asset_ids=plant.capabilities().commandable_asset_ids,
            ),
            accel=accel,
            on_tick=lambda tick: run.ticks.append(tick.record),
        )
        # `on_finish` is wired below, once the session object exists to receive it.
        session = PlantSession(
            id=session_id, scenario_id=scenario_id, controller_name=controller_name,
            plant_kind=plant_kind, mode=mode, runner=runner, plant=plant, twin=twin, run=run,
            max_ticks=max_ticks, accel=accel,
        )
        runner.on_finish = session.finalise
        with self._lock:
            self._sessions[session_id] = session
            self._reserved = max(0, self._reserved - 1)
        self._publish_as_run(run)
        if autostart:
            runner.start(max_ticks=max_ticks)
        return session

    def _release_slot(self) -> None:
        with self._lock:
            self._reserved = max(0, self._reserved - 1)

    def get(self, session_id: str) -> PlantSession | None:
        return self._sessions.get(session_id)

    def list(self) -> list[PlantSession]:
        return sorted(self._sessions.values(), key=lambda s: s.created_at, reverse=True)

    def delete(self, session_id: str) -> bool:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            return False
        session.stop()
        if self._run_manager is not None:
            self._run_manager.delete(session_id)
        return True

    def stop_all(self) -> None:
        for session_id in list(self._sessions):
            self.delete(session_id)

    def _reserve_slot(self) -> list[PlantSession]:
        """Takes one of `MAX_SESSIONS`, evicting finished sessions if that is what it takes.

        The reservation is held across construction (which is slow -- it builds a city twin), so
        two concurrent creates cannot both see a free slot. Returns the evicted sessions for the
        caller to `stop()` *outside* the lock: dropping a session's last reference without
        stopping it would strand its plant's background threads for the life of the process.
        """
        with self._lock:
            if len(self._sessions) + self._reserved < MAX_SESSIONS:
                self._reserved += 1
                return []
            evicted = [
                self._sessions.pop(session_id)
                for session_id, session in list(self._sessions.items())
                if session.status in ("completed", "failed")
            ]
            if len(self._sessions) + self._reserved >= MAX_SESSIONS:
                raise RuntimeError(
                    f"{MAX_SESSIONS} live plant sessions already running; stop one first"
                )
            self._reserved += 1
        return evicted

    # --- the run-registry bridge -------------------------------------------------------------

    def _publish_as_run(self, run: Run) -> None:
        """Makes this session visible to every `GET /runs/{id}` consumer.

        `RunManager` has no public way to adopt a `Run` it did not create, so this uses one if a
        future `register()` appears and otherwise inserts under the manager's own lock. That
        reach-in is the single line of coupling between this package and `api/runs.py`, and
        docs/LIVE.md §7 lists the four-line `RunManager.register` that removes it. Publishing is
        best-effort: a session that cannot be mirrored still runs and still serves its own
        `/plant/sessions/{id}` endpoints.
        """
        manager = self._run_manager
        if manager is None:
            return
        register = getattr(manager, "register", None)
        if callable(register):
            register(run)
            return
        try:
            with manager._lock:  # noqa: SLF001 -- documented above; see docs/LIVE.md §7
                manager._runs[run.id] = run  # noqa: SLF001
        except Exception:  # noqa: BLE001
            logger.warning("could not publish plant session %s as a run", run.id, exc_info=True)


# --- construction helpers -----------------------------------------------------------------------


def _load_point_map(point_map_yaml: str | None, twin: TwinPrior) -> PointMap:
    if not point_map_yaml:
        return PointMap(city_id=twin.city.id)
    # `from_yaml_text`, never `from_yaml`: this string comes from a request body and must not be
    # able to name a file on the server's disk (see `PointMap.from_yaml_text`).
    return PointMap.from_yaml_text(point_map_yaml).validate_against_city(
        twin.city, asset_ids=twin.asset_ids()
    )


def _build_plant(
    plant_kind: PlantKind,
    twin: TwinPrior,
    point_map: PointMap,
    *,
    mode: LiveMode,
    replay_path: str | Path | None,
    n_ticks: int,
) -> PlantPort:
    if plant_kind == "simulated":
        preset = PRESETS.get(twin.ctx.scenario_id)
        name = preset.current_practice_baseline if preset else FALLBACK_PLANT_CONTROLLER
        plant_controller = build_baselines(twin.city, twin.ctx.fleet)[
            name or FALLBACK_PLANT_CONTROLLER
        ]
        return SimulatedPlant(
            twin, plant_controller, n_ticks=n_ticks, accepts_der=mode is LiveMode.closed_loop_der
        )

    estimator = StateEstimator(point_map=point_map, twin=twin)
    if plant_kind == "replay":
        if replay_path is None:
            raise ValueError("a replay session needs `replay_path` pointing at a telemetry export")
        return ReplayPlant(estimator, replay_path, session_start=twin.start)

    accepts = {CommandClass.advisory}
    sinks: list = [AdvisorySink()]
    if mode is LiveMode.closed_loop_der:
        accepts.add(CommandClass.der_setpoint)
        sinks.append(OcppSink(fleets_by_cluster=aggregate_charger_fleets(twin.ctx.fleet.ev_clusters)))
    return GatewayPlant(
        estimator, accepts=frozenset(accepts), sinks=sinks, tick_seconds=TICK_MINUTES * 60.0
    )


def build_session_context(scenario_id: str):
    """Eagerly validates a scenario id before a session is built (raises `KeyError`)."""
    return build_context(scenario_id)
