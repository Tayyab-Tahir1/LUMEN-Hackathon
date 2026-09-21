"""Unit tests for `scenarios.applicability` (docs/briefs/S8-pilot-scenarios.md item 4): per-city
scenario applicability, temperature parameterisation, and city-specific titles."""

from __future__ import annotations

from lumen_sim.scenarios.applicability import (
    ApplicabilityError,
    check_applicability,
    evaluate,
    parameterise,
    parameterised_title,
    temperature_override_c,
)

TALLINN_META = {
    "id": "tallinn", "name": "Tallinn",
    "climate": {"design_cold_c": -25.0, "design_hot_c": 28.0},
    "energy_system": {"district_heating_share": 0.9, "interconnectors": ["EstLink 1", "EstLink 2"]},
}
HELSINKI_META = {
    "id": "helsinki", "name": "Helsinki",
    "climate": {"design_cold_c": -26.0, "design_hot_c": 30.0},
    "energy_system": {"district_heating_share": 0.9, "interconnectors": ["Fenno-Skan"]},
}
VALENCIA_META = {
    "id": "valencia", "name": "Valencia",
    "climate": {"design_cold_c": 2.0, "design_hot_c": 42.0},
    "energy_system": {"district_heating_share": 0.0, "interconnectors": ["INELFE"]},
}


def test_cold_snap_is_applicable_to_cold_cities_only():
    assert check_applicability("tallinn_coldsnap", TALLINN_META).applicable
    assert check_applicability("tallinn_coldsnap", HELSINKI_META).applicable
    result = check_applicability("tallinn_coldsnap", VALENCIA_META)
    assert not result.applicable
    assert "cold-climate" in result.reason


def test_heatwave_is_applicable_to_hot_cities_only():
    assert not check_applicability("heatwave", TALLINN_META).applicable
    assert not check_applicability("heatwave", HELSINKI_META).applicable
    assert check_applicability("heatwave", VALENCIA_META).applicable


def test_dana_flood_is_valencia_only():
    assert not check_applicability("dana_flood", TALLINN_META).applicable
    assert not check_applicability("dana_flood", HELSINKI_META).applicable
    assert check_applicability("dana_flood", VALENCIA_META).applicable


def test_estlink_import_cap_is_tallinn_only():
    assert check_applicability("estlink_import_cap", TALLINN_META).applicable
    assert not check_applicability("estlink_import_cap", HELSINKI_META).applicable
    assert not check_applicability("estlink_import_cap", VALENCIA_META).applicable


def test_interconnector_loss_is_applicable_everywhere():
    for meta in (TALLINN_META, HELSINKI_META, VALENCIA_META):
        assert check_applicability("interconnector_loss", meta).applicable


def test_storm_multiday_not_applicable_to_valencia():
    assert check_applicability("storm_multiday", TALLINN_META).applicable
    assert check_applicability("storm_multiday", HELSINKI_META).applicable
    result = check_applicability("storm_multiday", VALENCIA_META)
    assert not result.applicable
    assert "dana_flood" in result.reason


def test_chp_loss_requires_district_heating():
    assert check_applicability("chp_loss", TALLINN_META).applicable
    assert check_applicability("chp_loss", HELSINKI_META).applicable
    assert not check_applicability("chp_loss", VALENCIA_META).applicable


def test_unlisted_preset_is_always_applicable():
    result = check_applicability("some_future_preset_not_in_the_table", VALENCIA_META)
    assert result.applicable
    assert result.reason is None


def test_temperature_override_uses_the_citys_own_design_temperature():
    assert temperature_override_c("tallinn_coldsnap", "tallinn") == -25.0


def test_temperature_override_is_none_for_a_preset_with_no_override():
    assert temperature_override_c("valencia_blackout", "tallinn") is None


def test_temperature_override_is_none_for_heatwave_since_its_builder_self_parameterises():
    # library_climate.heatwave already reads design_hot_c off the running city itself.
    assert temperature_override_c("heatwave", "valencia") is None


def test_coldsnap_title_uses_this_citys_design_temperature():
    assert parameterise("tallinn_coldsnap", "tallinn").get("title") == "Cold snap (-25 °C)"


def test_evaluate_matches_check_applicability_via_city_id():
    applicable, reason = evaluate("tallinn_coldsnap", "tallinn")
    assert applicable is True
    assert reason is None
    applicable, reason = evaluate("tallinn_coldsnap", "valencia")
    assert applicable is False
    assert reason is not None


def test_parameterised_title_falls_back_to_default_when_no_override():
    assert parameterised_title("valencia_blackout", TALLINN_META, "Total blackout") == "Total blackout"


def test_applicability_error_carries_scenario_and_city_and_reason():
    err = ApplicabilityError("tallinn_coldsnap", "valencia", "not cold enough")
    assert err.scenario_id == "tallinn_coldsnap"
    assert err.city_id == "valencia"
    assert err.reason == "not cold enough"
