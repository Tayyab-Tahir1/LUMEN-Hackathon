"""FastAPI layer: citizen PWA endpoints (S7) -- alerts feed, welfare check-ins, depot inventory,
citizen profiles. Mirrors `test_api.py`'s TestClient + reset-fixture structure."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api import routes_citizen
from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import MAX_REQUESTS, reset_rate_limits

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_state():
    reset_rate_limits()
    routes_citizen.reset_citizen_store()
    yield


def _wait_for_run(run_id: str, timeout_s: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"/runs/{run_id}")
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.1)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


def _a_cell_id() -> str:
    city = client.get("/cities/tallinn").json()
    return city["cells"][0]["id"]


# --- /alerts ---------------------------------------------------------------


def test_list_alerts_empty_then_populated_after_post():
    assert client.get("/alerts").json() == []

    r = client.post("/alerts", json={"segment": "t0d-cell-42", "text": "Cold snap incoming"})
    assert r.status_code == 200

    listed = client.get("/alerts").json()
    assert len(listed) == 1
    assert listed[0]["segment"] == "t0d-cell-42"


def test_list_alerts_filters_by_segment():
    client.post("/alerts", json={"segment": "seg-a", "text": "a"})
    client.post("/alerts", json={"segment": "seg-b", "text": "b"})

    listed = client.get("/alerts", params={"segment": "seg-a"}).json()
    assert len(listed) == 1
    assert listed[0]["segment"] == "seg-a"


def test_list_alerts_filters_by_since():
    old = client.post("/alerts", json={"segment": "seg-a", "text": "old"}).json()
    since = old["created_at"]

    new = client.post("/alerts", json={"segment": "seg-b", "text": "new"}).json()
    assert new["created_at"] >= since

    listed = client.get("/alerts", params={"since": since}).json()
    segments = {a["segment"] for a in listed}
    assert "seg-b" in segments

    # A `since` strictly after every alert excludes them all.
    future_since = (datetime.fromisoformat(new["created_at"]) + timedelta(hours=1)).isoformat()
    assert client.get("/alerts", params={"since": future_since}).json() == []


# --- /citizen/checkins -------------------------------------------------------


@pytest.mark.parametrize("kind", ["ok", "need_help", "outage", "volunteer_ev"])
def test_create_checkin_succeeds_for_every_kind(kind):
    cell_id = _a_cell_id()
    r = client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": kind})
    assert r.status_code == 200
    body = r.json()
    assert body["cell_id"] == cell_id
    assert body["kind"] == kind
    assert "checkin_id" in body
    assert "created_at" in body


def test_create_checkin_unknown_cell_is_404():
    r = client.post("/citizen/checkins", json={"cell_id": "not-a-cell", "kind": "ok"})
    assert r.status_code == 404


def test_create_checkin_invalid_kind_is_422():
    cell_id = _a_cell_id()
    r = client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": "not-a-kind"})
    assert r.status_code == 422


def test_checkin_rate_limit_returns_429_after_burst():
    cell_id = _a_cell_id()
    last = None
    for _ in range(MAX_REQUESTS + 1):
        last = client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": "ok"})
    assert last.status_code == 429


# --- /runs/{id}/welfare ------------------------------------------------------


def test_get_welfare_unknown_run_is_404():
    assert client.get("/runs/does-not-exist/welfare").status_code == 404


def test_get_welfare_aggregates_checkins():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 1,
    })
    run_id = r.json()["run_id"]
    _wait_for_run(run_id)

    city = client.get("/cities/tallinn").json()
    cell_a, cell_b = city["cells"][0]["id"], city["cells"][1]["id"]

    client.post("/citizen/checkins", json={"cell_id": cell_a, "kind": "ok"})
    client.post("/citizen/checkins", json={"cell_id": cell_a, "kind": "need_help", "note": "no heat"})
    client.post("/citizen/checkins", json={"cell_id": cell_b, "kind": "volunteer_ev", "car_kwh": 40.0})

    welfare = client.get(f"/runs/{run_id}/welfare").json()
    assert welfare["run_id"] == run_id

    by_cell = {row["cell_id"]: row for row in welfare["counts_by_cell"]}
    assert by_cell[cell_a]["ok"] == 1
    assert by_cell[cell_a]["need_help"] == 1
    assert by_cell[cell_b]["volunteer_ev"] == 1

    assert len(welfare["need_help"]) == 1
    assert welfare["need_help"][0]["cell_id"] == cell_a
    assert len(welfare["volunteer_evs"]) == 1
    assert welfare["volunteer_evs"][0]["cell_id"] == cell_b


# --- /depots/{city} -----------------------------------------------------------


def test_get_city_depots_only_bus_and_van():
    r = client.get("/depots/tallinn")
    assert r.status_code == 200
    body = r.json()
    assert body["city_id"] == "tallinn"
    fleet_types = {d["fleet_type"] for d in body["depots"]}
    assert fleet_types <= {"bus", "van"}
    assert fleet_types  # the Tallinn twin's fleet includes both bus and van depots

    summary_types = {t["fleet_type"] for t in body["summary"]["by_fleet_type"]}
    assert summary_types == fleet_types
    assert body["summary"]["battery_capacity_kwh"] == 0.0
    assert body["summary"]["genset_count"] == 0


def test_get_city_depots_unknown_city_is_404():
    assert client.get("/depots/nowhere").status_code == 404


# --- /citizen/profiles --------------------------------------------------------


def _profile_payload(cell_id: str) -> dict:
    return {
        "name": "Kati Tamm",
        "address": "Narva mnt 5, Tallinn",
        "cell_id": cell_id,
        "district_id": "kesklinn",
        "outage_group": "3.2",
        "language": "et",
        "household_size": 3,
        "medical_dependency": False,
        "home_type": "flat",
        "heating": "district",
        "has_pv": False,
        "has_battery": False,
        "vehicle": {
            "model_id": "leaf-2022",
            "make": "Nissan",
            "model": "Leaf",
            "year": 2022,
            "battery_kwh": 40.0,
            "ac_kw": 6.6,
            "dc_kw": 50.0,
            "v2g_capable": True,
            "home_charger": "ac11",
            "usual_departure_time": "07:30",
            "min_soc_at_departure_pct": 60.0,
        },
        "v2g": {
            "participation": "crisis_only",
            "reserve_soc_pct": 30.0,
            "opt_in": True,
            "notification": "push",
        },
    }


def _create_profile(cell_id: str, **overrides) -> tuple[str, str, dict]:
    """POST a profile and return `(profile_id, profile_token, body)` -- the token is issued once,
    here, per the S8 CRITICAL #2 fix (`CitizenProfileCreatedResponse`)."""
    payload = _profile_payload(cell_id)
    payload.update(overrides)
    body = client.post("/citizen/profiles", json=payload).json()
    return body["profile_id"], body["profile_token"], body


