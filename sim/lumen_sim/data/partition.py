"""Grid-partitions a district polygon into resilience cells and links touching cells.

All geometry here is expected in a projected, metres-based CRS (callers reproject from WGS84
before calling `grid_partition` and reproject the resulting cell polygons back to WGS84 for
storage). Working in metres keeps the grid size, sliver-area threshold, and shared-boundary
length threshold meaningful.
"""

import hashlib
import logging
import math
import re
from typing import Any

import networkx as nx
import shapely.geometry
from shapely.strtree import STRtree

from lumen_sim.domain.cells import Cell, FeederEdge

logger = logging.getLogger(__name__)

GRID_SIZE_M = 1500.0
MIN_CELL_AREA_KM2 = 0.1
DEFAULT_FEEDER_CAP_KW = 4000.0
MIN_SHARED_BOUNDARY_M = 50.0
CROSS_COMPONENT_BUFFER_M = 1.0

GROUP_IDS: tuple[str, ...] = tuple(f"{group}.{sub}" for group in range(1, 7) for sub in (1, 2))

_CELL_LOCAL_INDEX_RE = re.compile(r"-c(\d+)$")


def grid_partition(
    district_id: str,
    polygon: shapely.geometry.base.BaseGeometry,
    *,
    grid_size_m: float = GRID_SIZE_M,
    min_area_km2: float = MIN_CELL_AREA_KM2,
) -> list[dict[str, Any]]:
    """Clip `polygon` (projected, metres) by a regular grid, dropping slivers below `min_area_km2`.

    Returns raw cell dicts with `polygon` and `centroid` as shapely geometries in the same CRS as
    the input; conversion to GeoJSON/lon-lat happens once the caller has reprojected them.
    """
    min_x, min_y, max_x, max_y = polygon.bounds
    n_cols = max(1, math.ceil((max_x - min_x) / grid_size_m))
    n_rows = max(1, math.ceil((max_y - min_y) / grid_size_m))

    cells: list[dict[str, Any]] = []
    index = 0
    for row in range(n_rows):
        for col in range(n_cols):
            x0 = min_x + col * grid_size_m
            y0 = min_y + row * grid_size_m
            grid_cell = shapely.geometry.box(x0, y0, x0 + grid_size_m, y0 + grid_size_m)
            clipped = polygon.intersection(grid_cell)
            if clipped.is_empty:
                continue
            area_km2 = clipped.area / 1_000_000
            if area_km2 < min_area_km2:
                continue
            cells.append(
                {
                    "id": f"{district_id}-c{index}",
                    "district_id": district_id,
                    "polygon": clipped,
                    "area_km2": area_km2,
                    "centroid": clipped.centroid,
                }
            )
            index += 1
    return cells


def _cell_local_index(cell_id: str) -> int:
    match = _CELL_LOCAL_INDEX_RE.search(cell_id)
    return int(match.group(1)) if match else 0


def assign_group_ids(cells: list[Cell]) -> list[Cell]:
    """Deterministically assigns a rotating-outage group id from a hash of (district, cell index).

    Row-major round-robin clusters neighbouring cells into the same group (an outage would then
    black out a whole contiguous patch instead of a scattered 1-in-12 share); hashing spreads
    adjacent cells across groups instead, while staying a pure function of stable inputs so a
    re-run reproduces the same assignment.
    """
    updated = []
    for cell in cells:
        local_index = _cell_local_index(cell.id)
        digest = hashlib.sha256(f"{cell.district_id}:{local_index}".encode()).hexdigest()
        group_index = int(digest, 16) % len(GROUP_IDS)
        updated.append(cell.model_copy(update={"group_id": GROUP_IDS[group_index]}))
    return updated


def _shared_boundary_length(
    a: shapely.geometry.base.BaseGeometry, b: shapely.geometry.base.BaseGeometry
) -> float:
    if not a.intersects(b):
        return 0.0
    shared = a.intersection(b)
    return shared.length


