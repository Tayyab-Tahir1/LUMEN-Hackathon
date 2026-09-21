"""City-pack CLI (docs/briefs/S8-lumen-pilot.md):

    PY sim/scripts/init_city.py <city_id> [--name] [--bbox min_lon,min_lat,max_lon,max_lat]
        [--epsg] [--admin-level] [--municipality-admin-level] [--target-population] [--timezone]
        [--tso] [--from-cache] [--offline-fixture]

Builds a full Lumen city twin from OSM into `sim/data/<city_id>/`, using the same pipeline as
Tallinn (`lumen_sim.data.overpass`) generalised by `lumen_sim.citypack.build`. Prints a run report
(districts/cells/sites per tier, population, warnings) to stdout; the committed snapshot files are
the only output that matters afterward -- `lumen_sim.data.loaders.load_city(<city_id>)` reads them
exactly like Tallinn's.

Known cities (`lumen_sim.citypack.registry.KNOWN_CITIES`) fill in bbox/EPSG/population/etc. from
just a city id, e.g. `init_city.py helsinki`; anything else needs `--bbox`, `--epsg` and
`--target-population` spelled out explicitly. `--offline-fixture` needs none of that -- it builds
a tiny synthetic pack with no network access at all, for a demo venue with no internet or a fast
sanity check of the pipeline.
"""

from __future__ import annotations

import argparse
import logging

from lumen_sim.citypack.build import build_city_pack
from lumen_sim.citypack.registry import KNOWN_CITIES


