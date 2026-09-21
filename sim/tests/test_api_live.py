"""FastAPI layer: S8 live toggle (`GET /live/status`, `POST /live/refresh`) and its risk-engine
wiring (docs/API.md "Live toggle")."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from lumen_sim.api import live_state, routes_misc
from lumen_sim.api import runs as runs_module
from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.api.registry import build_context
from lumen_sim.risk.signals import PrecursorSignal

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_state():
    reset_rate_limits()
    live_state.reset()
    yield
    live_state.reset()


def test_live_status_reads_committed_snapshots_without_live_mode():
    r = client.get("/live/status")
    assert r.status_code == 200
    body = r.json()
    assert body["elering"]["ok"] is True
    assert body["elering"]["live_mode"] is False
    assert body["weather"]["ok"] is True
    assert body["elering"]["last_fetch"] is not None
    assert body["elering"]["age_s"] >= 0


def test_feed_status_treats_a_corrupt_snapshot_as_unavailable_not_a_500():
    # S8 bug fix (Opus review HIGH #3): a corrupt/truncated snapshot file raises `json.JSONDecodeError`
    # or a pydantic `ValidationError` (both ValueError subclasses), neither of which is
    # EleringSnapshotError/WeatherSnapshotError -- `_feed_status` must still report unavailable.
    def _corrupt():
        raise ValueError("Expecting value: line 1 column 1 (char 0)")

    fetch_at, age_s, ok = routes_misc._feed_status(_corrupt)
    assert (fetch_at, age_s, ok) == (None, None, False)


def test_live_refresh_failure_reports_stale_and_does_not_flip_live_mode(monkeypatch):
    def _boom(*args, **kwargs):
        raise httpx.ConnectError("no network in test")

    monkeypatch.setattr(httpx, "get", _boom)
    monkeypatch.setattr(httpx, "post", _boom)

    r = client.post("/live/refresh")
    assert r.status_code == 200
    body = r.json()
    assert body["elering"]["ok"] is False
    assert body["elering"]["stale"] is True
    assert body["elering"]["error"]
    assert body["weather"]["ok"] is False
    assert body["weather"]["stale"] is True

    assert client.get("/live/status").json()["elering"]["live_mode"] is False


def test_live_refresh_success_flips_live_mode_on(monkeypatch):
    # Patch the live-fetch internals to succeed without a real network call: `elering._fetch_live`
    # and `weather.fetch`'s live branch both eventually write a snapshot; simplest is to monkeypatch
    # the module-level `_fetch_live`/live grid fetch to return the already-committed snapshot data.
    from lumen_sim.data import elering as elering_module
    from lumen_sim.data import weather as weather_module

    committed_elering = elering_module.fetch(live=False)
    monkeypatch.setattr(elering_module, "_fetch_live", lambda window_hours: committed_elering)

    from lumen_sim.data.loaders import load_city
    committed_weather = weather_module.fetch(load_city("tallinn"), live=False)
    monkeypatch.setattr(
        weather_module, "fetch",
        lambda city, *, live=False, grid_n=weather_module.DEFAULT_GRID_N, path=None: committed_weather,
    )

    r = client.post("/live/refresh")
    body = r.json()
    assert body["elering"]["ok"] is True
    assert body["elering"]["stale"] is False

    assert client.get("/live/status").json()["elering"]["live_mode"] is True


def test_live_refresh_enable_false_turns_live_mode_off_without_fetching(monkeypatch):
    # S8 bug fix (Opus review MEDIUM #9): previously the only way off was a process restart.
    def _boom(*args, **kwargs):
        raise AssertionError("enable:false must not fetch anything")

    monkeypatch.setattr(httpx, "get", _boom)
    live_state.set_live(True)

    r = client.post("/live/refresh", json={"enable": False})
    assert r.status_code == 200
    body = r.json()
    assert body["live_mode"] is False
    assert body["elering"] == {"ok": True, "stale": False, "error": None}
    assert client.get("/live/status").json()["elering"]["live_mode"] is False


def test_live_status_reports_stale_true_for_an_old_feed(monkeypatch):
    # S8 bug fix (Opus review MEDIUM #9): `ok` alone can't distinguish "loaded fine but ancient"
    # from "fresh" -- `stale` must independently reflect age against the documented threshold.
    monkeypatch.setattr(routes_misc, "LIVE_FEED_STALE_THRESHOLD_S", 0.0)
    body = client.get("/live/status").json()
    assert body["elering"]["ok"] is True
    assert body["elering"]["stale"] is True
    assert body["weather"]["stale"] is True


def test_risk_signals_for_injects_live_grid_signals_when_live_mode_is_on():
    ctx = build_context("estlink_import_cap")
    n_ticks = 4

    live_state.set_live(True)
    try:
        signals = runs_module._risk_signals_for(ctx, n_ticks)
    finally:
        live_state.set_live(False)

    for tick in range(n_ticks):
        ids = {s.id for s in signals.get(tick, ())}
        assert "grid_frequency_hz" in ids
        assert "grid_balance_mw" in ids
        sources = {s.source for s in signals[tick] if s.id in ("grid_frequency_hz", "grid_balance_mw")}
        assert sources == {"elering-live"}


def test_risk_signals_for_does_not_inject_when_live_mode_is_off():
    ctx = build_context("estlink_import_cap")
    signals = runs_module._risk_signals_for(ctx, 4)
    for tick_signals in signals.values():
        sources = {s.source for s in tick_signals if isinstance(s, PrecursorSignal)}
        assert "elering-live" not in sources
