"""Unit tests for `lumen_sim.citypack.queries` and `build._check_area_name_matches` (fix round 1
item 8): the `is_in()` area-scoping clause, its `--municipality-admin-level` parameter, and the
name-mismatch warning it makes possible."""

from lumen_sim.citypack.build import _check_area_name_matches
from lumen_sim.citypack.queries import build_area_districts_query, build_area_poi_query

BBOX = (24.78, 60.13, 25.25, 60.30)


def test_area_districts_query_scopes_to_the_requested_municipality_admin_level():
    query = build_area_districts_query(BBOX, admin_level=9, municipality_admin_level=8)
    assert 'area.a["boundary"="administrative"]["admin_level"="8"]->.city;' in query
    assert 'relation["admin_level"="9"]' in query


def test_area_districts_query_requests_the_areas_own_tags():
    query = build_area_districts_query(BBOX, admin_level=9)
    assert ".city out tags;" in query


def test_area_poi_query_scopes_to_the_requested_municipality_admin_level():
    query = build_area_poi_query(BBOX, municipality_admin_level=7)
    assert 'area.a["boundary"="administrative"]["admin_level"="7"]->.city;' in query


def test_area_name_matches_requested_name_returns_no_warning():
    districts_raw = {"elements": [{"type": "area", "tags": {"name": "Helsinki"}}]}
    assert _check_area_name_matches(districts_raw, "Helsinki") is None


def test_area_name_containing_requested_name_is_not_a_mismatch():
    districts_raw = {"elements": [{"type": "area", "tags": {"name": "Valencia (Ecuador)"}}]}
    assert _check_area_name_matches(districts_raw, "Valencia") is None


def test_area_name_genuinely_different_city_returns_a_warning():
    districts_raw = {"elements": [{"type": "area", "tags": {"name": "Espoo"}}]}
    warning = _check_area_name_matches(districts_raw, "Helsinki")
    assert warning is not None
    assert "Espoo" in warning
    assert "Helsinki" in warning


def test_no_area_element_returns_no_warning():
    districts_raw = {"elements": [{"type": "relation", "tags": {"name": "Some district"}}]}
    assert _check_area_name_matches(districts_raw, "Helsinki") is None
