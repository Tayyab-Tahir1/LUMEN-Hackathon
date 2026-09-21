"""S8 CLI: adds transport-hub sites (airport, port, rail_station, bus, tram_depot) to a
committed city snapshot without re-running the full OSM pipeline (docs/API.md "Transport hubs in
the site registry").

    PY sim/scripts/add_transport_hubs.py --city tallinn [--from-cache]
"""

from __future__ import annotations

import argparse
import logging

from lumen_sim.data.loaders import load_city
from lumen_sim.data.transport_hubs import add_transport_hubs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", required=True, help="city id, e.g. 'tallinn'")
    parser.add_argument(
        "--from-cache", action="store_true",
        help="replay from sim/data/cache/<city>/transport_hubs.json, no network call",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")

    city = load_city(args.city)
    report = add_transport_hubs(city, from_cache=args.from_cache)

    print(f"Transport hubs merged for {args.city}{' (from cache)' if args.from_cache else ''}:")
    print(f"  fetched (transport-kind elements): {report['fetched']}")
    print(f"  already present (idempotent rerun): {report['already_present']}")
    print(f"  added: {report['added']}")
    print(f"  reclassified (stale non-transport kind updated in place): {report['reclassified']}")
    print(f"  dropped (unassignable, >250m from any cell): {report['dropped_unassignable']}")
    print(f"  added per kind: {report['sites_per_kind']}")
    print(f"  reclassified per kind: {report['reclassified_per_kind']}")


if __name__ == "__main__":
    main()
