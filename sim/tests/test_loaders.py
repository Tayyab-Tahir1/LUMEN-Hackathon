import networkx as nx
import pytest
import shapely.geometry

from lumen_sim.data.loaders import load_city
from lumen_sim.domain.tiers import Tier


def test_load_city_tallinn_meets_minimum_coverage():
    city = load_city("tallinn")

    assert city.id == "tallinn"
    assert len(city.districts) >= 8
    assert len(city.cells) >= 40

    hospitals = [s for s in city.sites if s.tier is Tier.T0 and s.kind == "hospital"]
    assert len(hospitals) >= 1

    cell_ids = {c.id for c in city.cells}
    assert all(s.cell_id in cell_ids for s in city.sites)

    edge_count_by_cell: dict[str, int] = {c.id: 0 for c in city.cells}
    for edge in city.edges:
        edge_count_by_cell[edge.a] += 1
        edge_count_by_cell[edge.b] += 1
    assert all(count >= 1 for count in edge_count_by_cell.values())


def test_load_city_is_deterministic_across_calls():
    first = load_city("tallinn")
    second = load_city("tallinn")
    assert first == second


def test_load_city_unknown_raises():
    with pytest.raises(FileNotFoundError):
        load_city("nonexistent-city")


def test_load_city_every_site_lies_inside_its_assigned_cell():
    # A site may legitimately be snapped to the nearest cell up to SITE_MAX_SNAP_DISTANCE_M
    # (250m, see overpass.py) when it falls in a dropped-sliver gap between cells; ~0.0026
    # degrees is a generous bound on that at Tallinn's latitude (real scrambles, like the fixed
    # cells.sort()-after-assignment bug, put sites many km/degrees from their cell, not ~250m).
    max_degrees_tolerance = 0.0026
    city = load_city("tallinn")
    cell_by_id = {c.id: shapely.geometry.shape(c.polygon) for c in city.cells}

    for site in city.sites:
        cell_polygon = cell_by_id[site.cell_id]
        point = shapely.geometry.Point(site.lon, site.lat)
        assert cell_polygon.covers(point) or cell_polygon.distance(point) < max_degrees_tolerance, (
            f"site {site.id} at ({site.lon}, {site.lat}) is not inside its assigned "
            f"cell {site.cell_id}"
        )


def test_load_city_feeder_graph_has_at_most_two_components_and_haabersti_is_connected():
    city = load_city("tallinn")
    graph = nx.Graph()
    graph.add_nodes_from(c.id for c in city.cells)
    graph.add_edges_from((e.a, e.b) for e in city.edges)

    components = list(nx.connected_components(graph))
    assert len(components) <= 2

    haabersti_district = next(d for d in city.districts if d.id == "haabersti")
    haabersti_cell_ids = set(haabersti_district.cell_ids)
    non_haabersti_cell_ids = {c.id for c in city.cells} - haabersti_cell_ids

    haabersti_component = next(comp for comp in components if comp & haabersti_cell_ids)
    assert haabersti_component & non_haabersti_cell_ids, "Haabersti is isolated from the rest of the graph"
