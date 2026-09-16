"""S7: `ml.loader` finds artifacts and degrades to `None` without raising when absent, corrupt,
tampered (sha256 mismatch), or missing a manifest entry (S7 fix round 1, items 3-4, 6)."""

from __future__ import annotations

import json
import logging
import pickle
from pathlib import Path

import pytest

from lumen_sim.ml import loader


@pytest.fixture(autouse=True)
def _reset_cache():
    loader.clear_cache()
    yield
    loader.clear_cache()


def test_artifact_status_reports_all_four_models():
    status = loader.artifact_status()
    assert set(status) == {"demand", "pv", "ev_availability", "cyber"}


def test_load_demand_returns_none_for_missing_path(monkeypatch, tmp_path):
    monkeypatch.setattr(loader, "DEMAND_PATH", tmp_path / "missing.pkl")
    assert loader.load_demand() is None


def test_artifact_info_present_false_for_missing_path(tmp_path):
    info = loader._artifact_info("x", tmp_path / "nope.pkl")
    assert info.present is False
    assert info.size_bytes is None
    assert info.sha256_short is None


def test_clear_cache_does_not_raise():
    loader.clear_cache()


def _pickled(tmp_path: Path, name: str, obj: object) -> Path:
    path = tmp_path / name
    with open(path, "wb") as f:
        pickle.dump(obj, f)
    return path


def test_load_pickle_refuses_file_with_no_manifest_entry(monkeypatch, tmp_path):
    path = _pickled(tmp_path, "demand_lgbm.pkl", {"models": {}, "feature_cols": []})
    monkeypatch.setattr(loader, "DEMAND_PATH", path)
    monkeypatch.setattr(loader, "MANIFEST_PATH", tmp_path / "manifest.json")  # doesn't exist
    assert loader.load_demand() is None


def test_load_pickle_refuses_file_with_mismatched_digest(monkeypatch, tmp_path):
    path = _pickled(tmp_path, "demand_lgbm.pkl", {"models": {}, "feature_cols": []})
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"demand_lgbm.pkl": "0" * 64}))  # wrong digest
    monkeypatch.setattr(loader, "DEMAND_PATH", path)
    monkeypatch.setattr(loader, "MANIFEST_PATH", manifest_path)
    assert loader.load_demand() is None


def test_load_pickle_loads_when_digest_matches_manifest(monkeypatch, tmp_path):
    path = _pickled(tmp_path, "demand_lgbm.pkl", {"models": {"p50": "fake"}, "feature_cols": ["x"]})
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"demand_lgbm.pkl": loader._sha256(path)}))
    monkeypatch.setattr(loader, "DEMAND_PATH", path)
    monkeypatch.setattr(loader, "MANIFEST_PATH", manifest_path)
    bundle = loader.load_demand()
    assert bundle == {"models": {"p50": "fake"}, "feature_cols": ["x"]}


def test_load_pickle_returns_none_for_truncated_pickle_even_with_correct_digest(monkeypatch, tmp_path):
    """A file whose bytes happen to hash-match the manifest (e.g. it was written correctly, then
    later got corrupted or truncated on disk in a way that keeps... -- simulated directly here by
    writing genuinely non-unpicklable bytes and manifesting their real digest) must still fall
    back gracefully rather than raising `UnpicklingError`/`EOFError` (item 3)."""
    path = tmp_path / "demand_lgbm.pkl"
    path.write_bytes(b"not a valid pickle stream at all")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"demand_lgbm.pkl": loader._sha256(path)}))
    monkeypatch.setattr(loader, "DEMAND_PATH", path)
    monkeypatch.setattr(loader, "MANIFEST_PATH", manifest_path)
    assert loader.load_demand() is None


def test_write_manifest_round_trips_with_load(monkeypatch, tmp_path):
    path = _pickled(tmp_path, "demand_lgbm.pkl", {"models": {}, "feature_cols": []})
    monkeypatch.setattr(loader, "DEMAND_PATH", path)
    monkeypatch.setattr(loader, "PV_PATH", tmp_path / "missing_pv.pkl")
    monkeypatch.setattr(loader, "EV_AVAILABILITY_PATH", tmp_path / "missing_ev.pkl")
    monkeypatch.setattr(loader, "CYBER_PATH", tmp_path / "missing_cyber.pkl")
    monkeypatch.setattr(loader, "MANIFEST_PATH", tmp_path / "manifest.json")
    monkeypatch.setattr(loader, "MODELS_DIR", tmp_path)

    manifest = loader.write_manifest()
    assert manifest == {"demand_lgbm.pkl": loader._sha256(path)}
    assert loader.load_demand() is not None


def test_version_mismatch_warns_but_still_loads(monkeypatch, tmp_path, caplog):
    path = _pickled(
        tmp_path, "demand_lgbm.pkl",
        {"models": {}, "feature_cols": [], "versions": {"lightgbm": "0.0.1-not-installed"}},
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"demand_lgbm.pkl": loader._sha256(path)}))
    monkeypatch.setattr(loader, "DEMAND_PATH", path)
    monkeypatch.setattr(loader, "MANIFEST_PATH", manifest_path)

    with caplog.at_level(logging.WARNING, logger="lumen_sim.ml.loader"):
        bundle = loader.load_demand()
    assert bundle is not None
    assert any("lightgbm" in message for message in caplog.messages)
