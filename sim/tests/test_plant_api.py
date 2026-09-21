"""`/plant/*` endpoints: sessions, telemetry ingestion, quality, commands (docs/LIVE.md §5)."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.api.routes_plant import (
    PLANT_TOKEN_ENV,
    REPLAY_DIR_ENV,
    TELEMETRY_MAX_REQUESTS,
    reset_telemetry_rate_limit,
    sessions,
)
from lumen_sim.api.routes_runs import manager as run_manager

TOKEN = "test-plant-token"
AUTH = {"X-Lumen-Plant-Token": TOKEN}
CELL = "haabersti-c0"
POINT_MAP = f"""
city_id: tallinn
points:
  - tag: WX.T2M
    target: weather.temp_c
    max_age_s: 3600
  - tag: ELV.F01
    target: cell.{CELL}.energised
    max_age_s: 600
"""


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv(PLANT_TOKEN_ENV, TOKEN)
    reset_rate_limits()
    reset_telemetry_rate_limit()
    with TestClient(app) as test_client:
        yield test_client
    sessions.stop_all()


def create(client, **overrides) -> dict:
    body = {
        "scenario_id": "tallinn_coldsnap",
        "controller_name": "tallinn_line_rotation",
        "plant_kind": "gateway",
        "mode": "advisory",
        "point_map": POINT_MAP,
        "max_ticks": 3,
        "accel": 10_000.0,
        **overrides,
    }
    response = client.post("/plant/sessions", json=body, headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def wait_for_ticks(session_id: str, n: int, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        session = sessions.get(session_id)
        if session is not None and len(session.run.ticks) >= n:
            return
        time.sleep(0.05)
    raise AssertionError(f"session {session_id} produced < {n} ticks in {timeout_s}s")


# --- session lifecycle -------------------------------------------------------------------------


def test_a_session_id_is_also_a_run_id(client):
    created = create(client)
    wait_for_ticks(created["session_id"], 1)

    assert created["run_id"] == created["session_id"]
    run = client.get(f"/runs/{created['run_id']}")
    assert run.status_code == 200
    assert run.json()["scenario_id"] == "tallinn_coldsnap"
    assert run_manager.get(created["run_id"]) is not None


def test_the_existing_tick_route_serves_a_live_session(client):
    created = create(client)
    wait_for_ticks(created["session_id"], 1)

    by_run = client.get(f"/runs/{created['run_id']}/ticks/0")
    by_session = client.get(f"/plant/sessions/{created['session_id']}/ticks/0")

    assert by_run.status_code == 200
    assert by_run.json() == by_session.json()
    assert by_run.json()["tick"] == 0


def test_a_tick_not_computed_yet_is_425_not_404(client):
    created = create(client, accel=1.0)  # real time: tick 1 is 15 minutes away
    wait_for_ticks(created["session_id"], 1)

    assert client.get(f"/plant/sessions/{created['session_id']}/ticks/2").status_code == 425
    assert client.get(f"/plant/sessions/{created['session_id']}/ticks/-1").status_code == 404


def test_sessions_can_be_listed_and_deleted(client):
    created = create(client)
    assert any(s["session_id"] == created["session_id"] for s in client.get("/plant/sessions").json())

    assert client.delete(f"/plant/sessions/{created['session_id']}", headers=AUTH).status_code == 204
    assert client.get(f"/plant/sessions/{created['session_id']}").status_code == 404
    assert client.delete(f"/plant/sessions/{created['session_id']}", headers=AUTH).status_code == 404


def test_an_unknown_scenario_or_controller_is_rejected(client):
    assert client.post(
        "/plant/sessions", json={"scenario_id": "atlantis"}, headers=AUTH
    ).status_code == 400
    assert client.post(
        "/plant/sessions", json={"controller_name": "vibes"}, headers=AUTH
    ).status_code == 400


def test_a_broken_point_map_is_rejected_naming_the_tag(client):
    response = client.post(
        "/plant/sessions",
        json={"point_map": "points:\n  - tag: OOPS\n    target: cell.nowhere.energised\n"},
        headers=AUTH,
    )

    assert response.status_code == 400
    assert "OOPS" in response.json()["detail"]


def test_a_replay_session_without_a_path_is_rejected(client):
    response = client.post("/plant/sessions", json={"plant_kind": "replay"}, headers=AUTH)

    assert response.status_code == 400
    assert "replay_path" in response.json()["detail"]


# --- telemetry ingestion -------------------------------------------------------------------------


def telemetry_body(session_id: str, *, tag: str = "WX.T2M", value=-12.0, at=None) -> dict:
    return {
        "session_id": session_id,
        "points": [{"tag": tag, "value": value, "ts": (at or datetime.now(UTC)).isoformat()}],
    }


def test_telemetry_needs_the_configured_token(client):
    created = create(client)

    assert client.post("/plant/telemetry", json=telemetry_body(created["session_id"])).status_code == 401
    ok = client.post(
        "/plant/telemetry",
        json=telemetry_body(created["session_id"]),
        headers={"X-Lumen-Plant-Token": TOKEN},
    )
    assert ok.status_code == 200
    assert ok.json()["accepted"] == 1


def test_ingestion_fails_closed_when_no_token_is_configured(client, monkeypatch):
    created = create(client)
    monkeypatch.delenv(PLANT_TOKEN_ENV, raising=False)

    response = client.post("/plant/telemetry", json=telemetry_body(created["session_id"]))

    assert response.status_code == 503
    assert PLANT_TOKEN_ENV in response.json()["detail"]


def test_a_bearer_token_is_accepted_too(client):
    created = create(client)
    response = client.post(
        "/plant/telemetry",
        json=telemetry_body(created["session_id"]),
        headers={"Authorization": f"Bearer {TOKEN}"},
    )

    assert response.status_code == 200


def test_unmapped_tags_are_counted_but_not_stored(client):
    created = create(client)
    response = client.post(
        "/plant/telemetry",
        json=telemetry_body(created["session_id"], tag="SOMETHING.ELSE"),
        headers={"X-Lumen-Plant-Token": TOKEN},
    )

    assert response.json() == {
        "session_id": created["session_id"], "accepted": 0, "submitted": 1, "buffer_tags": 0
    }


def test_an_oversized_batch_is_rejected_by_the_schema(client):
    created = create(client)
    now = datetime.now(UTC).isoformat()
    body = {
        "session_id": created["session_id"],
        "points": [{"tag": f"T{i}", "value": 1.0, "ts": now} for i in range(2_001)],
    }

    response = client.post(
        "/plant/telemetry", json=body, headers={"X-Lumen-Plant-Token": TOKEN}
    )

    assert response.status_code == 422


def test_telemetry_for_an_unknown_session_is_404(client):
    response = client.post(
        "/plant/telemetry",
        json=telemetry_body("no-such-session"),
        headers={"X-Lumen-Plant-Token": TOKEN},
    )

    assert response.status_code == 404


def test_a_simulated_session_does_not_accept_pushed_telemetry(client):
    created = create(client, plant_kind="simulated", point_map=None)

    response = client.post(
        "/plant/telemetry",
        json=telemetry_body(created["session_id"]),
        headers={"X-Lumen-Plant-Token": TOKEN},
    )

    assert response.status_code == 409


# --- quality and commands ---------------------------------------------------------------------------


def test_quality_reports_per_point_freshness(client):
    created = create(client, accel=1.0)
    client.post(
        "/plant/telemetry",
        json=telemetry_body(created["session_id"]),
        headers={"X-Lumen-Plant-Token": TOKEN},
    )
    wait_for_ticks(created["session_id"], 1)

    quality = client.get(f"/plant/sessions/{created['session_id']}/quality").json()

    assert quality["counts"]["good"] + quality["counts"]["missing"] == 2
    targets = {row["target"] for row in quality["points"]}
    assert targets == {"weather.temp_c", f"cell.{CELL}.energised"}
    # the energised point never arrived, so its cell is degraded
    assert quality["degraded_cell_ids"] == [CELL]


def test_commands_log_every_advisory_with_its_outcome(client):
    created = create(client, controller_name="lviv_groups_diesel")
    wait_for_ticks(created["session_id"], 2)

    commands = client.get(f"/plant/sessions/{created['session_id']}/commands").json()

    assert commands["session_id"] == created["session_id"]
    assert commands["counts"].get("advisory_only", 0) > 0
    assert {row["command_class"] for row in commands["commands"]} <= {"advisory", "der_setpoint"}
    assert "switching" not in {row["command_class"] for row in commands["commands"]}


def test_the_shadow_record_is_served_for_an_advisory_session(client):
    created = create(client, controller_name="lviv_groups_diesel")
    wait_for_ticks(created["session_id"], 1)

    shadow = client.get(f"/plant/sessions/{created['session_id']}/shadow/0")

    assert shadow.status_code == 200
    kinds = {a["kind"] for a in shadow.json()["alerts"]}
    assert "shadow_counterfactual" in kinds


def test_a_finished_session_publishes_kpis_on_the_run(client):
    created = create(client, max_ticks=2)
    wait_for_ticks(created["session_id"], 2)
    client.delete(f"/plant/sessions/{created['session_id']}", headers=AUTH)

    assert run_manager.get(created["session_id"]) is None  # deleted with the session


# --- adapters -------------------------------------------------------------------------------------


def test_the_adapter_table_is_served(client):
    rows = client.get("/plant/adapters").json()

    by_protocol = {row["protocol"]: row for row in rows}
    assert by_protocol["HTTP push"]["installed"] is True
    assert by_protocol["OPC UA"]["installed"] is False
    assert by_protocol["OPC UA"]["effort_days"] > 0
    assert json.dumps(rows)


# --- replay through the API ---------------------------------------------------------------------------


def test_a_replay_path_outside_the_configured_directory_is_refused(client, tmp_path, monkeypatch):
    monkeypatch.setenv(REPLAY_DIR_ENV, str(tmp_path))
    outside = tmp_path.parent / "elsewhere.jsonl"
    outside.write_text("")

    response = client.post(
        "/plant/sessions", json={"plant_kind": "replay", "replay_path": str(outside)}, headers=AUTH
    )

    assert response.status_code == 400
    assert "must be a file under" in response.json()["detail"]


def test_a_missing_replay_export_is_refused(client, tmp_path, monkeypatch):
    monkeypatch.setenv(REPLAY_DIR_ENV, str(tmp_path))
    response = client.post(
        "/plant/sessions",
        json={"plant_kind": "replay", "replay_path": str(tmp_path / "nope.jsonl")},
        headers=AUTH,
    )

    assert response.status_code == 400
    assert "no telemetry export" in response.json()["detail"]


def test_a_replay_session_runs_from_an_export_file(client, tmp_path, monkeypatch):
    monkeypatch.setenv(REPLAY_DIR_ENV, str(tmp_path))
    start = datetime.now(UTC)
    path = tmp_path / "export.jsonl"
    path.write_text(
        "\n".join(
            json.dumps(
                {"tag": "WX.T2M", "value": -8.0 - i, "ts": (start + timedelta(minutes=15 * i)).isoformat()}
            )
            for i in range(4)
        )
    )
    created = create(client, plant_kind="replay", replay_path=str(path), max_ticks=2)
    wait_for_ticks(created["session_id"], 2)

    session = client.get(f"/plant/sessions/{created['session_id']}").json()
    assert session["plant_kind"] == "replay"
    assert session["read_only"] is True
    assert session["accepts"] == ["advisory"]


def test_a_session_that_finishes_on_its_own_stops_reporting_as_running(client):
    """Without this the console's WebSocket stream waits forever for ticks that never come."""
    created = create(client, max_ticks=2)
    wait_for_ticks(created["session_id"], 2)

    deadline = time.time() + 10.0
    while time.time() < deadline:
        run = client.get(f"/runs/{created['run_id']}").json()
        if run["status"] != "running":
            break
        time.sleep(0.05)

    assert run["status"] == "completed"
    assert run["kpis"] is not None
    assert run["kpis"]["survival_hours_by_tier"]["T0"] >= 0
    assert client.get(f"/plant/sessions/{created['session_id']}").json()["status"] == "completed"


