"""`GatewayPlant`: a live feed in, commands out through sinks (docs/LIVE.md §4).

This is the plant a pilot actually runs. Telemetry arrives by whatever route the city can offer --
`POST /plant/telemetry`, a WebSocket, a file being tailed -- lands in a `TelemetryBuffer`, and the
`StateEstimator` turns whatever is there plus the twin into a complete `SimState`. Commands leave
through `plant/sinks.py`, which is where the dry-run default lives.

`EstimatingPlant` is the shared half: everything except where telemetry comes from and what the
plant will accept. `ReplayPlant` (plant/replay.py) is the same machine pointed at a file.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime

from lumen_sim.engine.clock import TICK_MINUTES
from lumen_sim.engine.state import Actions, ForecastWindow
from lumen_sim.plant.drivers import TelemetryDriver, TelemetrySink, buffer_sink
from lumen_sim.plant.estimator import StateEstimator
from lumen_sim.plant.port import (
    REASON_NOT_CAPABLE,
    ApplyReport,
    CommandClass,
    CommandResult,
    PlantCapabilities,
    PlantCommand,
    PlantSnapshot,
)
from lumen_sim.plant.sinks import AdvisorySink, CommandSink
from lumen_sim.plant.telemetry import TelemetryBuffer, TelemetryPoint

logger = logging.getLogger(__name__)

__all__ = ["EstimatingPlant", "GatewayPlant"]


def _command_reach(sinks: Sequence[CommandSink], all_asset_ids: frozenset[str]) -> frozenset[str]:
    """Which DER assets this plant's sinks can actually reach.

    A live gateway wires an OCPP sink, which addresses EV clusters and nothing else, so a battery
    or genset setpoint has no delivery path and the safety gate should say so. A sink that answers
    `None` (a generic webhook, an operator queue) can reach anything, so the answer opens up to
    the whole fleet.
    """
    reach: set[str] = set()
    for sink in sinks:
        if CommandClass.der_setpoint not in sink.classes:
            continue
        addressable = sink.addressable_asset_ids()
        if addressable is None:
            return all_asset_ids
        reach |= addressable
    return frozenset(reach)


class EstimatingPlant:
    """A plant whose state comes from a telemetry buffer via the state estimator."""

    def __init__(
        self,
        estimator: StateEstimator,
        *,
        plant_id: str,
        description: str,
        accepts: frozenset[CommandClass] = frozenset({CommandClass.advisory}),
        sinks: Sequence[CommandSink] = (),
        buffer: TelemetryBuffer | None = None,
        tick_seconds: float = TICK_MINUTES * 60.0,
        read_only: bool = False,
        start_tick: int = 0,
    ) -> None:
        self.estimator = estimator
        self.buffer = buffer if buffer is not None else TelemetryBuffer()
        self.sinks: list[CommandSink] = list(sinks) or [AdvisorySink()]
        self._capabilities = PlantCapabilities(
            plant_id=plant_id,
            description=description,
            accepts=accepts,
            commandable_asset_ids=_command_reach(self.sinks, estimator.twin.asset_ids()),
            tick_seconds=tick_seconds,
            read_only=read_only,
        )
        self._tick = start_tick

    # --- PlantPort ---------------------------------------------------------------------------

    def capabilities(self) -> PlantCapabilities:
        return self._capabilities

    @property
    def tick(self) -> int:
        return self._tick

    def read_state(self, now: datetime) -> PlantSnapshot:
        return self.estimator.estimate(tick=self._tick, now=now, values=self.buffer.snapshot())

    def forecast(self, now: datetime, horizon_ticks: int) -> ForecastWindow:
        return self.estimator.forecast(self._tick, horizon_ticks)

    def apply(self, actions: Actions, *, commands: Sequence[PlantCommand]) -> ApplyReport:
        """Routes each command and reports **only what a sink actually took** as accepted.

        This distinction is the difference between a correct SoC trajectory and a fictional one:
        `LiveRunner` integrates `accepted` into the DER ledger, and `SafetyGate` uses it as the
        next tick's rate-limit baseline. A command the CSMS rejected must therefore not appear
        here, however cleanly the safety gate approved it.
        """
        results = tuple(self._route(command) for command in commands)
        self._tick += 1
        if CommandClass.der_setpoint not in self._capabilities.accepts:
            return ApplyReport(results=results, accepted=Actions())
        delivered = {
            result.asset_id
            for result in results
            if result.command_class is CommandClass.der_setpoint
            and result.status in ("sent", "acknowledged")
        }
        accepted = Actions(
            der_setpoints_kw={
                a: kw for a, kw in actions.der_setpoints_kw.items() if a in delivered
            },
            genset_on={a: on for a, on in actions.genset_on.items() if a in delivered},
            genset_level_kw={
                a: kw for a, kw in actions.genset_level_kw.items() if a in delivered
            },
            alerts=actions.alerts,
            islanding_mode=actions.islanding_mode,
        )
        return ApplyReport(results=results, accepted=accepted)

    def close(self) -> None:
        return None

    # --- telemetry in --------------------------------------------------------------------------

    def ingest(self, points: Sequence[TelemetryPoint], *, received_at: datetime) -> int:
        """Stores a batch, dropping tags the point map does not know."""
        return self.buffer.ingest(
            points, received_at=received_at, known_tags=self.estimator.known_tags
        )

    def sink_named(self, name: str) -> CommandSink | None:
        return next((sink for sink in self.sinks if sink.name == name), None)

    # --- commands out ---------------------------------------------------------------------------

    def _route(self, command: PlantCommand) -> CommandResult:
        if not self._capabilities.accepts_class(command.command_class):
            return CommandResult(
                command.command_id, command.command_class, command.asset_id, "rejected",
                REASON_NOT_CAPABLE, None, command.issued_at, dict(command.payload),
            )
        for sink in self.sinks:
            if command.command_class in sink.classes:
                return sink.send(command)
        return CommandResult(
            command.command_id, command.command_class, command.asset_id, "rejected",
            f"no sink accepts {command.command_class.value}", None, command.issued_at,
            dict(command.payload),
        )


class GatewayPlant(EstimatingPlant):
    """A live plant: pushed or streamed telemetry in, sinks out.

    `drivers` are started immediately and stopped by `close()`. The usual pilot configuration is
    no driver at all -- the city pushes to `POST /plant/telemetry` and the route calls `ingest`,
    which needs no inbound firewall rule on the city's side.
    """

    def __init__(
        self,
        estimator: StateEstimator,
        *,
        plant_id: str = "gateway",
        description: str = "Live telemetry gateway.",
        accepts: frozenset[CommandClass] = frozenset({CommandClass.advisory}),
        sinks: Sequence[CommandSink] = (),
        drivers: Sequence[TelemetryDriver] = (),
        tick_seconds: float = TICK_MINUTES * 60.0,
        start_tick: int = 0,
    ) -> None:
        super().__init__(
            estimator, plant_id=plant_id, description=description, accepts=accepts, sinks=sinks,
            tick_seconds=tick_seconds, read_only=accepts == frozenset({CommandClass.advisory}),
            start_tick=start_tick,
        )
        self.drivers = list(drivers)
        for driver in self.drivers:
            driver.start(self._sink())

    def _sink(self) -> TelemetrySink:
        return buffer_sink(self.buffer, known_tags=self.estimator.known_tags)

    def close(self) -> None:
        for driver in self.drivers:
            try:
                driver.stop()
            except Exception:  # noqa: BLE001 -- closing must not raise past the session teardown
                logger.warning("driver %s failed to stop", driver.name, exc_info=True)
        self.drivers.clear()