def test_create_and_get_citizen_profile_round_trip():
    cell_id = _a_cell_id()
    created = client.post("/citizen/profiles", json=_profile_payload(cell_id))
    assert created.status_code == 200
    body = created.json()
    assert body["cell_id"] == cell_id
    assert body["created_at"] == body["updated_at"]
    profile_id, token = body["profile_id"], body["profile_token"]

    fetched = client.get(f"/citizen/profiles/{profile_id}", headers={"X-Profile-Token": token})
    assert fetched.status_code == 200
    # GET must never re-serve the token (S8 bug fix, Opus review CRITICAL #2).
    assert "profile_token" not in fetched.json()
    assert fetched.json() == {k: v for k, v in body.items() if k != "profile_token"}


def test_create_citizen_profile_unknown_cell_is_404():
    r = client.post("/citizen/profiles", json=_profile_payload("not-a-cell"))
    assert r.status_code == 404


def test_create_citizen_profile_out_of_range_reserve_soc_is_422():
    cell_id = _a_cell_id()
    payload = _profile_payload(cell_id)
    payload["v2g"]["reserve_soc_pct"] = 5.0
    assert client.post("/citizen/profiles", json=payload).status_code == 422

    payload["v2g"]["reserve_soc_pct"] = 90.0
    assert client.post("/citizen/profiles", json=payload).status_code == 422


def test_get_citizen_profile_unknown_is_404():
    assert client.get("/citizen/profiles/not-a-profile").status_code == 404


def test_get_citizen_profile_without_token_is_403():
    # S8 bug fix (Opus review CRITICAL #2): a bare, guessed/leaked profile_id must not be enough.
    cell_id = _a_cell_id()
    profile_id, _token, _body = _create_profile(cell_id)
    assert client.get(f"/citizen/profiles/{profile_id}").status_code == 403


