import shapely.geometry
import shapely.ops

from lumen_sim.data.partition import (
    GROUP_IDS,
    assign_group_ids,
    assign_points_to_cells,
    build_edges,
    cap_population_density,
    connect_components,
    grid_partition,
)
from lumen_sim.domain.cells import Cell

# A district that grids exactly (2x2 cells of 1500m) so full coverage is expected.
EXACT_DISTRICT_POLYGON = shapely.geometry.box(0, 0, 3000, 3000)

# A 1550m x 1550m square district. With a 1500m grid this yields one full 1500x1500
# cell plus thin sliver strips (< 0.1 km^2) on two sides, so the sliver-drop rule has
# something to bite; coverage is necessarily reduced by the dropped sliver area.
SLIVER_DISTRICT_POLYGON = shapely.geometry.box(0, 0, 1550, 1550)


def _cell_dicts(polygon=EXACT_DISTRICT_POLYGON):
    return grid_partition("district-1", polygon, grid_size_m=1500.0, min_area_km2=0.1)


def _raw_to_cell(raw: dict) -> Cell:
    # These tests exercise grid/edge/group logic on synthetic local-coordinate polygons (not
    # real WGS84), so centroid_lat/lon (which validate a real lat/lon range) are dummy values.
    return Cell(
        id=raw["id"],
        district_id=raw["district_id"],
        group_id="1.1",
        polygon=shapely.geometry.mapping(raw["polygon"]),
        centroid_lat=0.0,
        centroid_lon=0.0,
        population_estimate=0,
        breaker_closed=True,
        energised=True,
        site_ids=[],
    )


def _make_cell(cell_id: str, polygon, district_id="district-1") -> Cell:
    return Cell(
        id=cell_id,
        district_id=district_id,
        group_id="1.1",
        polygon=shapely.geometry.mapping(polygon),
        centroid_lat=0.0,
        centroid_lon=0.0,
        population_estimate=0,
        breaker_closed=True,
        energised=True,
        site_ids=[],
    )


def test_cells_cover_the_district_within_tolerance():
    cells = _cell_dicts()
    union = shapely.ops.unary_union([c["polygon"] for c in cells])
    covered_fraction = union.intersection(EXACT_DISTRICT_POLYGON).area / EXACT_DISTRICT_POLYGON.area
    assert covered_fraction > 0.95


def test_no_sliver_cells_below_min_area():
    cells = _cell_dicts(SLIVER_DISTRICT_POLYGON)
    assert all(c["area_km2"] >= 0.1 for c in cells)
    # the sliver strips were genuinely dropped, not silently kept
    assert len(cells) == 1


def test_all_cells_belong_to_requested_district():
    cells = _cell_dicts()
    assert all(c["district_id"] == "district-1" for c in cells)


def test_group_ids_are_deterministic_and_valid():
    cells = [_make_cell(f"district-1-c{i}", shapely.geometry.box(i, 0, i + 1, 1)) for i in range(24)]
    assigned = assign_group_ids(cells)

    assert all(c.group_id in GROUP_IDS for c in assigned)

    assigned_again = assign_group_ids(cells)
    assert [c.group_id for c in assigned_again] == [c.group_id for c in assigned]


def test_group_ids_cover_all_groups_over_a_large_sample():
    cells = [_make_cell(f"district-1-c{i}", shapely.geometry.box(i, 0, i + 1, 1)) for i in range(300)]
    assigned = assign_group_ids(cells)
    assert {c.group_id for c in assigned} == set(GROUP_IDS)


def test_adjacent_cells_rarely_share_a_group():
    raw_cells = grid_partition("district-1", shapely.geometry.box(0, 0, 15000, 15000), grid_size_m=1500.0)
    cells = assign_group_ids([_raw_to_cell(c) for c in raw_cells])
    geoms = [shapely.geometry.shape(c.polygon) for c in cells]
    edges = build_edges([c.id for c in cells], geoms)
    group_by_id = {c.id: c.group_id for c in cells}

    undirected_pairs = {(e.a, e.b) if e.a < e.b else (e.b, e.a) for e in edges}
    same_group_count = sum(1 for a, b in undirected_pairs if group_by_id[a] == group_by_id[b])

    assert same_group_count / len(undirected_pairs) < 0.20


def test_edges_only_between_cells_sharing_a_real_boundary():
    left = shapely.geometry.box(0, 0, 1, 1)
    right = shapely.geometry.box(1, 0, 2, 1)
    far = shapely.geometry.box(10, 0, 11, 1)

    edges = build_edges(["left", "right", "far"], [left, right, far], min_shared_boundary_m=0.5)
    pairs = {frozenset((e.a, e.b)) for e in edges}

    assert frozenset(("left", "right")) in pairs
    assert frozenset(("left", "far")) not in pairs
    assert frozenset(("right", "far")) not in pairs


def test_corner_touching_cells_produce_no_edge():
    a = shapely.geometry.box(0, 0, 1, 1)
    b = shapely.geometry.box(1, 1, 2, 2)

    edges = build_edges(["a", "b"], [a, b], min_shared_boundary_m=0.5)

    assert edges == []


