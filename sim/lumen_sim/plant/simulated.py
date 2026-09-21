"""`SimulatedPlant`: the simulator behind the plant port -- the parity anchor (docs/LIVE.md §4).

`Stepper.run` is a closed loop: it builds the state, calls `Controller.decide`, and applies the
result to its own physics. It cannot be stepped one tick at a time from outside, and `stepper.py`
is out of this worker's write scope. Rather than duplicate the tick order (which would guarantee
drift), this adapter **runs the real Stepper on a background thread and uses its controller
callback as the seam**: a rendezvous controller publishes each tick's `(SimState, ForecastWindow)`
to the runner and blocks until the runner hands back the actions the plant accepted.

That makes the parity claim structural rather than statistical -- a live session driven by
`SimulatedPlant` *is* a `Stepper.run`, with the same physics, the same tick order and the same
`TickRecord`s. `sim/tests/test_plant_parity.py` asserts it record-for-record.

The refactor that would remove the thread (`Stepper.step_once`) is listed in docs/LIVE.md §7.

The plant also has its own controller. In `shadow` and `advisory` modes nothing Lumen computes is
applied, so the simulator keeps running what the *plant* would do on its own -- a current-practice
baseline -- which is exactly the "Lumen would have ... vs what the plant did" comparison shadow
mode exists to produce.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.clock import TICK_MINUTES
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.state import Actions, ForecastWindow, SimState
from lumen_sim.plant.port import (
    ApplyReport,
    CommandClass,
    CommandResult,
    PlantCapabilities,
    PlantCommand,
    PlantSnapshot,
)
from lumen_sim.plant.twin import TwinPrior

logger = logging.getLogger(__name__)

__all__ = ["PlantExhausted", "SimulatedPlant", "merge_actions"]

#: How long `read_state` waits for the Stepper thread before deciding it is wedged.
READ_TIMEOUT_S = 120.0


class PlantExhausted(RuntimeError):
    """The simulated run finished; there are no more ticks to read."""


class _StopRun(BaseException):
    """Unwinds `Stepper.run` from inside its controller callback when the plant is closed."""


_STOP = object()
_DONE = object()


@dataclass(frozen=True)
class _TickHandoff:
    state: SimState
    forecast: ForecastWindow
    plant_actions: Actions


class _RendezvousController:
    """A `Controller` that asks the plant's owner what to do, instead of deciding itself."""

    def __init__(self, plant_controller: Controller, outbound: queue.Queue, inbound: queue.Queue):
        self._plant_controller = plant_controller
        self._outbound = outbound
        self._inbound = inbound

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        plant_actions = self._plant_controller.decide(state, forecast)
        self._outbound.put(_TickHandoff(state, forecast, plant_actions))
        answer = self._inbound.get()
        if answer is _STOP:
            raise _StopRun
        return answer


