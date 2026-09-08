import json

import pytest
from pydantic import ValidationError

from lumen_sim.domain import (
    Cell,
    City,
    District,
    FeederEdge,
    Site,
    Tier,
)


def make_site(**overrides) -> Site:
    fields = dict(
        id="site-1",
        name="Test Hospital",
        tier=Tier.T0,
        kind="hospital",
        lat=59.437,
        lon=24.7536,
        cell_id="cell-1",
    )
    fields.update(overrides)
    return Site(**fields)


def test_site_accepts_valid_fields():
    site = make_site()
    assert site.tier is Tier.T0
    assert site.opaque is False


def test_site_rejects_invalid_tier():
    with pytest.raises(ValidationError):
        make_site(tier="NOT_A_TIER")


def test_site_rejects_negative_backup_genset_kw():
    with pytest.raises(ValidationError):
        make_site(backup_genset_kw=-5)


def test_site_rejects_negative_backup_fuel_hours():
    with pytest.raises(ValidationError):
        make_site(backup_fuel_hours=-1)


def test_site_rejects_negative_floor_area():
    with pytest.raises(ValidationError):
        make_site(floor_area_m2=-10)


def test_site_is_frozen():
    site = make_site()
    with pytest.raises(ValidationError):
        site.tier = Tier.T4


SQUARE_POLYGON = {"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}


def make_cell(**overrides) -> Cell:
    fields = dict(
        id="cell-1",
        district_id="district-1",
        group_id="3.2",
        polygon=SQUARE_POLYGON,
        centroid_lat=0.5,
        centroid_lon=0.5,
        population_estimate=1200,
        breaker_closed=True,
        energised=True,
        site_ids=["site-1"],
    )
    fields.update(overrides)
    return Cell(**fields)


def test_cell_rejects_negative_population():
    with pytest.raises(ValidationError):
        make_cell(population_estimate=-1)


def test_cell_site_ids_are_immutable_tuple():
    cell = make_cell()
    assert cell.site_ids == ("site-1",)
    with pytest.raises((TypeError, AttributeError)):
        cell.site_ids.append("site-2")


def test_feeder_edge_rejects_negative_cap_kw():
    with pytest.raises(ValidationError):
        FeederEdge(a="cell-1", b="cell-2", cap_kw=-100, energised=True)


def test_district_carries_polygon_and_tuple_cell_ids():
    district = District(id="district-1", name="Kesklinn", polygon=SQUARE_POLYGON, cell_ids=["cell-1"])
    assert district.cell_ids == ("cell-1",)
    assert district.polygon == SQUARE_POLYGON


def test_city_round_trips_through_json():
    site = make_site()
    cell = make_cell()
    district = District(id="district-1", name="Kesklinn", polygon=SQUARE_POLYGON, cell_ids=["cell-1"])
    edge = FeederEdge(a="cell-1", b="cell-2", cap_kw=4000, energised=True)
    city = City(
        id="tallinn",
        name="Tallinn",
        bbox=(24.55, 59.35, 24.95, 59.50),
        districts=[district],
        cells=[cell],
        sites=[site],
        edges=[edge],
    )

    raw = city.model_dump_json()
    restored = City.model_validate(json.loads(raw))

    assert restored == city
    assert restored.sites[0].tier is Tier.T0
    assert isinstance(restored.districts, tuple)
    assert isinstance(restored.cells, tuple)
    assert isinstance(restored.sites, tuple)
    assert isinstance(restored.edges, tuple)
