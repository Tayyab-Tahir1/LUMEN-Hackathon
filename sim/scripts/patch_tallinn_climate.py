"""S8 pilot round 3 CLI: patches `climate`/`energy_system` onto Tallinn's committed `city.json`
(docs/briefs/S8-pilot-scenarios.md item 1). Helsinki/Valencia get this from `citypack.registry.
CityConfig` at pack-build time (`citypack.build._patch_city_meta`); Tallinn's pack predates that
registry, so this one-off script does the same patch directly against the already-committed pack,
without re-running the OSM pipeline. Idempotent -- rerunning overwrites with the same values.

    PY sim/scripts/patch_tallinn_climate.py

Values match the pre-existing `synth_loads.py` constants exactly (docs/DATA.md "S8 pilot round 3":
Tallinn's numbers are unchanged by this round, only surfaced onto `city.json` too).
"""

from __future__ import annotations

import json

from lumen_sim.data.snapshot_io import SNAPSHOT_DIR

CLIMATE = {
    "design_cold_c": -25.0,
    "design_hot_c": 28.0,
    "koppen": "Dfb",
    "source": (
        "design_cold_c: matches this twin's existing tallinn_coldsnap preset "
        "(scenarios/base.py COLDSNAP_TEMP_C, unchanged this round -- Tallinn keeps today's values "
        "exactly per the brief). design_hot_c: documented assumption (a moderate summer design "
        "day; Tallinn's all-time recorded high is higher (~34-35 C, EMHI), but that is an extreme "
        "record, not a repeated design condition, consistent with how design_hot_c is used for "
        "Helsinki/Valencia in this profile). koppen: Estonia/Tallinn Dfb (warm-summer humid "
        "continental) is standard reference knowledge."
    ),
}

ENERGY_SYSTEM = {
    "district_heating_share": 0.9,
    "electric_heating_share": 0.15,
    "cooling_penetration": {"hospital": 0.9, "supermarket": 0.95, "telecom": 1.0, "residential": 0.05},
    "interconnectors": ["EstLink 1", "EstLink 2"],
    "tso": "Elering",
    "typical_peak_season": "winter",
    "source": (
        'Matches this twin\'s existing synth_loads.py constants exactly '
        '(ELEC_HEAT_SHARE_BY_CITY["tallinn"], COOLING_PENETRATION_BY_CITY["tallinn"]) and the '
        "~90% district-heated figure already documented there (docs/DATA.md) -- Tallinn keeps "
        "today's values exactly per the brief, this profile just surfaces them on city.json too. "
        "EstLink 1/2 are the real Estonia-Finland HVDC interconnector names (already used by the "
        "estlink_import_cap preset)."
    ),
}


def main() -> None:
    meta_path = SNAPSHOT_DIR / "tallinn" / "city.json"
    meta = json.loads(meta_path.read_text())
    meta["climate"] = CLIMATE
    meta["energy_system"] = ENERGY_SYSTEM
    meta_path.write_text(json.dumps(meta))
    print(f"Patched {meta_path}: climate.design_cold_c={CLIMATE['design_cold_c']}, "
          f"energy_system.district_heating_share={ENERGY_SYSTEM['district_heating_share']}")


if __name__ == "__main__":
    main()