def test_edges_are_symmetric_and_capped():
    left = shapely.geometry.box(0, 0, 1, 1)
    right = shapely.geometry.box(1, 0, 2, 1)

    edges = build_edges(["left", "right"], [left, right], cap_kw=4000.0, min_shared_boundary_m=0.5)
    directions = {(e.a, e.b) for e in edges}

    assert ("left", "right") in directions
    assert ("right", "left") in directions
    assert all(e.cap_kw == 4000.0 and e.energised for e in edges)


def test_connect_components_bridges_near_touching_cross_district_cells():
    # A 0.5m gap simulates two independently-clipped district grids that don't quite
    # align along their shared administrative boundary.
    a = shapely.geometry.box(0, 0, 1500, 1500)
    b = shapely.geometry.box(1500.5, 0, 3000.5, 1500)
    ids = ["a", "b"]
    geoms = [a, b]

    edges = build_edges(ids, geoms, min_shared_boundary_m=50.0)
    assert edges == []

    bridged = connect_components(ids, geoms, edges, buffer_m=1.0, min_shared_boundary_m=50.0)
    directions = {(e.a, e.b) for e in bridged}
    assert ("a", "b") in directions
    assert ("b", "a") in directions


def test_connect_components_leaves_genuinely_separate_geometry_alone():
    # A real 5km gap (e.g. an island) must not be bridged by a 1m buffer tolerance.
    a = shapely.geometry.box(0, 0, 1500, 1500)
    b = shapely.geometry.box(6500, 0, 8000, 1500)
    edges: list = []

    bridged = connect_components(["a", "b"], [a, b], edges, buffer_m=1.0, min_shared_boundary_m=50.0)

    assert bridged == []


def test_assign_points_to_cells_inside_boundary_and_far():
    cell_a = shapely.geometry.box(0, 0, 10, 10)
    cell_b = shapely.geometry.box(10, 0, 20, 10)
    geoms = [cell_a, cell_b]

    inside_point = shapely.geometry.Point(5, 5)
    boundary_point = shapely.geometry.Point(10, 5)
    far_point = shapely.geometry.Point(10_000, 10_000)

    assignments = assign_points_to_cells(
        [inside_point, boundary_point, far_point], geoms, max_snap_distance_m=250.0
    )

    assert assignments[0] == 0
    assert assignments[1] in (0, 1)
    assert assignments[2] is None


def test_cap_population_density_leaves_cells_under_cap_unchanged():
    result = cap_population_density(
        populations=[1000, 2000], areas_km2=[1.0, 1.0], district_ids=["d", "d"], max_density_per_km2=15_000
    )
    assert result == [1000, 2000]


def test_cap_population_density_caps_and_redistributes_within_district():
    # cell 0 is over cap (30000 people / 1.5 km2 = 20000/km2 > 15000/km2 cap -> cap at 22500);
    # the 7500 excess must move to cell 1 (same district), leaving the city/district total intact.
    result = cap_population_density(
        populations=[30_000, 5_000], areas_km2=[1.5, 10.0], district_ids=["pirita", "pirita"],
        max_density_per_km2=15_000,
    )
    assert result[0] == 22_500
    assert result[1] == 5_000 + 7_500
    assert sum(result) == 35_000


def test_cap_population_density_does_not_move_population_across_districts():
    result = cap_population_density(
        populations=[30_000, 5_000], areas_km2=[1.5, 10.0], district_ids=["pirita", "kesklinna"],
        max_density_per_km2=15_000,
    )
    # no room in pirita alone -> excess stays on the capped cell rather than crossing districts
    assert result[0] == 30_000
    assert result[1] == 5_000


def test_cap_population_density_is_exactly_conserving_even_with_rounding_remainders():
    # excess=100 split across 3 recipients in proportion 1:1:1 -> 33.33 each; naive rounding
    # (33, 33, 33) would silently lose 1 person. Largest-remainder must place it deterministically.
    populations = [10_100, 100, 100, 100]
    areas_km2 = [1.0, 1.0, 1.0, 1.0]
    district_ids = ["d", "d", "d", "d"]
    result = cap_population_density(populations, areas_km2, district_ids, max_density_per_km2=10_000)
    assert sum(result) == sum(populations)
    assert result[0] == 10_000


def test_cap_population_density_is_deterministic():
    populations = [10_100, 100, 100, 100]
    areas_km2 = [1.0, 1.0, 1.0, 1.0]
    district_ids = ["d", "d", "d", "d"]
    first = cap_population_density(populations, areas_km2, district_ids, max_density_per_km2=10_000)
    second = cap_population_density(populations, areas_km2, district_ids, max_density_per_km2=10_000)
    assert first == second


def test_assign_points_to_cells_without_distance_limit_snaps_to_nearest():
    cell_a = shapely.geometry.box(0, 0, 10, 10)
    far_point = shapely.geometry.Point(1000, 1000)

    assignments = assign_points_to_cells([far_point], [cell_a], max_snap_distance_m=None)

    assert assignments == [0]
