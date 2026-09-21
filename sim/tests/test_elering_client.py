"""Elering client: parses recorded fixtures, never touches the network (docs/briefs/S4-lumen-api.md)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lumen_sim.data import elering as elering_module
from lumen_sim.data.elering import EleringSnapshot, EleringSnapshotError, fetch, parse_elering_response

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "elering_raw.json").read_text())


def test_parses_latest_real_row_and_matching_price():
    fetched_at = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
    snapshot = parse_elering_response(FIXTURE["system"], FIXTURE["price"], fetched_at)

    assert snapshot.frequency_hz == pytest.approx(49.94)
    assert snapshot.production_mw == pytest.approx(463.39)
    assert snapshot.consumption_mw == pytest.approx(691.43)
    assert snapshot.balance_mw == pytest.approx(-228.09)
    assert snapshot.nps_price_eur_per_mwh == pytest.approx(88.78)
    assert snapshot.fetched_at == fetched_at


def test_missing_price_area_yields_none_price():
    price_raw = {"data": {"fi": FIXTURE["price"]["data"]["fi"]}}
    snapshot = parse_elering_response(FIXTURE["system"], price_raw, datetime.now(UTC))
    assert snapshot.nps_price_eur_per_mwh is None


def test_fetch_loads_offline_snapshot_by_default(tmp_path):
    snapshot_path = tmp_path / "elering_snapshot.json"
    original = parse_elering_response(FIXTURE["system"], FIXTURE["price"], datetime.now(UTC))
    snapshot_path.write_text(original.model_dump_json())

    loaded = fetch(path=snapshot_path)

    assert isinstance(loaded, EleringSnapshot)
    assert loaded.frequency_hz == original.frequency_hz
    assert loaded.nps_price_eur_per_mwh == original.nps_price_eur_per_mwh


def test_fetch_raises_typed_error_when_snapshot_missing(tmp_path):
    missing_path = tmp_path / "does_not_exist.json"
    with pytest.raises(EleringSnapshotError):
        fetch(path=missing_path)


def test_live_fetch_never_overwrites_the_committed_snapshot(monkeypatch, tmp_path):
    # S8 bug fix (Opus review HIGH #3): `live=True` must write only to the runtime path -- the
    # committed snapshot is a demo fallback that must survive a live fetch untouched.
    committed_path = tmp_path / "elering_snapshot.json"
    runtime_path = tmp_path / "runtime" / "elering_snapshot.json"
    committed = parse_elering_response(FIXTURE["system"], FIXTURE["price"], datetime.now(UTC))
    committed_path.write_text(committed.model_dump_json())
    monkeypatch.setattr(elering_module, "SNAPSHOT_PATH", committed_path)
    monkeypatch.setattr(elering_module, "RUNTIME_SNAPSHOT_PATH", runtime_path)

    live_fetched_at = datetime(2030, 1, 1, tzinfo=UTC)
    live_snapshot = committed.model_copy(update={"fetched_at": live_fetched_at})
    monkeypatch.setattr(elering_module, "_fetch_live", lambda window_hours: live_snapshot)

    result = fetch(live=True)

    assert result.fetched_at == live_fetched_at
    assert json.loads(committed_path.read_text())["fetched_at"] != live_fetched_at.isoformat()
    assert runtime_path.exists()

    # A subsequent offline fetch must prefer the fresher runtime snapshot over the committed one.
    reloaded = fetch(live=False)
    assert reloaded.fetched_at == live_fetched_at


def test_fetch_falls_back_to_committed_when_no_runtime_snapshot_exists(monkeypatch, tmp_path):
    committed_path = tmp_path / "elering_snapshot.json"
    runtime_path = tmp_path / "runtime" / "elering_snapshot.json"  # never written
    committed = parse_elering_response(FIXTURE["system"], FIXTURE["price"], datetime.now(UTC))
    committed_path.write_text(committed.model_dump_json())
    monkeypatch.setattr(elering_module, "SNAPSHOT_PATH", committed_path)
    monkeypatch.setattr(elering_module, "RUNTIME_SNAPSHOT_PATH", runtime_path)

    loaded = fetch(live=False)
    assert loaded.frequency_hz == committed.frequency_hz
