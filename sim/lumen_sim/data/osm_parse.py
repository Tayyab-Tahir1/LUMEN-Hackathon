"""Turns raw Overpass JSON into plain Python structures (no geometry algorithms beyond
reassembling a relation's member ways into a polygon, which is intrinsic to parsing `out geom`).
"""

import logging
import re
from typing import Any

import shapely.geometry
import shapely.ops

from lumen_sim.data.tier_map import classify_tags

logger = logging.getLogger(__name__)

_TRANSLITERATE = str.maketrans({"õ": "o", "ä": "a", "ö": "o", "ü": "u", "š": "s", "ž": "z"})


def slugify(name: str) -> str:
    ascii_name = name.lower().translate(_TRANSLITERATE)
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    return slug or "unknown"


def relation_to_polygon(relation: dict[str, Any]) -> shapely.geometry.base.BaseGeometry | None:
    """Reconstructs a (multi)polygon from an Overpass `out geom` relation's member ways."""
    outer_lines: list[shapely.geometry.LineString] = []
    inner_lines: list[shapely.geometry.LineString] = []
    for member in relation.get("members", []):
        geometry = member.get("geometry")
        if not geometry or len(geometry) < 2:
            continue
        line = shapely.geometry.LineString([(pt["lon"], pt["lat"]) for pt in geometry])
        (inner_lines if member.get("role") == "inner" else outer_lines).append(line)

    if not outer_lines:
        return None

    outer_polys = list(shapely.ops.polygonize(shapely.ops.linemerge(outer_lines)))
    if not outer_polys:
        return None
    polygon = shapely.ops.unary_union(outer_polys)

    if inner_lines:
        inner_polys = list(shapely.ops.polygonize(shapely.ops.linemerge(inner_lines)))
        if inner_polys:
            polygon = polygon.difference(shapely.ops.unary_union(inner_polys))
    return polygon


def parse_districts(
    raw: dict[str, Any], name_suffix: str
) -> list[tuple[str, str, shapely.geometry.base.BaseGeometry]]:
    """Parses admin_level=9 relations, keeping only official city districts (name ending in
    `name_suffix`, e.g. "linnaosa" for Tallinn).

    A bbox query at this admin level also returns neighbouring municipalities' villages and
    boroughs that happen to intersect the bbox; those are not city districts and are filtered out.
    """
    districts: list[tuple[str, str, shapely.geometry.base.BaseGeometry]] = []
    seen_ids: set[str] = set()
    for element in raw.get("elements", []):
        if element.get("type") != "relation":
            continue
        raw_name = element.get("tags", {}).get("name", "")
        if name_suffix.lower() not in raw_name.lower():
            continue
        polygon = relation_to_polygon(element)
        if polygon is None or polygon.is_empty:
            logger.warning(
                "district relation %s ('%s') has no usable polygon geometry", element.get("id"), raw_name
            )
            continue
        name = re.sub(rf"\s*{re.escape(name_suffix)}\s*$", "", raw_name, flags=re.IGNORECASE).strip()
        name = name or raw_name
        district_id = slugify(name)
        if district_id in seen_ids:
            district_id = f"{district_id}-{element['id']}"
        seen_ids.add(district_id)
        districts.append((district_id, name, polygon))
    return districts


def element_point(element: dict[str, Any]) -> tuple[float, float] | None:
    if "lat" in element and "lon" in element:
        return element["lon"], element["lat"]
    center = element.get("center")
    if center:
        return center["lon"], center["lat"]
    return None


def parse_poi_sites(raw: dict[str, Any]) -> list[dict[str, Any]]:
    kind_counters: dict[str, int] = {}
    raw_sites: list[dict[str, Any]] = []
    for element in raw.get("elements", []):
        tags = element.get("tags", {})
        point = element_point(element)
        if point is None:
            continue
        classification = classify_tags(tags)
        if classification is None:
            continue

        if classification.opaque:
            name = "Restricted defence site"
        else:
            kind_counters[classification.kind] = kind_counters.get(classification.kind, 0) + 1
            label = classification.kind.replace("_", " ").title()
            name = tags.get("name") or f"{label} {kind_counters[classification.kind]}"

        raw_sites.append(
            {
                "id": f"osm-{element['type']}-{element['id']}",
                "name": name,
                "tier": classification.tier,
                "kind": classification.kind,
                "opaque": classification.opaque,
                "lon": point[0],
                "lat": point[1],
            }
        )
    return raw_sites


def parse_building_points(raw: dict[str, Any]) -> list[tuple[float, float]]:
    points = []
    for element in raw.get("elements", []):
        point = element_point(element)
        if point is not None:
            points.append(point)
    return points
