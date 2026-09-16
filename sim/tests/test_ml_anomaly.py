"""S7: `ml.anomaly.score` -- 0-1, higher for an obviously-attacked feature vector, works with the
artifact present or absent."""

from __future__ import annotations

import pytest

from lumen_sim.ml import anomaly, loader

NOMINAL = dict(anomaly._NOMINAL_FEATURES)
COMMAND_FLOOD = {
    **NOMINAL,
    "command_rate": NOMINAL["command_rate"] * 10,
    "freq_jitter_hz": NOMINAL["freq_jitter_hz"] * 3,
}
FROZEN = {**NOMINAL, "reading_delta": 0.01, "staleness_s": NOMINAL["staleness_s"] * 20}


@pytest.fixture(autouse=True)
def _reset_cache():
    loader.clear_cache()
    yield
    loader.clear_cache()


@pytest.fixture
def no_artifact(monkeypatch, tmp_path):
    monkeypatch.setattr(loader, "CYBER_PATH", tmp_path / "missing.pkl")
    loader.clear_cache()
    yield
    loader.clear_cache()


def test_score_is_bounded_with_model_present():
    for features in (NOMINAL, COMMAND_FLOOD, FROZEN):
        value = anomaly.score(features)
        assert 0.0 <= value <= 1.0


def test_score_ranks_attack_above_nominal_with_model_present():
    assert anomaly.score(COMMAND_FLOOD) > anomaly.score(NOMINAL)
    assert anomaly.score(FROZEN) > anomaly.score(NOMINAL)


def test_score_missing_keys_use_nominal_defaults():
    assert anomaly.score({}) == pytest.approx(anomaly.score(NOMINAL))


def test_score_falls_back_when_no_artifact(no_artifact):
    assert anomaly.score(NOMINAL) == pytest.approx(0.0, abs=1e-6)
    assert anomaly.score(COMMAND_FLOOD) > 0.0
    assert 0.0 <= anomaly.score(COMMAND_FLOOD) <= 1.0
