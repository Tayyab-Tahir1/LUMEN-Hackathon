"""Telemetry drivers: how raw points get from a real system into a `TelemetryBuffer`.

One protocol, three working implementations, and honest stubs for the four industrial protocols
whose client libraries are **not installed in this environment** (docs/LIVE.md §3). The stubs are
not placeholders for missing design -- the mapping from each protocol to `TelemetryPoint` is
decided and documented in `PROTOCOL_ADAPTERS`; what is missing is a dependency and a day of
integration testing against a real device, which is exactly the sort of thing a pilot pays for.

    driver = FileDriver(Path("export.jsonl"))
    driver.start(buffer_sink(buffer))
    ...
    driver.stop()
"""

from __future__ import annotations

import csv
import json
import logging
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from lumen_sim.plant.telemetry import TelemetryBuffer, TelemetryPoint

logger = logging.getLogger(__name__)

__all__ = [
    "PROTOCOL_ADAPTERS",
    "FileDriver",
    "HttpPushDriver",
    "ProtocolAdapter",
    "TelemetryDriver",
    "TelemetrySink",
    "WebSocketDriver",
    "buffer_sink",
    "driver_for",
    "read_telemetry_file",
]

#: What a driver hands its points to.
TelemetrySink = Callable[[Sequence[TelemetryPoint]], None]


class TelemetryDriver(Protocol):
    """A source of raw telemetry. `start` is non-blocking; `stop` must be idempotent."""

    name: str

    def start(self, sink: TelemetrySink) -> None: ...

    def stop(self) -> None: ...


def buffer_sink(buffer: TelemetryBuffer, *, known_tags: frozenset[str] | None = None) -> TelemetrySink:
    """The usual sink: drop everything straight into a buffer, stamped with arrival time."""

    def sink(points: Sequence[TelemetryPoint]) -> None:
        buffer.ingest(points, received_at=datetime.now(UTC), known_tags=known_tags)

    return sink


class HttpPushDriver:
    """Passive: the plant pushes to `POST /plant/telemetry` and the route calls `feed`.

    There is nothing to poll, so `start` only remembers the sink. This is the driver a pilot
    starts with -- a five-line script on the city's side, no inbound firewall rule, no library.
    """

    name = "http_push"

    def __init__(self) -> None:
        self._sink: TelemetrySink | None = None

    def start(self, sink: TelemetrySink) -> None:
        self._sink = sink

    def stop(self) -> None:
        self._sink = None

    def feed(self, points: Sequence[TelemetryPoint]) -> int:
        """Called by the API route. Returns how many points were forwarded."""
        if self._sink is None:
            return 0
        self._sink(points)
        return len(points)


class FileDriver:
    """Replays a recorded export (CSV or JSONL) into the sink.

    `realtime=False` (the default) pushes everything at once, which is what a test or a
    fast-forward replay wants. `realtime=True` sleeps between batches so the recording plays at
    its own native pace, optionally divided by `speed`.
    """

    name = "file"

    def __init__(
        self, path: Path | str, *, realtime: bool = False, speed: float = 1.0, batch_seconds: float = 60.0
    ) -> None:
        self.path = Path(path)
        self.realtime = realtime
        self.speed = max(1e-3, speed)
        self.batch_seconds = batch_seconds
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self, sink: TelemetrySink) -> None:
        if not self.realtime:
            for batch in self._batches():
                sink(batch)
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._replay, args=(sink,), daemon=True)
        self._thread.start()

    def _replay(self, sink: TelemetrySink) -> None:
        previous: datetime | None = None
        for batch in self._batches():
            if self._stop.is_set():
                return
            head = batch[0].ts
            if previous is not None:
                gap = (head - previous).total_seconds() / self.speed
                if gap > 0 and self._stop.wait(timeout=gap):
                    return
            previous = head
            sink(batch)

    def _batches(self) -> Iterator[list[TelemetryPoint]]:
        """Points grouped into `batch_seconds`-wide buckets, in timestamp order."""
        points = sorted(read_telemetry_file(self.path), key=lambda p: p.ts)
        bucket: list[TelemetryPoint] = []
        for point in points:
            if bucket and (point.ts - bucket[0].ts).total_seconds() >= self.batch_seconds:
                yield bucket
                bucket = []
            bucket.append(point)
        if bucket:
            yield bucket

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