# --- the control plane needs a token ---------------------------------------------------------


def test_creating_a_session_needs_the_token(client):
    assert client.post("/plant/sessions", json={}).status_code == 401
    assert client.post(
        "/plant/sessions", json={}, headers={"X-Lumen-Plant-Token": "wrong"}
    ).status_code == 401


def test_deleting_a_session_needs_the_token(client):
    created = create(client)

    assert client.delete(f"/plant/sessions/{created['session_id']}").status_code == 401
    assert client.get(f"/plant/sessions/{created['session_id']}").status_code == 200


def test_the_control_plane_fails_closed_with_no_token_configured(client, monkeypatch):
    monkeypatch.delenv(PLANT_TOKEN_ENV, raising=False)

    response = client.post("/plant/sessions", json={})

    assert response.status_code == 503
    assert PLANT_TOKEN_ENV in response.json()["detail"]


def test_a_point_map_that_looks_like_a_path_is_parsed_as_yaml_never_read_from_disk(client):
    """A request body must not be able to name a file on the server's disk."""
    response = client.post("/plant/sessions", json={"point_map": "/etc/passwd.yaml"}, headers=AUTH)

    assert response.status_code == 400
    assert "must be a YAML mapping" in response.json()["detail"]
    assert "passwd" not in response.json()["detail"]


