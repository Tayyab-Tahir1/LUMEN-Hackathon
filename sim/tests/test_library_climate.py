"""Unit tests for `scenarios.library_climate`'s three new presets (docs/briefs/S8-pilot-scenarios.md
item 5): `heatwave`, `dana_flood`, `interconnector_loss`. Against the real committed Valencia/
Tallinn packs, no fixtures."""

from __future__ import annotations

import pytest

from lumen_sim.data.loaders import load_city
from lumen_sim.engine.hazards import RestorationCurve
from lumen_sim.scenarios.assets import augment_with_synthetic_assets
from lumen_sim.scenarios.library_climate import PRESETS, dana_flood, heatwave, interconnector_loss


@pytest.fixture(scope="module")
def valencia():
    return augment_with_synthetic_assets(load_city("valencia"))


@pytest.fixture(scope="module")
def tallinn():
    return augment_with_synthetic_assets(load_city("tallinn"))


def test_presets_registry_has_all_three_new_ids():
    assert set(PRESETS) == {"heatwave", "dana_flood", "interconnector_loss"}


def test_heatwave_uses_valencias_own_design_hot_temperature(valencia):
    scenario = heatwave(valencia)
    assert set(scenario.weather_series_c) == {42.0}
    assert scenario.hazard_events[0].curve is RestorationCurve.STAGED


def test_heatwave_raises_for_a_city_with_no_climate_profile(valencia, monkeypatch):
    import lumen_sim.scenarios.library_climate as library_climate_module

    monkeypatch.setattr(library_climate_module, "city_meta", lambda _city_id: {})
    with pytest.raises(ValueError, match="design_hot_c"):
        heatwave(valencia)


def test_dana_flood_affects_the_southernmost_cells(valencia):
    scenario = dana_flood(valencia)
    affected = scenario.hazard_events[0].affected_cell_ids
    assert 0 < len(affected) < len(valencia.cells)
    southernmost_lat = min(c.centroid_lat for c in valencia.cells if c.id in affected)
    unaffected_lats = [c.centroid_lat for c in valencia.cells if c.id not in affected]
    if unaffected_lats:
        assert southernmost_lat <= min(unaffected_lats)


def test_dana_flood_restoration_is_staged_south_to_north(valencia):
    # S8 pilot fix round 2 item 6: on the real Valencia pack every affected cell falls inside one
    # district, so staging by district_id collapsed to a single, vacuously-staged restoration --
    # `>= 1` never caught that. Staging is now by latitude band, independent of district
    # boundaries, so this must see several stages, each strictly further north than the last.
    scenario = dana_flood(valencia)
    event = scenario.hazard_events[0]
    assert event.curve is RestorationCurve.STAGED
    assert len(event.stages) >= 3

    def max_lat(stage):
        return max(c.centroid_lat for c in valencia.cells if c.id in stage)

    def min_lat(stage):
        return min(c.centroid_lat for c in valencia.cells if c.id in stage)

    for earlier, later in zip(event.stages, event.stages[1:], strict=False):
        assert max_lat(earlier) <= min_lat(later)


def test_interconnector_loss_throttles_import_without_any_cell_hazard(valencia):
    scenario = interconnector_loss(valencia)
    assert scenario.hazard_events == ()
    assert scenario.grid_import_cap_kw is not None
    assert scenario.grid_import_cap_kw > 0


def test_interconnector_loss_uses_the_same_generalised_fraction_for_every_city(valencia, tallinn):
    from lumen_sim.scenarios.assets import citywide_demand_kw
    from lumen_sim.scenarios.library_climate import INTERCONNECTOR_LOSS_RETAINED_FRACTION

    for city in (valencia, tallinn):
        scenario = interconnector_loss(city)
        temp_c = scenario.weather_series_c[0]
        expected = INTERCONNECTOR_LOSS_RETAINED_FRACTION * citywide_demand_kw(city, temp_c)
        assert scenario.grid_import_cap_kw == pytest.approx(expected)