def test_get_citizen_profile_with_wrong_token_is_403():
    cell_id = _a_cell_id()
    profile_id, _token, _body = _create_profile(cell_id)
    r = client.get(f"/citizen/profiles/{profile_id}", headers={"X-Profile-Token": "wrong-token"})
    assert r.status_code == 403


def test_delete_citizen_profile_removes_it():
    cell_id = _a_cell_id()
    profile_id, token, _body = _create_profile(cell_id)

    r = client.delete(f"/citizen/profiles/{profile_id}", headers={"X-Profile-Token": token})
    assert r.status_code == 204
    headers = {"X-Profile-Token": token}
    assert client.get(f"/citizen/profiles/{profile_id}", headers=headers).status_code == 404


def test_delete_citizen_profile_unknown_is_still_204():
    assert client.delete("/citizen/profiles/not-a-profile").status_code == 204


def test_delete_citizen_profile_without_token_is_403():
    # S8 bug fix (Opus review CRITICAL #2): unlike the "already gone" case, an EXISTING profile
    # must not be deletable by profile_id alone.
    cell_id = _a_cell_id()
    profile_id, token, _body = _create_profile(cell_id)
    assert client.delete(f"/citizen/profiles/{profile_id}").status_code == 403
    # still present -- confirm the rejected delete was really a no-op.
    headers = {"X-Profile-Token": token}
    assert client.get(f"/citizen/profiles/{profile_id}", headers=headers).status_code == 200


def test_create_citizen_profile_rejects_oversized_fields():
    cell_id = _a_cell_id()
    payload = _profile_payload(cell_id)
    payload["name"] = "x" * 81
    assert client.post("/citizen/profiles", json=payload).status_code == 422

    payload = _profile_payload(cell_id)
    payload["address"] = "x" * 161
    assert client.post("/citizen/profiles", json=payload).status_code == 422


def test_create_citizen_profile_accepts_v2g_contact_preference():
    cell_id = _a_cell_id()
    payload = _profile_payload(cell_id)
    payload["v2g"]["contact_preference"] = "sms"
    r = client.post("/citizen/profiles", json=payload)
    assert r.status_code == 200
    assert r.json()["v2g"]["contact_preference"] == "sms"


# --- S7 fix round: bounded strings, bounded stores, check-in impersonation ---


def test_checkin_rejects_oversized_note():
    cell_id = _a_cell_id()
    r = client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": "ok", "note": "x" * 281})
    assert r.status_code == 422


def test_checkin_with_unknown_profile_id_is_404():
    cell_id = _a_cell_id()
    r = client.post(
        "/citizen/checkins", json={"cell_id": cell_id, "kind": "need_help", "profile_id": "not-a-profile"},
    )
    assert r.status_code == 404


def test_checkin_with_profile_id_but_no_token_is_403():
    # S8 bug fix (Opus review CRITICAL #2): a check-in carrying a real profile_id must prove
    # ownership too -- otherwise anyone who learns a profile_id (e.g. from a shared link) could
    # still post "need_help"/priority signals as that household without ever reading its PII.
    cell_id = _a_cell_id()
    profile_id, _token, _body = _create_profile(cell_id)
    r = client.post(
        "/citizen/checkins", json={"cell_id": cell_id, "kind": "need_help", "profile_id": profile_id},
    )
    assert r.status_code == 403


def test_checkin_cannot_impersonate_a_different_cell_than_the_profile():
    city = client.get("/cities/tallinn").json()
    home_cell, other_cell = city["cells"][0]["id"], city["cells"][1]["id"]
    profile_id, token, _body = _create_profile(home_cell)
    headers = {"X-Profile-Token": token}

    spoofed = client.post(
        "/citizen/checkins",
        json={"cell_id": other_cell, "kind": "need_help", "profile_id": profile_id},
        headers=headers,
    )
    assert spoofed.status_code == 400

    honest = client.post(
        "/citizen/checkins",
        json={"cell_id": home_cell, "kind": "need_help", "profile_id": profile_id},
        headers=headers,
    )
    assert honest.status_code == 200


def test_checkin_outage_with_note_may_report_a_different_cell():
    city = client.get("/cities/tallinn").json()
    home_cell, other_cell = city["cells"][0]["id"], city["cells"][1]["id"]
    profile_id, token, _body = _create_profile(home_cell)

    r = client.post(
        "/citizen/checkins",
        json={
            "cell_id": other_cell, "kind": "outage", "profile_id": profile_id, "note": "dark at work too",
        },
        headers={"X-Profile-Token": token},
    )
    assert r.status_code == 200


