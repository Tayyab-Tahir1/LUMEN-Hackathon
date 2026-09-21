"""S8 incremental transport-hub fetch (docs/API.md "Transport hubs in the site registry"):
merging new OSM transport sites onto an existing committed snapshot without disturbing cells,
districts, population or any pre-existing site."""

from __future__ import annotations

from lumen_sim.data import transport_hubs
from lumen_sim.data.transport_hubs import TRANSPORT_TAGS, build_transport_query, merge_transport_sites
from lumen_sim.domain import Cell, City, District, Site, Tier

_EPSG = 32635  # UTM 35N, matches overpass.CITY_UTM_EPSG["tallinn"]


def _square_polygon(lon0: float, lat0: float, size: float = 0.02) -> dict:
    return {
        "type": "Polygon",
        "coordinates": [[
            [lon0, lat0], [lon0 + size, lat0], [lon0 + size, lat0 + size], [lon0, lat0 + size], [lon0, lat0],
        ]],
    }


def _cell(cell_id: str, lon0: float, lat0: float, site_ids: tuple[str, ...] = ()) -> Cell:
    return Cell(
        id=cell_id, district_id="d1", group_id="1.1", polygon=_square_polygon(lon0, lat0),
        centroid_lat=lat0 + 0.01, centroid_lon=lon0 + 0.01, population_estimate=1000,
        breaker_closed=True, energised=True, site_ids=site_ids,
    )


def _existing_site(site_id: str, cell_id: str, lon: float, lat: float) -> Site:
    return Site(
        id=site_id, name="Existing", tier=Tier.T3, kind="residential", lat=lat, lon=lon, cell_id=cell_id,
    )


def _base_city() -> City:
    cells = [_cell("c1", 24.70, 59.40, site_ids=("existing-1",)), _cell("c2", 24.80, 59.40)]
    sites = [_existing_site("existing-1", "c1", 24.705, 59.405)]
    return City(
        id="tallinn", name="Tallinn", bbox=(24.5, 59.3, 24.9, 59.5),
        districts=(District(id="d1", name="D1", cell_ids=("c1", "c2")),),
        cells=tuple(cells), sites=tuple(sites), edges=(),
    )


def _overpass_node(osm_id: int, lon: float, lat: float, tags: dict) -> dict:
    return {"type": "node", "id": osm_id, "lat": lat, "lon": lon, "tags": tags}


def test_build_transport_query_includes_every_tag():
    query = build_transport_query((24.5, 59.3, 24.9, 59.5))
    for key, value in TRANSPORT_TAGS:
        assert f'"{key}"="{value}"' in query


def test_merge_adds_new_transport_site_to_the_right_cell():
    city = _base_city()
    raw = {"elements": [_overpass_node(1, 24.705, 59.405, {"railway": "station", "name": "Test Station"})]}

    updated, report = merge_transport_sites(city, raw, _EPSG)

    assert report["fetched"] == 1
    assert report["added"] == 1
    assert report["already_present"] == 0
    assert report["dropped_unassignable"] == 0
    assert report["sites_per_kind"] == {"rail_station": 1}

    new_site = next(s for s in updated.sites if s.kind == "rail_station")
    assert new_site.cell_id == "c1"
    assert new_site.name == "Test Station"
    assert new_site.tier is Tier.T1
    c1 = next(c for c in updated.cells if c.id == "c1")
    assert new_site.id in c1.site_ids
    assert "existing-1" in c1.site_ids  # existing site untouched


def test_merge_ignores_non_transport_kinds():
    city = _base_city()
    raw = {"elements": [_overpass_node(2, 24.705, 59.405, {"amenity": "hospital"})]}
    updated, report = merge_transport_sites(city, raw, _EPSG)
    assert report["fetched"] == 0
    assert report["added"] == 0
    assert len(updated.sites) == len(city.sites)


def test_merge_is_idempotent_on_rerun():
    city = _base_city()
    raw = {"elements": [_overpass_node(3, 24.705, 59.405, {"amenity": "bus_station", "name": "Bus Hub"})]}

    once, _ = merge_transport_sites(city, raw, _EPSG)
    twice, report_twice = merge_transport_sites(once, raw, _EPSG)

    assert report_twice["added"] == 0
    assert report_twice["already_present"] == 1
    assert report_twice["reclassified"] == 0
    assert len(twice.sites) == len(once.sites)


