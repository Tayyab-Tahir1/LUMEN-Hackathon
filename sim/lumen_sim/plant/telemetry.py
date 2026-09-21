"""Telemetry ingestion: raw tagged readings in, a last-value cache the estimator reads (docs/LIVE.md).

Nothing here knows what a tag *means* -- that is the point map's job. This layer only answers
"what is the newest value for tag X, and how old is it", which is the one question freshness,
staleness and the watchdog all reduce to.

The buffer is last-value-wins per tag, bounded by tag count, and safe to write from a driver
thread or an HTTP request handler while the runner thread reads it.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

__all__ = ["BufferedValue", "TelemetryBuffer", "TelemetryPoint", "TelemetryRejected"]

#: Ceiling on distinct tags held in one buffer -- a misconfigured feed must not exhaust memory.
MAX_TAGS = 20_000
#: Ceiling on points accepted in one ingest call (the API enforces a byte cap separately).
MAX_BATCH_POINTS = 5_000


class TelemetryRejected(ValueError):
    """A batch the buffer refuses: too large, or it would blow the tag ceiling."""


@dataclass(frozen=True)
class TelemetryPoint:
    """One raw reading, exactly as the plant sent it -- unscaled, in the plant's own unit.

    `quality` is what the *source* claims (an IEC 61850 / OPC UA quality flag, passed through);
    the estimator decides the model-side `Quality` from that plus the point's age.
    """

    tag: str
    value: float | bool | str
    ts: datetime
    quality: str = "good"

    @property
    def source_says_bad(self) -> bool:
        return self.quality.strip().lower() not in ("good", "ok", "valid", "")


@dataclass(frozen=True)
class BufferedValue:
    """The newest reading for one tag, plus when the buffer saw it."""

    point: TelemetryPoint
    received_at: datetime
    updates: int = 1

    def age_s(self, now: datetime) -> float:
        """Age by the reading's *own* timestamp -- a feed that keeps re-sending a frozen value is
        stale even though packets are still arriving. That is the frozen-feed fault the SCADA
        emulator scripts, and it is the one a naive "did we receive anything" check misses."""
        return max(0.0, (now - self.point.ts).total_seconds())


class TelemetryBuffer:
    """Thread-safe last-value cache, keyed by tag."""

    def __init__(self, *, max_tags: int = MAX_TAGS) -> None:
        self._max_tags = max_tags
        self._values: dict[str, BufferedValue] = {}
        self._lock = threading.Lock()
        self._ingested = 0
        self._rejected_unknown = 0

    def ingest(
        self,
        points: Sequence[TelemetryPoint],
        *,
        received_at: datetime,
        known_tags: frozenset[str] | None = None,
    ) -> int:
        """Stores the newest reading per tag. Returns how many points were kept.

        `known_tags` (the point map's tags) drops unmapped tags at the door rather than letting a
        chatty historian fill the buffer with signals nothing consumes; `None` keeps everything.
        An out-of-order point older than the one already held is ignored, so a replayed or
        duplicated packet can never move a tag backwards in time.
        """
        if len(points) > MAX_BATCH_POINTS:
            raise TelemetryRejected(f"batch of {len(points)} points exceeds the {MAX_BATCH_POINTS} cap")
        kept = 0
        with self._lock:
            for point in points:
                if known_tags is not None and point.tag not in known_tags:
                    self._rejected_unknown += 1
                    continue
                existing = self._values.get(point.tag)
                if existing is not None and point.ts < existing.point.ts:
                    continue
                if existing is None and len(self._values) >= self._max_tags:
                    raise TelemetryRejected(
                        f"tag {point.tag!r} would exceed the {self._max_tags}-tag ceiling"
                    )
                updates = 1 if existing is None else existing.updates + 1
                self._values[point.tag] = BufferedValue(point, received_at, updates)
                kept += 1
            self._ingested += kept
        return kept

    def get(self, tag: str) -> BufferedValue | None:
        with self._lock:
            return self._values.get(tag)

    def snapshot(self) -> dict[str, BufferedValue]:
        """A consistent copy for one estimation pass -- the runner must not see a half-written tick."""
        with self._lock:
            return dict(self._values)

    def newest_ts(self) -> datetime | None:
        """The freshest reading timestamp across all tags -- what the watchdog checks."""
        with self._lock:
            if not self._values:
                return None
            return max(v.point.ts for v in self._values.values())

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "tags": len(self._values),
                "points_ingested": self._ingested,
                "points_dropped_unmapped": self._rejected_unknown,
            }

    def clear(self) -> None:
        with self._lock:
            self._values.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._values)


def shift_timestamps(
    points: Iterable[TelemetryPoint], *, by_seconds: float
) -> Iterator[TelemetryPoint]:
    """Re-stamps a recorded batch onto another clock -- how `ReplayPlant` plays a two-year-old
    export "now" without pretending the recording is live."""
    delta = timedelta(seconds=by_seconds)
    for point in points:
        yield replace(point, ts=point.ts + delta)
