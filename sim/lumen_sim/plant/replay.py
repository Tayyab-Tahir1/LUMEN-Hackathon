"""`ReplayPlant`: a city's historical export, played back through the port (docs/LIVE.md §4).

This is stage 0 of the adoption ladder and the cheapest thing a city can do: hand over last
winter's SCADA or CSMS export as CSV or JSONL, and watch Lumen run against it with no connection
to anything. Read-only by construction -- a recording cannot acknowledge a command, so the plant
declares `advisory` alone and `PlantCapabilities` enforces that nothing else can be added.

The recording is re-stamped onto the session's own clock (`plant/telemetry.shift_timestamps`), so
a two-year-old export plays as if it were happening now and the estimator's freshness arithmetic
works unchanged. The original timestamps stay visible in the quality table's `ts` column.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from lumen_sim.engine.clock import TICK_MINUTES
from lumen_sim.plant.drivers import read_telemetry_file
from lumen_sim.plant.estimator import StateEstimator
from lumen_sim.plant.gateway import EstimatingPlant
from lumen_sim.plant.port import CommandClass, PlantSnapshot
from lumen_sim.plant.sinks import AdvisorySink, CommandSink
from lumen_sim.plant.telemetry import TelemetryPoint, shift_timestamps

__all__ = ["ReplayPlant", "ReplayWindow"]


@dataclass(frozen=True)
class ReplayWindow:
    """The span a recording covers, and how it was mapped onto the session clock."""

    first_recorded_at: datetime
    last_recorded_at: datetime
    shift_seconds: float
    points: int

    @property
    def span_hours(self) -> float:
        return (self.last_recorded_at - self.first_recorded_at).total_seconds() / 3600.0

    @property
    def ticks(self) -> int:
        return max(1, int(self.span_hours * 60 / TICK_MINUTES))


class ReplayPlant(EstimatingPlant):
    """Replays a recorded telemetry export at its own native timestamps."""

    def __init__(
        self,
        estimator: StateEstimator,
        path: Path | str,
        *,
        session_start: datetime,
        sinks: Sequence[CommandSink] = (),
        plant_id: str = "replay",
    ) -> None:
        points = sorted(read_telemetry_file(path), key=lambda p: p.ts)
        if not points:
            raise ValueError(f"telemetry export {path} contains no points")
        shift = (session_start - points[0].ts).total_seconds()
        self._points: list[TelemetryPoint] = list(shift_timestamps(points, by_seconds=shift))
        self.window = ReplayWindow(
            first_recorded_at=points[0].ts,
            last_recorded_at=points[-1].ts,
            shift_seconds=shift,
            points=len(points),
        )
        self.path = Path(path)
        super().__init__(
            estimator,
            plant_id=plant_id,
            description=f"Recorded telemetry replay of {self.path.name} "
            f"({self.window.points} points over {self.window.span_hours:.1f} h).",
            accepts=frozenset({CommandClass.advisory}),
            sinks=sinks or (AdvisorySink(),),
            read_only=True,
        )
        self._next = 0

    def read_state(self, now: datetime) -> PlantSnapshot:
        """Feeds everything the recording had produced by `now`, then estimates.

        A point whose replay timestamp is still in the future stays in the recording -- which is
        what makes a dropout in the export show up as a dropout here, rather than being smoothed
        away by loading the whole file up front.
        """
        self._feed_due(now)
        return super().read_state(now)

    def prime(self, now: datetime) -> int:
        """Loads every point at or before `now` without advancing a tick -- how a session starts
        with a warm buffer instead of a first tick full of `missing`."""
        return self._feed_due(now)

    def _feed_due(self, now: datetime) -> int:
        """Feeds every not-yet-played point whose replay timestamp has arrived. The recording is
        sorted, so this walks forward once across the whole session."""
        start = self._next
        while self._next < len(self._points) and self._points[self._next].ts <= now:
            self._next += 1
        due = self._points[start : self._next]
        if not due:
            return 0
        return self.buffer.ingest(due, received_at=now, known_tags=self.estimator.known_tags)

    @property
    def remaining_points(self) -> int:
        return len(self._points) - self._next


def replay_plant_for(
    estimator: StateEstimator, path: Path | str, *, session_start: datetime
) -> ReplayPlant:
    """Convenience constructor with the default advisory sink."""
    return ReplayPlant(estimator, path, session_start=session_start, sinks=(AdvisorySink(),))