def build_edges(
    cell_ids: list[str],
    geometries: list[shapely.geometry.base.BaseGeometry],
    cap_kw: float = DEFAULT_FEEDER_CAP_KW,
    min_shared_boundary_m: float = MIN_SHARED_BOUNDARY_M,
) -> list[FeederEdge]:
    """Builds a symmetric feeder edge between every pair of cells sharing a real boundary.

    A corner-touch (zero-length intersection) does not count: only geometries sharing a boundary
    longer than `min_shared_boundary_m` are linked, so two cells that merely meet at a point are
    not treated as electrically adjacent.
    """
    edges: list[FeederEdge] = []
    for i, a_id in enumerate(cell_ids):
        for j in range(i + 1, len(cell_ids)):
            b_id = cell_ids[j]
            if _shared_boundary_length(geometries[i], geometries[j]) >= min_shared_boundary_m:
                edges.append(FeederEdge(a=a_id, b=b_id, cap_kw=cap_kw, energised=True))
                edges.append(FeederEdge(a=b_id, b=a_id, cap_kw=cap_kw, energised=True))
    return edges


def connect_components(
    cell_ids: list[str],
    geometries: list[shapely.geometry.base.BaseGeometry],
    edges: list[FeederEdge],
    cap_kw: float = DEFAULT_FEEDER_CAP_KW,
    buffer_m: float = CROSS_COMPONENT_BUFFER_M,
    min_shared_boundary_m: float = MIN_SHARED_BOUNDARY_M,
) -> list[FeederEdge]:
    """Bridges disconnected components caused by sub-metre gaps between independently-clipped
    district grids, by retrying adjacency with a small buffer tolerance.

    Two districts are partitioned independently (`grid_partition` runs per district), so their
    grids can leave a hairline gap along a shared administrative boundary even though the real
    feeder network is continuous there. A genuine geographic separation (e.g. an island) will not
    be bridged by a 1 m buffer and correctly remains its own component.
    """
    graph = nx.Graph()
    graph.add_nodes_from(cell_ids)
    graph.add_edges_from((e.a, e.b) for e in edges)
    components = list(nx.connected_components(graph))
    if len(components) <= 1:
        return edges

    component_of = {cid: idx for idx, comp in enumerate(components) for cid in comp}
    buffered = [geom.buffer(buffer_m) for geom in geometries]

    extra_edges: list[FeederEdge] = []
    for i, a_id in enumerate(cell_ids):
        for j in range(i + 1, len(cell_ids)):
            b_id = cell_ids[j]
            if component_of[a_id] == component_of[b_id]:
                continue
            if _shared_boundary_length(buffered[i], buffered[j]) >= min_shared_boundary_m:
                extra_edges.append(FeederEdge(a=a_id, b=b_id, cap_kw=cap_kw, energised=True))
                extra_edges.append(FeederEdge(a=b_id, b=a_id, cap_kw=cap_kw, energised=True))

    if extra_edges:
        logger.info(
            "connect_components: bridged %d cross-component cell pairs with a %.1fm buffer",
            len(extra_edges) // 2,
            buffer_m,
        )
    return edges + extra_edges


def assign_points_to_cells(
    points: list[shapely.geometry.Point],
    cell_geoms: list[shapely.geometry.base.BaseGeometry],
    max_snap_distance_m: float | None = None,
) -> list[int | None]:
    """Returns, for each point, the index of the containing cell, else the nearest cell.

    If `max_snap_distance_m` is set and the nearest cell is farther than that, the point is
    dropped (None) rather than force-snapped — this keeps points genuinely outside the city (or
    far outside every cell) from being silently attached to whatever cell happens to be closest.
    """
    if not cell_geoms:
        return [None] * len(points)
    tree = STRtree(cell_geoms)
    assignments: list[int | None] = []
    for point in points:
        candidates = tree.query(point, predicate="within")
        if len(candidates):
            assignments.append(int(candidates[0]))
            continue
        nearest = tree.nearest(point)
        if nearest is None:
            assignments.append(None)
            continue
        nearest_idx = int(nearest)
        if max_snap_distance_m is not None:
            distance = point.distance(cell_geoms[nearest_idx])
            if distance > max_snap_distance_m:
                assignments.append(None)
                continue
        assignments.append(nearest_idx)
    return assignments