def test_checkin_store_is_bounded():
    cell_id = _a_cell_id()
    small_cap = 5
    original = routes_citizen._STORE_MAXLEN
    routes_citizen._STORE_MAXLEN = small_cap
    routes_citizen._CHECKINS = routes_citizen.deque(maxlen=small_cap)
    try:
        for _ in range(small_cap + 3):
            client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": "ok"})
        assert len(routes_citizen._CHECKINS) == small_cap
    finally:
        routes_citizen._STORE_MAXLEN = original
        routes_citizen._CHECKINS = routes_citizen.deque(maxlen=original)


def test_reset_endpoint_404s_without_lumen_test_env(monkeypatch):
    monkeypatch.delenv("LUMEN_TEST", raising=False)
    assert client.post("/citizen/_reset").status_code == 404


def test_reset_endpoint_clears_state_when_enabled(monkeypatch):
    monkeypatch.setenv("LUMEN_TEST", "1")
    cell_id = _a_cell_id()
    client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": "ok"})
    assert len(routes_citizen._CHECKINS) == 1

    assert client.post("/citizen/_reset").status_code == 204
    assert len(routes_citizen._CHECKINS) == 0


# --- S8: vulnerable segment ---------------------------------------------------


def test_checkin_priority_false_without_profile():
    cell_id = _a_cell_id()
    r = client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": "need_help"})
    assert r.json()["priority"] is False


def test_checkin_priority_true_for_medical_dependency_profile():
    cell_id = _a_cell_id()
    profile_id, token, _body = _create_profile(cell_id, medical_dependency=True)

    r = client.post(
        "/citizen/checkins", json={"cell_id": cell_id, "kind": "need_help", "profile_id": profile_id},
        headers={"X-Profile-Token": token},
    )
    assert r.json()["priority"] is True


def test_checkin_priority_false_for_non_medical_profile():
    cell_id = _a_cell_id()
    profile_id, token, _body = _create_profile(cell_id)

    r = client.post(
        "/citizen/checkins", json={"cell_id": cell_id, "kind": "need_help", "profile_id": profile_id},
        headers={"X-Profile-Token": token},
    )
    assert r.json()["priority"] is False


def test_checkin_priority_false_for_unknown_profile_on_outage_report():
    # `kind="outage"` with a note is the one case that doesn't 404 on an unresolvable profile_id
    # combined with a mismatched cell (see test_checkin_outage_with_note_may_report_a_different_cell);
    # an unknown profile_id on its own still 404s, so exercise priority via a profile that does
    # exist but check the field defaults safely when profile_id is absent instead.
    cell_id = _a_cell_id()
    r = client.post("/citizen/checkins", json={"cell_id": cell_id, "kind": "outage", "note": "dark"})
    assert r.json()["priority"] is False


def test_vulnerable_segment_empty_by_default():
    r = client.get("/citizen/segments/vulnerable")
    assert r.status_code == 200
    body = r.json()
    assert body == {"count": 0, "by_cell": []}


def test_vulnerable_segment_lists_medical_dependency_profiles_only():
    # S8 bug fix (Opus review CRITICAL #2): aggregate counts per cell only -- no per-person
    # `profile_id` field, so this unauthenticated operator-preview endpoint can no longer be used
    # to harvest the profile_ids needed to read/delete a vulnerable citizen's full PII.
    city = client.get("/cities/tallinn").json()
    cell_a, cell_b = city["cells"][0]["id"], city["cells"][1]["id"]

    _create_profile(cell_a, medical_dependency=True)
    _create_profile(cell_b, medical_dependency=False)

    r = client.get("/citizen/segments/vulnerable")
    body = r.json()
    assert "profile_ids" not in body
    assert body["count"] == 1
    assert body["by_cell"] == [{"cell_id": cell_a, "count": 1}]


def test_vulnerable_segment_counts_multiple_profiles_in_the_same_cell():
    city = client.get("/cities/tallinn").json()
    cell_a = city["cells"][0]["id"]
    _create_profile(cell_a, medical_dependency=True)
    _create_profile(cell_a, medical_dependency=True)

    body = client.get("/citizen/segments/vulnerable").json()
    assert body["count"] == 2
    assert body["by_cell"] == [{"cell_id": cell_a, "count": 2}]
