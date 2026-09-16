"""FastAPI layer: `GET /forecasts/{city_id}` (S7 fix round 1 item 5) -- `horizon_h` Query bounds and
the rate-limit dependency at the actual route level, not just the underlying `ml.forecast` unit
tests. Before this fix, `horizon_h=0` fell through to an unguarded list index and raised a bare 500;
`horizon_h` with no upper bound could return a many-MB body. Mirrors `test_api_citizen.py`'s
TestClient + reset-fixture structure."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import MAX_REQUESTS, reset_rate_limits

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_state():
    reset_rate_limits()
    yield


def test_default_horizon_returns_200_with_artifacts_field():
    r = client.get("/forecasts/tallinn")
    assert r.status_code == 200
    body = r.json()
    assert body["horizon_h"] == 72
    assert len(body["demand"]) == 72
    assert body["demand_source"] in ("model", "fallback_climatology")
    assert set(body["artifacts"]) == {"demand", "pv", "ev_availability", "cyber"}
    for info in body["artifacts"].values():
        assert "present" in info


def test_horizon_h_zero_is_422_not_500():
    r = client.get("/forecasts/tallinn", params={"horizon_h": 0})
    assert r.status_code == 422


def test_horizon_h_negative_is_422():
    r = client.get("/forecasts/tallinn", params={"horizon_h": -5})
    assert r.status_code == 422


def test_horizon_h_above_168_is_422():
    r = client.get("/forecasts/tallinn", params={"horizon_h": 169})
    assert r.status_code == 422


def test_horizon_h_at_upper_bound_168_is_200():
    r = client.get("/forecasts/tallinn", params={"horizon_h": 168})
    assert r.status_code == 200
    assert len(r.json()["demand"]) == 168


def test_unknown_city_is_404():
    r = client.get("/forecasts/nowhereville")
    assert r.status_code == 404


def test_rate_limit_returns_429_after_max_requests():
    for _ in range(MAX_REQUESTS):
        r = client.get("/forecasts/tallinn")
        assert r.status_code == 200
    r = client.get("/forecasts/tallinn")
    assert r.status_code == 429
