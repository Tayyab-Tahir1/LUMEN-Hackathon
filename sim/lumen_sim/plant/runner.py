"""`LiveRunner`: the wall-clock tick loop against a plant (docs/LIVE.md §5).

One tick is: **read -> estimate -> degrade -> decide -> gate -> apply -> record**. The last step is
the point of the whole package -- a live session emits the same `TickRecord` stream the batch run
does, so the existing console, the WebSocket stream and the KPI code work unchanged against a real
system.

`step()` does exactly one tick and never sleeps, which is what the tests drive. `run()` wraps it in
a wall clock: `tick_seconds` (900 in production) divided by `accel` (60 for a demo that shows a
day in 24 minutes). Nothing about the physics changes with `accel`; only how long the loop waits.

The mode ladder lives in `plant/safety.py` and is passed through here unchanged:

| mode | what leaves | what the record shows |
|---|---|---|
| `shadow` | nothing at all | what Lumen would have done, beside what the plant did |
| `advisory` | proposals to the operator queue | the same, plus the queue |
| `closed_loop_der` | allow-listed DER setpoints | what was actually applied |

Degraded mode is wired, not simulated: every cell the estimator marks stale/missing/substituted
goes into the `DegradedController`'s `scada_lost_cell_ids` for that tick, so commands to it freeze
at the last value that actually reached it -- `engine/degraded.py`, unmodified.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.engine.degraded import DegradedController
from lumen_sim.engine.records import AlertRecord, TickRecord
from lumen_sim.engine.state import Actions
from lumen_sim.engine.stepper import FORECAST_HORIZON_TICKS
from lumen_sim.plant.port import CommandResult, PlantPort, PlantSnapshot, Quality
from lumen_sim.plant.safety import LiveMode, SafetyGate
from lumen_sim.plant.tick_builder import DerLedger, build_live_tick_record
from lumen_sim.plant.twin import TwinPrior
from lumen_sim.risk.state_machine import RiskState, RiskStateMachine, degraded_mode

logger = logging.getLogger(__name__)

__all__ = ["LiveRunner", "LiveTick"]


@dataclass(frozen=True)
class LiveTick:
    """One completed live tick: the record the console reads, plus the audit trail behind it."""

    tick: int
    at: datetime
    record: TickRecord
    snapshot: PlantSnapshot
    actions: Actions
    accepted: Actions
    results: tuple[CommandResult, ...]
    watchdog_tripped: bool = False
    directive: str | None = None
    #: In `shadow`/`advisory`, the counterfactual: the same tick had the plant done what Lumen
    #: said. `None` in `closed_loop_der`, where `record` already is what Lumen did.
    shadow_record: TickRecord | None = None

    @property
    def degraded_cell_ids(self) -> frozenset[str]:
        return self.snapshot.degraded_cell_ids


@dataclass
class LiveRunner:
    """Drives one plant with one controller. Not thread-safe; one runner per session thread."""

    plant: PlantPort
    controller: Controller
    twin: TwinPrior
    gate: SafetyGate = field(default_factory=SafetyGate)
    ledger: DerLedger | None = None
    charger_fleets: tuple[ChargerFleet, ...] = ()
    #: Also compute the "Lumen would have ..." record each tick. One extra dispatch per tick.
    compute_shadow: bool = True
    forecast_ticks: int = FORECAST_HORIZON_TICKS
    accel: float = 1.0
    on_tick: Callable[[LiveTick], None] | None = None
    #: Called once when `run()` returns, for any reason. A session uses it to flip its mirrored
    #: `Run` out of `"running"`, without which the console's WS stream would wait forever for
    #: ticks that are never coming.
    on_finish: Callable[[LiveRunner], None] | None = None
    activated_shelter_ids: frozenset[str] = frozenset()
    ticks: list[LiveTick] = field(default_factory=list, repr=False)
    error: str | None = None
    shadow_ledger: DerLedger | None = field(default=None, init=False, repr=False)
    _degraded: DegradedController | None = field(default=None, init=False, repr=False)
    _risk: RiskStateMachine = field(default_factory=RiskStateMachine, init=False, repr=False)
    _stop: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _finished: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _plant_closed: bool = field(default=False, init=False, repr=False)
    _thread: threading.Thread | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self._degraded = DegradedController(
            inner=self.controller, asset_cell_ids=self.twin.cell_of_asset()
        )
        if self.ledger is None:
            estimator = getattr(self.plant, "estimator", None)
            self.ledger = (
                DerLedger(
                    energy_kwh=estimator.energy_kwh,
                    fuel_kwh=estimator.fuel_kwh,
                    capacity_kwh=self.twin.capacity_kwh(),
                    genset_on=estimator.genset_on,
                )
                if estimator is not None
                else DerLedger.from_twin(self.twin)
            )
        self.shadow_ledger = DerLedger(
            energy_kwh=dict(self.ledger.energy_kwh),
            fuel_kwh=dict(self.ledger.fuel_kwh),
            capacity_kwh=dict(self.ledger.capacity_kwh),
            genset_on=dict(self.ledger.genset_on),
        )

    @property
    def mode(self) -> LiveMode:
        return self.gate.mode

    @property
    def tick_interval_s(self) -> float:
        return self.plant.capabilities().tick_seconds / max(1e-6, self.accel)

    # --- one tick ---------------------------------------------------------------------------

    def step(self, now: datetime | None = None) -> LiveTick:
        """Read, decide, gate, apply, record. Never sleeps; raises whatever the plant raises."""
        now = now or datetime.now(UTC)
        snapshot = self.plant.read_state(now)
        forecast = self.plant.forecast(now, self.forecast_ticks)

        self._degraded.scada_lost_cell_ids = snapshot.degraded_cell_ids
        actions = self._degraded.decide(snapshot.state, forecast)

        decision = self.gate.screen(actions, snapshot, now=now)
        report = self.plant.apply(decision.approved, commands=decision.commands)
        results = decision.results + report.results

        risk = self._risk_scores(snapshot)
        # The controller's own alerts (`scada_stale`, ...) describe the *situation*, not the
        # commands, so they belong on the plant record even when nothing Lumen asked was applied.
        record = self._record(
            snapshot, _carry_alerts(report.accepted, actions.alerts), decision, risk,
            ledger=self.ledger,
        )
        shadow = (
            self._record(snapshot, actions, decision, risk, ledger=self.shadow_ledger, shadow=True)
            if self.compute_shadow and self.mode is not LiveMode.closed_loop_der
            else None
        )
        tick = LiveTick(
            tick=snapshot.state.tick, at=now, record=record, snapshot=snapshot, actions=actions,
            accepted=report.accepted, results=results,
            watchdog_tripped=decision.watchdog_tripped, directive=decision.directive,
            shadow_record=shadow,
        )
        self.ticks.append(tick)
        if self.on_tick is not None:
            self.on_tick(tick)
        return tick

    def _record(
        self, snapshot, actions: Actions, decision, risk: dict[str, float], *,
        ledger: DerLedger, shadow: bool = False,
    ) -> TickRecord:
        """One record from one action set, against one DER ledger.

        Called twice per tick outside closed loop. `record` is **what the plant did**: the
        simulator's own `TickRecord` where the plant has physics, otherwise the twin's evaluation
        of the estimated grid state (energised cells, demand and DER all from telemetry) under the
        actions that were actually accepted -- which, in shadow and advisory, is none of Lumen's.
        `shadow_record` is the counterfactual against the same estimated state under Lumen's full
        decision, on its own cumulative ledger, so "Lumen would have kept T0 alive for N hours" is
        a number and not a claim. A `live_mode` alert on every record says which one it is.
        """
        annotated = _with_mode_alerts(actions, self.mode, decision, shadow=shadow)
        own = None if shadow else getattr(self.plant, "last_tick_record", None)
        record = own() if callable(own) else None
        if record is not None:
            return record.model_copy(
                update={
                    "risk": risk,
                    "alerts": record.alerts + _alert_rows(annotated.alerts[len(actions.alerts):]),
                }
            )
        return build_live_tick_record(
            twin=self.twin,
            snapshot=snapshot,
            actions=annotated,
            ledger=ledger,
            tick_time=self.twin.tick_time(snapshot.state.tick),
            risk=risk,
            activated_shelter_ids=self.activated_shelter_ids,
            charger_fleets=self.charger_fleets,
        )

    def _risk_scores(self, snapshot: PlantSnapshot) -> dict[str, float]:
        """Scripted precursors where the twin has them, plus live telemetry health.

        A pure live session has no scripted timeline, so `state` stays at whatever the telemetry
        itself justifies. `degraded_mode` is true whenever the plant's picture is incomplete --
        the same flag the console already renders, driven by something real.
        """
        signals = self.twin.stepper.risk_signals_by_tick.get(snapshot.state.tick, ())
        state = self._risk.step(snapshot.state.tick, signals)
        degraded_points = sum(1 for q in snapshot.quality if q.is_degrading)
        scores = {
            "state": float(list(RiskState).index(state)),
            "degraded_mode": 1.0 if (degraded_mode(signals) or snapshot.degraded_cell_ids) else 0.0,
            "telemetry_points_total": float(len(snapshot.quality)),
            "telemetry_points_degraded": float(degraded_points),
            "telemetry_cells_degraded": float(len(snapshot.degraded_cell_ids)),
        }
        scores.update({f"signal:{s.id}": float(s.severity()) for s in signals})
        age_s = snapshot.telemetry_age_s(snapshot.taken_at)
        if age_s is not None:
            scores["telemetry_age_s"] = age_s
        return scores

    # --- the wall clock ------------------------------------------------------------------------

    def run(self, max_ticks: int | None = None) -> None:
        """Blocking loop. Stops on `stop()`, on `max_ticks`, or when the plant runs out."""
        try:
            self._loop(max_ticks)
        finally:
            # A session that simply reaches `max_ticks` must release the plant's threads and
            # drivers too, not only one that an operator stops: otherwise a completed session
            # leaks its Stepper thread until the process dies.
            self.close_plant()
            self._finished.set()
            if self.on_finish is not None:
                try:
                    self.on_finish(self)
                except Exception:  # noqa: BLE001 -- a callback must not mask the loop's outcome
                    logger.exception("on_finish callback failed")

    def _loop(self, max_ticks: int | None) -> None:
        completed = 0
        while not self._stop.is_set() and (max_ticks is None or completed < max_ticks):
            started = datetime.now(UTC)
            try:
                self.step()
            except Exception as exc:  # noqa: BLE001 -- a session records its own failure
                self.error = str(exc)
                logger.info("live session stopped: %s", exc)
                return
            completed += 1
            if max_ticks is not None and completed >= max_ticks:
                return
            elapsed = (datetime.now(UTC) - started).total_seconds()
            self._stop.wait(timeout=max(0.0, self.tick_interval_s - elapsed))

    def start(self, max_ticks: int | None = None) -> None:
        """Runs `run` on a background thread -- how an API session is driven."""
        if self._thread is not None:
            return
        self._stop.clear()
        self._finished.clear()
        self._thread = threading.Thread(
            target=self.run, args=(max_ticks,), name="lumen-live-runner", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Asks the loop to stop, unblocks it, and waits for it.

        Closing the plant is what actually unblocks a tick that is parked reading from it
        (`SimulatedPlant.read_state` waits on its Stepper thread), so it happens *before* the
        join rather than after -- otherwise stopping a session mid-tick would wait out the read
        timeout. The thread reference is only dropped once the thread has really finished, so
        `running` never claims a still-executing loop has stopped.
        """
        self._stop.set()
        thread = self._thread
        if thread is None or thread is threading.current_thread():
            self.close_plant()
            return
        self.close_plant()
        thread.join(timeout=timeout)
        if thread.is_alive():
            logger.warning("live runner did not stop within %.1fs; leaving it to finish", timeout)
            return
        self._thread = None

    def close_plant(self) -> None:
        """Idempotent plant teardown, called from `run()`'s `finally` and from `stop()`."""
        if self._plant_closed:
            return
        self._plant_closed = True
        try:
            self.plant.close()
        except Exception:  # noqa: BLE001 -- teardown must not mask why the session ended
            logger.exception("plant close failed")

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def finished(self) -> bool:
        """True once `run()` has returned -- including when it ran to `max_ticks` on its own."""
        return self._finished.is_set()

    # --- reporting ---------------------------------------------------------------------------------

    def records(self) -> list[TickRecord]:
        # Snapshot first: the runner thread may still be appending while a reader (KPI publication
        # on session teardown) iterates.
        return [tick.record for tick in list(self.ticks)]

    def shadow_records(self) -> list[TickRecord]:
        """The counterfactual stream, empty in closed loop (where there is nothing to counter)."""
        return [tick.shadow_record for tick in list(self.ticks) if tick.shadow_record is not None]

    def command_log(self) -> list[CommandResult]:
        return [result for tick in self.ticks for result in tick.results]

    def quality_rows(self) -> list[dict[str, object]]:
        """Per-point freshness of the latest tick, for `GET /plant/sessions/{id}/quality`."""
        if not self.ticks:
            return []
        return [
            {
                "target": row.target,
                "tag": row.tag,
                "quality": row.quality.value,
                "source": row.source,
                "age_s": row.age_s,
                "ts": row.ts.isoformat() if row.ts else None,
                "cell_id": row.cell_id,
                "degrading": row.is_degrading,
            }
            for row in self.ticks[-1].snapshot.quality
        ]

    def quality_counts(self) -> dict[str, int]:
        if not self.ticks:
            return {q.value: 0 for q in Quality}
        return self.ticks[-1].snapshot.quality_counts()