class SimulatedPlant:
    """The bundled simulator, behind `PlantPort`."""

    def __init__(
        self,
        twin: TwinPrior,
        plant_controller: Controller,
        *,
        n_ticks: int,
        accepts_der: bool = False,
        plant_id: str = "simulated",
    ) -> None:
        self.twin = twin
        self.n_ticks = n_ticks
        self._accepts_der = accepts_der
        self._plant_id = plant_id
        self._outbound: queue.Queue = queue.Queue()
        self._inbound: queue.Queue = queue.Queue()
        self._records: queue.Queue = queue.Queue()
        self._controller = _RendezvousController(plant_controller, self._outbound, self._inbound)
        self._current: _TickHandoff | None = None
        self._last_record: TickRecord | None = None
        self._error: BaseException | None = None
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, name="simulated-plant", daemon=True)
        self._thread.start()

    # --- the Stepper thread ----------------------------------------------------------------------

    def _run(self) -> None:
        try:
            self.twin.stepper.run(self._controller, self.n_ticks, on_tick=self._records.put)
        except _StopRun:
            logger.debug("simulated plant %s stopped by close()", self._plant_id)
        except BaseException as exc:  # noqa: BLE001 -- surfaced to the caller via read_state
            logger.exception("simulated plant %s failed", self._plant_id)
            self._error = exc
        finally:
            # Both queues get the sentinel: a caller blocked in `read_state` *or* in `apply`
            # (waiting for this tick's record) must be released, not left to time out.
            self._outbound.put(_DONE)
            self._records.put(_DONE)

    # --- PlantPort ---------------------------------------------------------------------------------

    def capabilities(self) -> PlantCapabilities:
        accepts = {CommandClass.advisory}
        if self._accepts_der:
            accepts.add(CommandClass.der_setpoint)
        return PlantCapabilities(
            plant_id=self._plant_id,
            description="Bundled Lumen simulator driven through the plant port "
            "(same physics and tick order as a batch run).",
            accepts=frozenset(accepts),
            commandable_asset_ids=self.twin.asset_ids(),
            tick_seconds=TICK_MINUTES * 60.0,
            read_only=not self._accepts_der,
        )

    def read_state(self, now: datetime) -> PlantSnapshot:
        """Blocks until the Stepper reaches its next controller callback.

        Every field is `good` by construction: a simulator has no missing telemetry, which is what
        makes it the right thing to measure the estimator's degraded paths against.
        """
        handoff = self._outbound.get(timeout=READ_TIMEOUT_S)
        if handoff is _DONE:
            if self._error is not None:
                raise PlantExhausted(f"simulated run failed: {self._error}") from self._error
            raise PlantExhausted(f"simulated run of {self.n_ticks} ticks is complete")
        self._current = handoff
        return PlantSnapshot(
            state=handoff.state,
            taken_at=now,
            quality=(),
            degraded_cell_ids=frozenset(),
            newest_telemetry_at=now,
        )

    def forecast(self, now: datetime, horizon_ticks: int) -> ForecastWindow:
        """The Stepper's own forecast for this tick -- already built, already handed over."""
        if self._current is None:
            raise PlantExhausted("call read_state before forecast")
        return self._current.forecast

    def apply(self, actions: Actions, *, commands: Sequence[PlantCommand]) -> ApplyReport:
        """Releases the Stepper for this tick with whatever the plant accepted.

        The plant's own controller keeps the wheel unless `accepts_der` is on *and* an approved
        DER setpoint arrives -- the mode ladder decides that upstream, in the safety gate.
        """
        if self._current is None:
            raise PlantExhausted("call read_state before apply")
        accepted = (
            merge_actions(self._current.plant_actions, actions) if self._accepts_der
            else self._current.plant_actions
        )
        results = tuple(self._result(command, accepted) for command in commands)
        self._inbound.put(accepted)
        record = self._records.get(timeout=READ_TIMEOUT_S)
        if record is _DONE:
            raise PlantExhausted("the simulated run ended before this tick was recorded")
        self._last_record = record
        return ApplyReport(results=results, accepted=accepted)

    def last_tick_record(self) -> TickRecord | None:
        """The `TickRecord` the Stepper itself built for the tick just applied."""
        return self._last_record

    def close(self) -> None:
        """Idempotent, and safe to call from another thread while a tick is in flight: the
        sentinel unwinds `Stepper.run` from inside its controller callback, and the thread's own
        `finally` releases anyone waiting on either queue."""
        if self._closed.is_set():
            return
        self._closed.set()
        self._inbound.put(_STOP)
        self._thread.join(timeout=5.0)
        if self._thread.is_alive():
            logger.warning("simulated plant %s did not stop within 5s", self._plant_id)

    # --- helpers -------------------------------------------------------------------------------------

    def _result(self, command: PlantCommand, accepted: Actions) -> CommandResult:
        if command.command_class is CommandClass.advisory:
            return CommandResult(
                command.command_id, command.command_class, command.asset_id, "advisory_only",
                "recorded against the simulated operator queue", self._plant_id, command.issued_at,
                dict(command.payload),
            )
        applied = accepted.der_setpoints_kw.get(command.asset_id)
        if applied is None and command.asset_id not in accepted.genset_on:
            return CommandResult(
                command.command_id, command.command_class, command.asset_id, "rejected",
                "plant is not accepting DER setpoints in this mode", self._plant_id,
                command.issued_at, dict(command.payload),
            )
        return CommandResult(
            command.command_id, command.command_class, command.asset_id, "acknowledged", None,
            self._plant_id, command.issued_at, dict(command.payload),
        )

    def tick_time(self, tick: int) -> datetime:
        return self.twin.start + timedelta(minutes=TICK_MINUTES * tick)


def merge_actions(plant: Actions, approved: Actions) -> Actions:
    """The plant's own decision, with Lumen's approved DER commands laid over it.

    Returns `plant` unchanged when nothing was approved -- so shadow and advisory sessions are
    bit-identical to the plant running alone, which is what makes the shadow comparison fair.
    `forced_off_cells`, `tier_exempt` and `islanding_mode` are never taken from Lumen: they are
    switching decisions, and Lumen does not make those.
    """
    if not approved.der_setpoints_kw and not approved.genset_on:
        return plant
    return Actions(
        forced_off_cells=plant.forced_off_cells,
        der_setpoints_kw={**plant.der_setpoints_kw, **approved.der_setpoints_kw},
        genset_on={**plant.genset_on, **approved.genset_on},
        genset_level_kw={**plant.genset_level_kw, **approved.genset_level_kw},
        pv_curtailment_kw=dict(plant.pv_curtailment_kw),
        alerts=plant.alerts + approved.alerts,
        tier_exempt=plant.tier_exempt,
        islanding_mode=plant.islanding_mode,
        planned_vs_applied=dict(plant.planned_vs_applied),
    )
