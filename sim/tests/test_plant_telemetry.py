"""Telemetry buffer freshness rules and the file/push drivers (docs/LIVE.md §1)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from lumen_sim.plant.drivers import (
    PROTOCOL_ADAPTERS,
    FileDriver,
    HttpPushDriver,
    NotInstalledDriver,
    adapters_table,
    buffer_sink,
    driver_for,
    parse_telemetry_frame,
    parse_timestamp,
    read_telemetry_file,
)
from lumen_sim.plant.telemetry import (
    MAX_BATCH_POINTS,
    TelemetryBuffer,
    TelemetryPoint,
    TelemetryRejected,
    shift_timestamps,
)

T0 = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)


def point(tag: str, value=1.0, *, at: datetime = T0, quality: str = "good") -> TelemetryPoint:
    return TelemetryPoint(tag=tag, value=value, ts=at, quality=quality)


# --- buffer ----------------------------------------------------------------------------------


def test_last_value_wins_per_tag():
    buffer = TelemetryBuffer()
    buffer.ingest([point("A", 1.0), point("A", 2.0, at=T0 + timedelta(seconds=30))], received_at=T0)

    assert buffer.get("A").point.value == 2.0
    assert buffer.get("A").updates == 2
    assert len(buffer) == 1


def test_an_out_of_order_point_never_moves_a_tag_backwards():
    buffer = TelemetryBuffer()
    buffer.ingest([point("A", 2.0, at=T0 + timedelta(seconds=30))], received_at=T0)
    buffer.ingest([point("A", 1.0, at=T0)], received_at=T0)

    assert buffer.get("A").point.value == 2.0


def test_age_is_measured_from_the_readings_own_timestamp_not_arrival():
    """The frozen-feed fault: packets keep arriving, the value inside never moves on."""
    buffer = TelemetryBuffer()
    buffer.ingest([point("A", 1.0, at=T0)], received_at=T0 + timedelta(minutes=30))

    assert buffer.get("A").age_s(T0 + timedelta(minutes=30)) == pytest.approx(1800.0)


def test_unmapped_tags_are_dropped_when_known_tags_are_given():
    buffer = TelemetryBuffer()
    kept = buffer.ingest([point("A"), point("NOISE")], received_at=T0, known_tags=frozenset({"A"}))

    assert kept == 1
    assert buffer.stats()["points_dropped_unmapped"] == 1


def test_oversized_batch_is_rejected():
    buffer = TelemetryBuffer()
    with pytest.raises(TelemetryRejected, match="exceeds"):
        buffer.ingest([point(f"T{i}") for i in range(MAX_BATCH_POINTS + 1)], received_at=T0)


def test_tag_ceiling_is_enforced():
    buffer = TelemetryBuffer(max_tags=2)
    buffer.ingest([point("A"), point("B")], received_at=T0)
    with pytest.raises(TelemetryRejected, match="ceiling"):
        buffer.ingest([point("C")], received_at=T0)


def test_newest_ts_and_snapshot_isolation():
    buffer = TelemetryBuffer()
    buffer.ingest([point("A"), point("B", at=T0 + timedelta(minutes=5))], received_at=T0)
    snapshot = buffer.snapshot()
    buffer.ingest([point("C")], received_at=T0)

    assert buffer.newest_ts() == T0 + timedelta(minutes=5)
    assert set(snapshot) == {"A", "B"}  # the snapshot did not grow under the reader


def test_source_quality_flag_is_carried_through():
    assert point("A", quality="BAD").source_says_bad
    assert not point("A", quality="good").source_says_bad


def test_shift_timestamps_replays_an_old_export_onto_another_clock():
    shifted = list(shift_timestamps([point("A")], by_seconds=3600))
    assert shifted[0].ts == T0 + timedelta(hours=1)


# --- drivers ---------------------------------------------------------------------------------


def test_http_push_driver_forwards_to_the_buffer():
    buffer = TelemetryBuffer()
    driver = HttpPushDriver()
    assert driver.feed([point("A")]) == 0  # not started -> nothing forwarded

    driver.start(buffer_sink(buffer))
    assert driver.feed([point("A")]) == 1
    assert len(buffer) == 1

    driver.stop()
    assert driver.feed([point("A")]) == 0


def test_file_driver_replays_a_jsonl_export(tmp_path):
    path = tmp_path / "export.jsonl"
    path.write_text(
        "\n".join(
            json.dumps({"tag": "A", "value": i, "ts": (T0 + timedelta(minutes=i)).isoformat()})
            for i in range(3)
        )
    )
    buffer = TelemetryBuffer()
    FileDriver(path).start(buffer_sink(buffer))

    assert buffer.get("A").point.value == 2
    assert buffer.get("A").updates == 3


def test_file_driver_replays_a_csv_export(tmp_path):
    path = tmp_path / "export.csv"
    path.write_text(f"tag,value,ts,quality\nA,17.5,{T0.isoformat()},good\n")
    points = read_telemetry_file(path)

    assert points[0].tag == "A"
    assert points[0].value == "17.5"  # raw: the point map does the conversion, not the reader
    assert points[0].ts == T0


def test_unsupported_export_extension_is_rejected(tmp_path):
    path = tmp_path / "export.xlsx"
    path.write_text("")
    with pytest.raises(ValueError, match="unsupported telemetry export"):
        read_telemetry_file(path)


@pytest.mark.parametrize(
    "raw", [T0, T0.isoformat(), T0.isoformat().replace("+00:00", "Z"), T0.timestamp()]
)
def test_timestamp_parsing_accepts_iso_and_epoch(raw):
    assert parse_timestamp(raw) == T0


def test_naive_timestamps_are_read_as_utc():
    assert parse_timestamp("2026-01-15T06:00:00") == T0


def test_websocket_frame_parsing_accepts_both_shapes():
    row = {"tag": "A", "value": 1, "ts": T0.isoformat()}
    assert len(parse_telemetry_frame(json.dumps({"points": [row]}))) == 1
    assert len(parse_telemetry_frame(json.dumps([row, row]))) == 2


# --- the adapter table -------------------------------------------------------------------------


def test_every_adapter_declares_an_effort_and_a_mapping():
    for adapter in PROTOCOL_ADAPTERS:
        assert adapter.mapping
        assert adapter.notes
        assert adapter.effort_days >= 0
        assert (adapter.effort_days == 0) == adapter.installed


def test_uninstalled_protocol_fails_loudly_with_the_fix():
    driver = driver_for("OPC UA")
    assert isinstance(driver, NotInstalledDriver)
    with pytest.raises(NotImplementedError, match="asyncua"):
        driver.start(lambda points: None)


def test_shipped_protocols_return_their_driver_class():
    assert driver_for("file") is FileDriver
    assert driver_for("http") is HttpPushDriver


def test_unknown_protocol_is_a_key_error():
    with pytest.raises(KeyError, match="unknown protocol"):
        driver_for("carrier pigeon")


def test_adapters_table_is_json_safe():
    assert json.loads(json.dumps(adapters_table()))