#: Alert kind stamped on every live record so no reader can mistake a counterfactual for reality.
LIVE_MODE_ALERT = "live_mode"
WATCHDOG_ALERT = "watchdog"


SHADOW_ALERT = "shadow_counterfactual"


def _carry_alerts(actions: Actions, alerts: tuple[tuple[str, str], ...]) -> Actions:
    if actions.alerts == alerts:
        return actions
    return Actions(
        forced_off_cells=actions.forced_off_cells,
        der_setpoints_kw=dict(actions.der_setpoints_kw),
        genset_on=dict(actions.genset_on),
        genset_level_kw=dict(actions.genset_level_kw),
        pv_curtailment_kw=dict(actions.pv_curtailment_kw),
        alerts=alerts,
        tier_exempt=actions.tier_exempt,
        islanding_mode=actions.islanding_mode,
        planned_vs_applied=dict(actions.planned_vs_applied),
    )


def _with_mode_alerts(actions: Actions, mode: LiveMode, decision, *, shadow: bool = False) -> Actions:
    """Adds the `live_mode` (and, when tripped, `watchdog`) alert rows to this tick's actions."""
    extra: list[tuple[str, str]] = [(LIVE_MODE_ALERT, mode.value)]
    if shadow:
        extra.append((SHADOW_ALERT, "what Lumen would have done -- not what the plant did"))
    if decision.watchdog_tripped:
        extra.append((WATCHDOG_ALERT, decision.directive or "no_fresh_telemetry"))
    return Actions(
        forced_off_cells=actions.forced_off_cells,
        der_setpoints_kw=dict(actions.der_setpoints_kw),
        genset_on=dict(actions.genset_on),
        genset_level_kw=dict(actions.genset_level_kw),
        pv_curtailment_kw=dict(actions.pv_curtailment_kw),
        alerts=actions.alerts + tuple(extra),
        tier_exempt=actions.tier_exempt,
        islanding_mode=actions.islanding_mode,
        planned_vs_applied=dict(actions.planned_vs_applied),
    )


def _alert_rows(alerts: tuple[tuple[str, str], ...]) -> list[AlertRecord]:
    return [AlertRecord(kind=kind, detail=detail) for kind, detail in alerts]