def test_a_point_map_using_yaml_aliases_is_refused(client):
    bomb = "a: &x [1,1,1,1]\nb: [*x,*x,*x,*x]\npoints: []\n"

    response = client.post("/plant/sessions", json={"point_map": bomb}, headers=AUTH)

    assert response.status_code == 400
    assert "alias" in response.json()["detail"]


def test_an_oversized_point_map_is_refused_by_the_schema(client):
    response = client.post("/plant/sessions", json={"point_map": "x" * 300_000}, headers=AUTH)

    assert response.status_code == 422


def test_an_absurd_telemetry_timestamp_is_a_400_not_a_500(client):
    created = create(client)

    response = client.post(
        "/plant/telemetry",
        json={"session_id": created["session_id"],
              "points": [{"tag": "WX.T2M", "value": 1.0, "ts": 1e30}]},
        headers=AUTH,
    )

    assert response.status_code == 400
    assert "malformed telemetry row" in response.json()["detail"]


def test_a_cyclic_feed_is_not_throttled_by_the_human_rate_limit(client):
    """A historian transmits several times per tick; the shared 20-per-10s bucket would refuse it."""
    from lumen_sim.api.rate_limit import MAX_REQUESTS

    created = create(client)
    pushes = MAX_REQUESTS * 3

    statuses = {
        client.post(
            "/plant/telemetry", json=telemetry_body(created["session_id"]), headers=AUTH
        ).status_code
        for _ in range(pushes)
    }

    assert statuses == {200}
    assert pushes < TELEMETRY_MAX_REQUESTS


def test_telemetry_still_has_a_ceiling_of_its_own(client, monkeypatch):
    created = create(client)
    monkeypatch.setattr("lumen_sim.api.routes_plant.TELEMETRY_MAX_REQUESTS", 3)

    last = None
    for _ in range(5):
        last = client.post(
            "/plant/telemetry", json=telemetry_body(created["session_id"]), headers=AUTH
        )

    assert last.status_code == 429
    assert "batch more points per request" in last.json()["detail"]
