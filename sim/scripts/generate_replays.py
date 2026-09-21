"""S8 CLI: regenerates every cached replay (docs/API.md "Replays") for all 8
`scenarios.library.PRESETS`, writing `sim/data/replays/<preset_id>.json` -- the committed cache
`GET /replays/{id}` serves so the demo never waits on a live solve. Must finish in well under 10
minutes (DoD): each preset runs its documented `current_practice_baseline` controller AND
`lumen_milp` once, sequentially, over that preset's full horizon.

    PY sim/scripts/generate_replays.py [--only preset_id ...]
"""

from __future__ import annotations

import argparse
import logging
import time

from lumen_sim.api.replay_compute import compute_replay
from lumen_sim.api.replays import write_cache
from lumen_sim.scenarios.library import PRESETS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only", nargs="*", default=None,
        help=f"regenerate only these preset ids (default: all {len(PRESETS)}); choices: {sorted(PRESETS)}",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="[%(name)s] %(message)s")

    preset_ids = args.only if args.only else sorted(PRESETS)
    unknown = [pid for pid in preset_ids if pid not in PRESETS]
    if unknown:
        raise SystemExit(f"unknown preset id(s): {unknown}; choices: {sorted(PRESETS)}")

    start = time.monotonic()
    for preset_id in preset_ids:
        preset_start = time.monotonic()
        payload = compute_replay(preset_id)
        write_cache(preset_id, payload)
        elapsed = time.monotonic() - preset_start
        deltas = payload["deltas"]
        print(
            f"  {preset_id}: {elapsed:5.1f}s  "
            f"avoided_unserved_value_eur={deltas['avoided_unserved_value_eur']:.0f}  "
            f"fuel_cost_eur={deltas['fuel_cost_eur']:.0f}  co2_kg={deltas['co2_kg']:.0f}"
        )

    total = time.monotonic() - start
    print(f"Regenerated {len(preset_ids)} replay(s) in {total:.1f}s -> sim/data/replays/")


if __name__ == "__main__":
    main()
