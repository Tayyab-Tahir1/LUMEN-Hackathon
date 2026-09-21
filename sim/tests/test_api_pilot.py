"""API-level tests for `routes_pilot` (S8 pilot fix round 1): CSV import endpoint edge cases that
only show up through the real FastAPI request/response cycle (content-type, size cap, row errors
surfacing as 422), plus the report endpoints. Uses the committed Helsinki pack so it never touches
Tallinn's run registry; the overlay directory it writes is removed in teardown.
"""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.imports.merge import overlay_dir

client = TestClient(app)
CITY = "helsinki"


@pytest.fixture(autouse=True)
def _reset_state():
    reset_rate_limits()
    yield
    shutil.rmtree(overlay_dir(CITY), ignore_errors=True)


CRITICAL_SITES_HEADER = "id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"


def _post_csv(kind: str, body: bytes, *, content_type: str = "text/csv"):
    return client.post(
        f"/cities/{CITY}/imports/{kind}", content=body, headers={"Content-Type": content_type}
    )


def test_valid_import_round_trips():
    body = (CRITICAL_SITES_HEADER + "site-1,,Test Site,T1,school,60.17,24.94,,,\n").encode()
    response = _post_csv("critical_sites", body)
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["added"] == ["site-1"]


def test_wrong_content_type_is_415():
    body = (CRITICAL_SITES_HEADER + "site-1,,Test Site,T1,school,60.17,24.94,,,\n").encode()
    response = _post_csv("critical_sites", body, content_type="application/json")
    assert response.status_code == 415


def test_row_with_extra_columns_is_422_not_500():
    body = (
        CRITICAL_SITES_HEADER
        + "good,,Good Site,T1,school,60.17,24.94,,,\n"
        + "bad,,Bad Site,T1,school,60.17,24.94,,,,extra1,extra2\n"
    ).encode()
    response = _post_csv("critical_sites", body)
    assert response.status_code == 422
    payload = response.json()
    assert payload["ok"] is False
    assert any("more column" in e["message"] for e in payload["errors"])


def test_oversized_body_is_413():
    from lumen_sim.imports.validate import MAX_UPLOAD_BYTES

    oversized = CRITICAL_SITES_HEADER.encode() + b"a" * (MAX_UPLOAD_BYTES + 1)
    response = _post_csv("critical_sites", oversized)
    assert response.status_code == 413


def test_unknown_city_is_404():
    body = (CRITICAL_SITES_HEADER + "site-1,,Test Site,T1,school,60.17,24.94,,,\n").encode()
    response = client.post(
        "/cities/not-a-real-city/imports/critical_sites", content=body,
        headers={"Content-Type": "text/csv"},
    )
    assert response.status_code == 404


def test_unknown_kind_is_404():
    body = b"a,b\n1,2\n"
    response = _post_csv("not_a_real_kind", body)
    assert response.status_code == 404


def test_import_history_reflects_the_upload():
    body = (CRITICAL_SITES_HEADER + "site-hist,,Hist Site,T1,school,60.17,24.94,,,\n").encode()
    _post_csv("critical_sites", body)
    response = client.get(f"/cities/{CITY}/imports")
    assert response.status_code == 200
    history = response.json()["history"]
    assert history[0]["added"] == ["site-hist"]  # newest first


def test_template_download_matches_kind():
    response = client.get("/templates/critical_sites")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert b"tier" in response.content