def _parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [p.strip() for p in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--bbox must be 'min_lon,min_lat,max_lon,max_lat'")
    try:
        min_lon, min_lat, max_lon, max_lat = (float(p) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"--bbox values must be numbers: {exc}") from exc
    return (min_lon, min_lat, max_lon, max_lat)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build a Lumen city pack from OSM (or an offline fixture).")
    parser.add_argument("city_id", help="short id, e.g. 'helsinki' -- also the sim/data/<city_id>/ dirname")
    parser.add_argument("--name", help="display name (default: registry entry's, else city_id.title())")
    parser.add_argument("--bbox", type=_parse_bbox, help="min_lon,min_lat,max_lon,max_lat")
    parser.add_argument("--epsg", type=int, help="projected CRS EPSG code for this city's UTM zone")
    parser.add_argument(
        "--admin-level", type=int, default=None, help="OSM admin_level of the district relations (default 9)"
    )
    parser.add_argument(
        "--municipality-admin-level", type=int, default=None,
        help="OSM admin_level of the is_in() municipality boundary districts are scoped inside (default 8)",
    )
    parser.add_argument(
        "--target-population", type=int,
        help="citywide population the building-count multiplier calibrates to",
    )
    parser.add_argument("--timezone", default=None, help="IANA timezone, e.g. Europe/Helsinki (default UTC)")
    parser.add_argument("--tso", default=None, help="transmission system operator name")
    parser.add_argument(
        "--from-cache", action="store_true", help="replay from sim/data/cache/<city_id>/, no network"
    )
    parser.add_argument(
        "--offline-fixture", action="store_true", help="build a tiny synthetic pack, no network at all"
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    registry_entry = KNOWN_CITIES.get(args.city_id)
    missing_for_new_city = args.bbox is None or args.epsg is None or args.target_population is None
    if registry_entry is None and not args.offline_fixture and missing_for_new_city:
        parser.error(
            f"'{args.city_id}' is not a known city ({sorted(KNOWN_CITIES)}); --bbox, --epsg and "
            "--target-population are required to build a new one"
        )

    name = args.name or (registry_entry.name if registry_entry else args.city_id.title())
    bbox = args.bbox or (registry_entry.bbox if registry_entry else (0.0, 0.0, 0.02, 0.02))
    epsg = args.epsg or (registry_entry.epsg if registry_entry else 32635)
    admin_level = args.admin_level if args.admin_level is not None else (
        registry_entry.admin_level if registry_entry else 9
    )
    municipality_admin_level = (
        args.municipality_admin_level if args.municipality_admin_level is not None
        else (registry_entry.municipality_admin_level if registry_entry else 8)
    )
    target_population = args.target_population or (
        registry_entry.target_population if registry_entry else 1_000
    )
    timezone = args.timezone or (registry_entry.timezone if registry_entry else "UTC")
    tso = args.tso or (registry_entry.tso if registry_entry else None)
    climate = registry_entry.climate if registry_entry else None
    energy_system = registry_entry.energy_system if registry_entry else None

    logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")
    report = build_city_pack(
        city_id=args.city_id,
        name=name,
        bbox=bbox,
        epsg=epsg,
        admin_level=admin_level,
        municipality_admin_level=municipality_admin_level,
        target_population=target_population,
        timezone=timezone,
        tso=tso,
        climate=climate,
        energy_system=energy_system,
        from_cache=args.from_cache,
        offline_fixture=args.offline_fixture,
    )
    _print_report(args.city_id, report, from_cache=args.from_cache, offline_fixture=args.offline_fixture)


# Reference anchor for the rough per-tick estimate below (docs/DATA.md "MILP solve time by city",
# fix round 1 Phase B closer #2): Helsinki, 406 cells, 288-tick full-horizon `lumen_milp` run
# through the real API, 456.6s wall time. A linear cells-x-ticks scaling from one real data point on
# one machine -- explicitly not a guarantee, just enough to flag a pack that is much bigger than
# anything solved here so far before someone waits on it unknowingly.
_MILP_REFERENCE_CELLS = 406
_MILP_REFERENCE_S_PER_TICK = 456.6 / 288
_LARGE_PACK_CELL_THRESHOLD = 600  # comfortably above every pack built for this brief


def _print_report(city_id: str, report: dict, *, from_cache: bool, offline_fixture: bool) -> None:
    mode = " (offline fixture)" if offline_fixture else " (from cache)" if from_cache else ""
    print(f"City pack built for {city_id}{mode}:")
    print(f"  districts: {report['districts']}")
    print(
        f"  cells: {report['cells']} "
        f"(edges: {report['edges']}, graph components: {report['graph_components']})"
    )
    if report["cells"] > _LARGE_PACK_CELL_THRESHOLD:
        scaled_s_per_tick = _MILP_REFERENCE_S_PER_TICK * (report["cells"] / _MILP_REFERENCE_CELLS)
        print(
            f"  note: {report['cells']} cells is bigger than any pack `lumen_milp` has solved so "
            f"far (Helsinki, {_MILP_REFERENCE_CELLS} cells, ~{_MILP_REFERENCE_S_PER_TICK:.1f}s/tick) "
            f"-- a full-horizon run here could cost roughly ~{scaled_s_per_tick:.1f}s/tick (a rough "
            "linear estimate, not measured). If that is too slow, a coarser "
            "`data.partition.grid_partition(..., grid_size_m=...)` (default 1500m) trades cell "
            "count for solve time -- see docs/DATA.md's 'MILP solve time by city' note."
        )
    print(f"  sites: {report['sites']} (chargers: {report['chargers']})")
    print(f"  sites per tier: {report['sites_per_tier']}")
    print(f"  sites per kind: {report['sites_per_kind']}")
    print(f"  sites dropped out-of-city: {report['sites_dropped_out_of_city']}")
    print(f"  sites dropped unassignable: {report['sites_dropped_unassignable']}")
    print(
        f"  population total: {report['population_total']} "
        f"(clipped cells: {report['population_clipped_cells']}, "
        f"density-capped: {report['population_density_capped_cells']})"
    )
    for warning in report["warnings"]:
        print(f"  WARNING: {warning}")
    if not report["warnings"]:
        print("  warnings: none")


if __name__ == "__main__":
    main()
