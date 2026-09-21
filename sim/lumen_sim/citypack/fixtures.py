"""A tiny synthetic Overpass-shaped fixture for `--offline-fixture` mode: lets `init_city.py` and
tests build a runnable (if unrealistic) city pack with no network access at all -- e.g. a
demo/workshop venue with no internet, or a fast offline check of the citypack pipeline end to end.

Four square "districts" tile the bbox; each gets one hospital, one school, one supermarket, one
charging station, and a small grid of residential-building points so population/tiering/edges all
have something real to compute over (not zeros everywhere).
"""

from __future__ import annotations

from typing import Any

_BUILDING_GRID_HALF_STEPS = 2  # -2..2 in each axis -> 5x5 = 25 buildings per district


def synthetic_raw(
    bbox: tuple[float, float, float, float],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    min_lon, min_lat, max_lon, max_lat = bbox
    half_w, half_h = (max_lon - min_lon) / 4, (max_lat - min_lat) / 4
    quadrant_centres = [
        (min_lon + half_w, min_lat + half_h),
        (max_lon - half_w, min_lat + half_h),
        (min_lon + half_w, max_lat - half_h),
        (max_lon - half_w, max_lat - half_h),
    ]

    districts_elements: list[dict[str, Any]] = []
    poi_elements: list[dict[str, Any]] = []
    buildings_elements: list[dict[str, Any]] = []
    poi_id = 1
    building_id = 100

    for i, (qx, qy) in enumerate(quadrant_centres):
        ring = [
            {"lat": qy - half_h, "lon": qx - half_w},
            {"lat": qy - half_h, "lon": qx + half_w},
            {"lat": qy + half_h, "lon": qx + half_w},
            {"lat": qy + half_h, "lon": qx - half_w},
            {"lat": qy - half_h, "lon": qx - half_w},
        ]
        districts_elements.append(
            {
                "type": "relation",
                "id": 900_000 + i,
                "tags": {"name": f"Fixture District {i + 1}", "boundary": "administrative"},
                "members": [{"type": "way", "role": "outer", "geometry": ring}],
            }
        )

        for kind_tags, dx, dy in (
            ({"amenity": "hospital", "name": f"Fixture Hospital {i + 1}"}, 0.0, 0.0),
            ({"amenity": "school", "name": f"Fixture School {i + 1}"}, half_w * 0.3, half_h * 0.3),
            ({"shop": "supermarket", "name": f"Fixture Market {i + 1}"}, -half_w * 0.3, -half_h * 0.3),
            (
                {"amenity": "charging_station", "name": f"Fixture Charger {i + 1}"},
                half_w * 0.3, -half_h * 0.3,
            ),
        ):
            poi_elements.append(
                {"type": "node", "id": poi_id, "lat": qy + dy, "lon": qx + dx, "tags": kind_tags}
            )
            poi_id += 1

        for dx in range(-_BUILDING_GRID_HALF_STEPS, _BUILDING_GRID_HALF_STEPS + 1):
            for dy in range(-_BUILDING_GRID_HALF_STEPS, _BUILDING_GRID_HALF_STEPS + 1):
                lon = qx + dx * (half_w / (2 * _BUILDING_GRID_HALF_STEPS + 2))
                lat = qy + dy * (half_h / (2 * _BUILDING_GRID_HALF_STEPS + 2))
                buildings_elements.append(
                    {
                        "type": "way",
                        "id": building_id,
                        "center": {"lat": lat, "lon": lon},
                        "tags": {"building": "residential"},
                    }
                )
                building_id += 1

    return (
        {"elements": districts_elements},
        {"elements": poi_elements},
        {"elements": buildings_elements},
    )