class WebSocketDriver:
    """Subscribes to a WebSocket that streams JSON telemetry frames.

    Frame shape is the same one `POST /plant/telemetry` accepts:
    `{"points": [{"tag": ..., "value": ..., "ts": ..., "quality": ...}, ...]}`, or a bare list.
    Uses `websockets` (installed). Runs its own event loop on a background thread so the rest of
    the system stays synchronous.
    """

    name = "websocket"

    def __init__(self, url: str, *, token: str | None = None, reconnect_s: float = 5.0) -> None:
        self.url = url
        self.token = token
        self.reconnect_s = reconnect_s
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self, sink: TelemetrySink) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(sink,), daemon=True)
        self._thread.start()

    def _run(self, sink: TelemetrySink) -> None:
        import asyncio

        asyncio.run(self._consume(sink))

    async def _consume(self, sink: TelemetrySink) -> None:
        import asyncio

        import websockets

        headers = {"X-Lumen-Plant-Token": self.token} if self.token else None
        while not self._stop.is_set():
            try:
                async with websockets.connect(self.url, additional_headers=headers) as socket:
                    async for frame in socket:
                        if self._stop.is_set():
                            return
                        sink(parse_telemetry_frame(frame))
            except Exception:  # noqa: BLE001 -- a dropped feed must retry, not kill the session
                logger.warning("telemetry websocket %s dropped; retrying", self.url, exc_info=True)
                await asyncio.sleep(self.reconnect_s)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


# --- parsing --------------------------------------------------------------------------------


def parse_telemetry_frame(frame: str | bytes) -> list[TelemetryPoint]:
    payload = json.loads(frame)
    rows = payload.get("points", []) if isinstance(payload, dict) else payload
    return [point_from_row(row) for row in rows]


def point_from_row(row: dict) -> TelemetryPoint:
    return TelemetryPoint(
        tag=str(row["tag"]),
        value=row["value"],
        ts=parse_timestamp(row["ts"]),
        quality=str(row.get("quality", "good")),
    )


def parse_timestamp(raw: object) -> datetime:
    """ISO-8601 (with or without a zone) or an epoch-seconds number. Naive input is read as UTC."""
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    if isinstance(raw, int | float):
        return datetime.fromtimestamp(float(raw), tz=UTC)
    parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def read_telemetry_file(path: Path | str) -> list[TelemetryPoint]:
    """Reads a `.jsonl` (one JSON object per line) or `.csv` (`tag,value,ts[,quality]`) export."""
    path = Path(path)
    if path.suffix.lower() in (".jsonl", ".ndjson"):
        return [
            point_from_row(json.loads(line))
            for line in path.read_text().splitlines()
            if line.strip()
        ]
    if path.suffix.lower() == ".csv":
        with path.open(newline="") as handle:
            return [point_from_row(row) for row in csv.DictReader(handle)]
    raise ValueError(f"unsupported telemetry export {path.name!r}; expected .jsonl or .csv")


# --- protocol adapters not implemented here ---------------------------------------------------


@dataclass(frozen=True)
class ProtocolAdapter:
    """One industrial protocol, and exactly what it would take to add it (docs/LIVE.md §3)."""

    protocol: str
    library: str
    installed: bool
    config_keys: tuple[str, ...]
    mapping: str
    effort_days: float
    notes: str