def test_merge_reclassifies_a_stale_non_transport_site_in_place():
    # Regression: Tallinn's two real tram depot ways were already present as generic
    # kind="industrial" sites (the original pipeline's pre-existing landuse=industrial POI tag)
    # before depot=tram ever joined TRANSPORT_TAGS -- a rerun must update that site's kind/tier in
    # place, not silently skip it as "already present" while it stays misclassified.
    city = City(
        id="tallinn", name="Tallinn", bbox=(24.5, 59.3, 24.9, 59.5),
        districts=(District(id="d1", name="D1", cell_ids=("c1",)),),
        cells=(_cell("c1", 24.70, 59.40, site_ids=("osm-way-42",)),),
        sites=(
            Site(
                id="osm-way-42", name="Old Industrial Label", tier=Tier.T4, kind="industrial",
                lat=59.405, lon=24.705, cell_id="c1",
            ),
        ),
        edges=(),
    )
    raw = {"elements": [
        {"type": "way", "id": 42, "lat": 59.405, "lon": 24.705, "tags": {"depot": "tram", "name": "Kopli"}}
    ]}

    updated, report = merge_transport_sites(city, raw, _EPSG)

    assert report["fetched"] == 1
    assert report["added"] == 0
    assert report["already_present"] == 0
    assert report["reclassified"] == 1
    assert report["reclassified_per_kind"] == {"tram_depot": 1}
    assert len(updated.sites) == 1  # updated in place, no duplicate

    site = updated.sites[0]
    assert site.id == "osm-way-42"
    assert site.kind == "tram_depot"
    assert site.tier is Tier.T4
    assert site.name == "Kopli"
    assert site.cell_id == "c1"  # geometry/cell membership unchanged
    c1 = next(c for c in updated.cells if c.id == "c1")
    assert c1.site_ids == ("osm-way-42",)  # no new site_ids entry -- same site, same cell

    # Re-running against the now-reclassified city is a true no-op.
    twice, report_twice = merge_transport_sites(updated, raw, _EPSG)
    assert report_twice["reclassified"] == 0
    assert report_twice["already_present"] == 1
    assert len(twice.sites) == 1


def test_merge_drops_points_far_from_every_cell():
    city = _base_city()
    # Far outside both cells' 0.02deg squares (~2 degrees away, well past the 250m snap threshold).
    raw = {"elements": [_overpass_node(4, 26.0, 61.0, {"aeroway": "aerodrome", "name": "Far Airport"})]}
    updated, report = merge_transport_sites(city, raw, _EPSG)
    assert report["fetched"] == 1
    assert report["added"] == 0
    assert report["dropped_unassignable"] == 1
    assert len(updated.sites) == len(city.sites)


def test_merge_preserves_cells_districts_edges_and_population():
    city = _base_city()
    raw = {"elements": [_overpass_node(5, 24.705, 59.405, {"depot": "tram", "name": "Test Depot"})]}
    updated, _ = merge_transport_sites(city, raw, _EPSG)

    assert updated.districts == city.districts
    assert updated.edges == city.edges
    assert [c.population_estimate for c in updated.cells] == [c.population_estimate for c in city.cells]
    assert [c.group_id for c in updated.cells] == [c.group_id for c in city.cells]


def test_add_transport_hubs_unknown_city_raises():
    unknown_city = City(
        id="not-a-known-city", name="X", bbox=(0, 0, 1, 1),
        districts=(), cells=(), sites=(), edges=(),
    )
    try:
        transport_hubs.add_transport_hubs(unknown_city, from_cache=True)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_add_transport_hubs_from_cache_writes_snapshot(tmp_path, monkeypatch):
    from lumen_sim.data import snapshot_io

    monkeypatch.setattr(snapshot_io, "SNAPSHOT_DIR", tmp_path)

    def fake_load_from_cache(cache_path):
        tags = {"railway": "station", "name": "Cache Station"}
        return {"elements": [_overpass_node(6, 24.705, 59.405, tags)]}

    monkeypatch.setattr(transport_hubs, "load_from_cache", fake_load_from_cache)

    city = _base_city()
    report = transport_hubs.add_transport_hubs(city, from_cache=True)
    assert report["added"] == 1

    written_sites = (tmp_path / "tallinn" / "sites.geojson").read_text()
    assert "Cache Station" in written_sites
