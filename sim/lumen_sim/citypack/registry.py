"""Known-city presets for `sim/scripts/init_city.py` -- bbox/EPSG/admin-level/population/timezone
per pilot city (docs/PILOT.md stage 0). A city not listed here can still be built by passing every
flag explicitly; these are just the two S8 pilot cities (Helsinki first per the brief's timebox,
then Valencia) so `init_city.py helsinki` needs no other flags.

Bbox/target-population are approximate public figures (OSM municipality extent, city population),
the same kind of documented assumption Tallinn's `TARGET_CITY_POPULATION`/`CITY_BBOXES` already are
(docs/DATA.md) -- not a claim of survey-grade precision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CityConfig:
    name: str
    bbox: tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)
    epsg: int  # UTM zone for metre-based grid partitioning
    admin_level: int  # OSM admin_level of the district relations inside this city
    target_population: int
    timezone: str
    tso: str
    municipality_admin_level: int = 8  # admin_level of the is_in() boundary districts are scoped inside
    # S8 pilot round 3 (docs/briefs/S8-pilot-scenarios.md item 1): climate/energy-system profile
    # patched onto this city's `city.json` (`citypack.build._patch_city_meta`) alongside
    # timezone/tso/admin_level -- sourced in docs/DATA.md "Per-city climate and energy-system
    # profile", not re-derived here. Empty dicts (Tallinn is not built through this registry --
    # its own city.json is patched directly, see `scripts/patch_tallinn_climate.py`) are inert.
    # (S8 pilot fix round 2 item 13: `climate` no longer carries a `weather_snapshot_ref` key --
    # `data.weather._snapshot_path_for` derives each city's snapshot path from its own naming
    # convention and never read it; it was dead data.)
    climate: dict[str, Any] = field(default_factory=dict)
    energy_system: dict[str, Any] = field(default_factory=dict)


KNOWN_CITIES: dict[str, CityConfig] = {
    "helsinki": CityConfig(
        name="Helsinki",
        bbox=(24.78, 60.13, 25.25, 60.30),
        epsg=32635,  # UTM 35N -- same zone as Tallinn, both sit just either side of 24-30E
        admin_level=9,  # suurpiiri (Helsinki's 8 major districts, incl. Östersundom); the finer-
        # grained peruspiiri (34 medium districts) is tagged at admin_level=10, not used here -- the
        # committed pack's 8 districts.geojson features confirm which one admin_level=9 resolves to
        target_population=675_000,
        timezone="Europe/Helsinki",
        tso="Fingrid",
        climate={
            "design_cold_c": -26.0,
            "design_hot_c": 30.0,
            "koppen": "Dfb",
            "source": (
                "design_cold_c: Finnish National Building Code (RakMK/D3) regional winter design "
                "outdoor temperature commonly published for the Helsinki/southern-coastal zone "
                "(-26 to -29 C across editions/sources) -- this round's research could not pin an "
                "exact current-edition figure to a single primary document, so -26 C (the brief's "
                "own example anchor) is used with this caveat rather than treated as independently "
                "re-verified. design_hot_c: documented assumption, set below (not at) the FMI/media"
                "-reported all-time Helsinki-area record of ~33.7 C (Kaisaniemi, July 2021) to "
                "represent a severe-but-not-record summer design day, matching how design_hot_c is "
                "used elsewhere in this profile (a repeated design condition, not an extreme record)."
            ),
        },
        energy_system={
            "district_heating_share": 0.90,
            "electric_heating_share": 0.10,
            "cooling_penetration": {
                "hospital": 0.90, "supermarket": 0.95, "telecom": 1.0, "residential": 0.08,
            },
            "interconnectors": ["Fenno-Skan", "EstLink (Finnish side)"],
            "tso": "Fingrid",
            "typical_peak_season": "winter",
            "source": (
                "district_heating_share: Helen (Helsinki's heat utility) publishes district heating "
                "covering 'more than 90 percent' of the city's heating (helen.fi); electric_heating_"
                "share and cooling_penetration are documented assumptions consistent with that "
                "district-heat-dominant, low-AC-penetration Nordic profile (docs/DATA.md). "
                "Fenno-Skan (Finland-Sweden HVDC) and EstLink (Finland-Estonia HVDC) are Fingrid's "
                "public interconnector names."
            ),
        },
    ),
    "valencia": CityConfig(
        name="Valencia",
        bbox=(-0.42, 39.40, -0.28, 39.53),
        epsg=32630,  # UTM 30N -- Valencia sits just west of the 0 degree meridian
        admin_level=9,  # distrito (Valencia's 19 districts); barrio (~88) is level 10
        target_population=800_000,
        timezone="Europe/Madrid",
        tso="Red Electrica de Espana (REE)",
        climate={
            "design_cold_c": 2.0,
            "design_hot_c": 42.0,
            "koppen": "Csa",
            "source": (
                "design_cold_c: documented assumption -- Valencia's Mediterranean winter rarely "
                "approaches freezing (AEMET climate normals put the January mean minimum around "
                "6-7 C); 2 C represents a rare cold snap, not a typical winter night. design_hot_c: "
                "set just below (not at) the verified AEMET all-time Valencia-Airport record of "
                "46.8 C on 10 Aug 2023 (surpassing the prior 43.4 C record of 6 Jul 1986 by 3.4 C -- "
                "confirmed this round via AEMET-sourced reporting), to represent a severe-but-"
                "recurring heatwave design day; the record itself is used directly as the `heatwave` "
                "preset's narrative anchor (scenarios/library_climate.py), not as design_hot_c. "
                "koppen: Valencia's Csa (hot-summer Mediterranean) classification is standard "
                "reference knowledge, not separately re-verified this round."
            ),
        },
        energy_system={
            "district_heating_share": 0.0,
            "electric_heating_share": 0.55,
            "cooling_penetration": {
                "hospital": 0.98, "supermarket": 0.98, "telecom": 1.0, "residential": 0.40,
            },
            "interconnectors": ["France-Spain interconnection (INELFE)"],
            "tso": "Red Electrica de Espana (REE)",
            "typical_peak_season": "summer",
            "source": (
                "district_heating_share: Spain's Mediterranean coast has essentially no district "
                "heating network -- standard reference knowledge, not separately re-verified this "
                "round. electric_heating_share/cooling_penetration: documented assumptions (no "
                "authoritative Valencia-city-level split found this round; IDAE/Statistics Spain "
                "publish national, not city-level, figures) consistent with a mild-winter, high-AC-"
                "penetration Mediterranean profile. INELFE is the real France-Spain HVDC "
                "interconnector name."
            ),
        },
    ),
}