PROTOCOL_ADAPTERS: tuple[ProtocolAdapter, ...] = (
    ProtocolAdapter(
        protocol="HTTP push",
        library="(none -- stdlib + fastapi)",
        installed=True,
        config_keys=("url", "LUMEN_PLANT_TOKEN"),
        mapping="POST /plant/telemetry with {tag, value, ts, quality}",
        effort_days=0.0,
        notes="Shipped. The city writes a small pusher against its own historian; no inbound "
        "firewall rule on the city side, no library, works through a proxy.",
    ),
    ProtocolAdapter(
        protocol="WebSocket",
        library="websockets",
        installed=True,
        config_keys=("url", "token"),
        mapping="one JSON frame per batch, same row shape as the HTTP push",
        effort_days=0.0,
        notes="Shipped (`WebSocketDriver`). Use when the city already has a streaming gateway.",
    ),
    ProtocolAdapter(
        protocol="File / historian export",
        library="(none -- stdlib csv/json)",
        installed=True,
        config_keys=("path", "realtime", "speed"),
        mapping=".csv `tag,value,ts,quality` or .jsonl",
        effort_days=0.0,
        notes="Shipped (`FileDriver`). This is stage 0: a city can replay last winter's export "
        "with no connection to anything.",
    ),
    ProtocolAdapter(
        protocol="MQTT (Sparkplug B)",
        library="paho-mqtt",
        installed=False,
        config_keys=("broker_host", "broker_port", "topics", "tls_ca", "username", "password"),
        mapping="topic + metric name -> tag; Sparkplug NBIRTH/DBIRTH carries the tag list, so a "
        "point map can be pre-filled from the broker instead of written by hand",
        effort_days=1.5,
        notes="Most common in new municipal installations and charge-point backends. Lowest-risk "
        "of the four: pub/sub, no polling loop, no device addressing.",
    ),
    ProtocolAdapter(
        protocol="OPC UA",
        library="asyncua",
        installed=False,
        config_keys=("endpoint", "security_policy", "certificate", "private_key", "node_ids"),
        mapping="NodeId -> tag; subscribe with a monitored-item set, DataValue.SourceTimestamp "
        "becomes `TelemetryPoint.ts` and StatusCode becomes `quality`",
        effort_days=3.0,
        notes="The richest source: it already carries timestamps and quality codes, so the "
        "estimator's staleness logic gets real inputs rather than inferred ones. Certificate "
        "exchange with the city's server is the slow part, not the code.",
    ),
    ProtocolAdapter(
        protocol="IEC 60870-5-104",
        library="c104",
        installed=False,
        config_keys=("host", "port", "common_address", "ioa_map", "k", "w", "t1"),
        mapping="(common address, information object address) -> tag; M_SP_NA single points map "
        "to `cell.*.energised` and `feeder.*.status`, M_ME_NC measured values to demand/SoC",
        effort_days=4.0,
        notes="What an Estonian/Ukrainian DSO control centre actually speaks. Read-only "
        "monitor direction only -- Lumen has no control-direction ASDUs and never will, which "
        "is the cleanest possible statement of the no-switching guarantee to a DSO's security "
        "review. Needs a test set or a DSO test VPN, which is a pilot-scale ask.",
    ),
    ProtocolAdapter(
        protocol="Modbus TCP",
        library="pymodbus",
        installed=False,
        config_keys=("host", "port", "unit_id", "register_map", "word_order", "poll_interval_s"),
        mapping="register address + type -> tag; the point map's `scale`/`offset` already cover "
        "the usual fixed-point encodings",
        effort_days=2.0,
        notes="Genset controllers, tank gauges and building BMS. No timestamps and no quality in "
        "the protocol, so the poller stamps arrival time and the estimator's `max_age_s` is the "
        "only staleness signal -- set it to ~3x the poll interval.",
    ),
    ProtocolAdapter(
        protocol="OCPP 2.0.1 / 2.1 (chargers)",
        library="ocpp",
        installed=False,
        config_keys=("csms_url", "api_token", "charge_point_ids"),
        mapping="StatusNotification -> `charger.<id>.status`, TransactionEvent -> connected, "
        "MeterValues -> `ev_cluster.<id>.soc` after per-cell aggregation",
        effort_days=2.5,
        notes="Commands out, not just telemetry in: `sinks.OcppSink` already builds the "
        "SetChargingProfile payload from `data/chargers.py`. Most charge-point operators expose "
        "a REST API over their CSMS, which is usually less work than speaking OCPP directly.",
    ),
)


def adapters_table() -> list[dict[str, object]]:
    """JSON-safe rows for `GET /plant/adapters` and for docs/LIVE.md §3."""
    return [
        {
            "protocol": a.protocol,
            "library": a.library,
            "installed": a.installed,
            "config_keys": list(a.config_keys),
            "mapping": a.mapping,
            "effort_days": a.effort_days,
            "notes": a.notes,
        }
        for a in PROTOCOL_ADAPTERS
    ]


class NotInstalledDriver:
    """Stub for a protocol whose client library is not installed. Fails loudly, with the fix."""

    def __init__(self, adapter: ProtocolAdapter) -> None:
        self.adapter = adapter
        self.name = adapter.protocol

    def start(self, sink: TelemetrySink) -> None:
        raise NotImplementedError(
            f"{self.adapter.protocol} support needs `{self.adapter.library}`, which is not "
            f"installed. Config keys it would take: {', '.join(self.adapter.config_keys)}. "
            f"Estimated integration effort: {self.adapter.effort_days} days. "
            f"{self.adapter.notes}"
        )

    def stop(self) -> None:
        return None


_SHIPPED_DRIVERS = {
    "HTTP push": HttpPushDriver,
    "WebSocket": WebSocketDriver,
    "File / historian export": FileDriver,
}


def driver_for(protocol: str) -> type[TelemetryDriver] | NotInstalledDriver:
    """Look-up by protocol name: the driver class where one ships, a loud stub where one does not.

    The shipped drivers each need their own arguments (a path, a URL), so this returns the class
    to construct rather than an instance; an unimplemented protocol returns a `NotInstalledDriver`
    that names the library, the config keys and the effort the moment anything tries to start it.
    """
    for adapter in PROTOCOL_ADAPTERS:
        if not adapter.protocol.lower().startswith(protocol.lower()):
            continue
        if not adapter.installed:
            return NotInstalledDriver(adapter)
        shipped = _SHIPPED_DRIVERS.get(adapter.protocol)
        if shipped is not None:
            return shipped
        break
    raise KeyError(f"unknown protocol {protocol!r}; known: {[a.protocol for a in PROTOCOL_ADAPTERS]}")
