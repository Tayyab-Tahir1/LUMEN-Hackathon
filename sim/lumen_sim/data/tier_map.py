"""Maps raw OSM tags to a Lumen tier, site kind, and opacity flag.

Ordering matters: rules are checked top to bottom in `classify_tags`, most specific first, so
that e.g. a hospital tagged with both `amenity=hospital` and `building=yes` lands on T0, not the
generic building fallback.
"""

from dataclasses import dataclass

from lumen_sim.domain.tiers import Tier

# Only these emergency=* values are civil-protection/defence loads (T0D). Every other
# emergency=* value (fire_hydrant, defibrillator, life_ring, fire_extinguisher, lifeguard,
# designated, yes/no/exit, ...) is street furniture or a marker, not a demand point.
_T0D_EMERGENCY_VALUES = {
    "ambulance_station",
    "rescue_station",
    "siren",
    "disaster_help_point",
    "control_centre",
}
_CIVIL_SHELTER_TYPES = {"civil_defence", "bomb_shelter"}
_TELECOM_TOWER_TYPES = {"communication", "radar"}
_NON_LOAD_TOWER_TYPES = {"lighting", "observation", "bell_tower", "watchtower"}
_T0_UTILITY_MAN_MADE = {"water_works", "pumping_station", "wastewater_plant"}
_T1_AMENITY_VALUES = {
    "school": "school",
    "community_centre": "community_centre",
    "pharmacy": "pharmacy",
    "fuel": "fuel",
    "nursing_home": "nursing_home",
}
_RESIDENTIAL_BUILDING_VALUES = {"residential", "apartments", "house", "detached", "terrace"}


@dataclass(frozen=True)
class TierAssignment:
    """The outcome of classifying one OSM element's tags."""

    tier: Tier
    kind: str
    opaque: bool = False


def classify_tags(tags: dict[str, str]) -> TierAssignment | None:
    """Classify an OSM element's tags into a Lumen tier/kind, or None if it is not a load.

    Returns None for infrastructure and markers that are not themselves a demand point (e.g. a
    substation, a fire hydrant, or a non-communication mast/tower).
    """
    amenity = tags.get("amenity")
    emergency = tags.get("emergency")
    man_made = tags.get("man_made")
    shop = tags.get("shop")
    power = tags.get("power")
    landuse = tags.get("landuse")
    military = tags.get("military")
    building = tags.get("building")
    tower_type = tags.get("tower:type")
    aeroway = tags.get("aeroway")
    railway = tags.get("railway")
    depot = tags.get("depot")

    if power == "substation":
        return None

    # S8 transport hubs (docs/API.md "Transport hubs in the site registry"; PLAN.md §6.9's
    # defensive-framing decision for the airport/port). Checked early, alongside the other T0/T0D
    # infrastructure rules, ahead of the generic building/shop fallbacks below.
    if aeroway == "aerodrome":
        return TierAssignment(Tier.T0D, "airport")
    if amenity == "ferry_terminal":
        # S8 bug fix (Opus review MEDIUM #8): real Tallinn OSM data tags every jetty/pier with
        # `amenity=ferry_terminal`, not just the Port of Tallinn's actual passenger terminals
        # (A/B/D, the cruise terminal) -- an unnamed one is a minor mooring point, not a T0-D
        # civil-infrastructure demand centre on par with an airport. `name` presence is the one
        # signal available here (the OSM pipeline has no way geometry -> no floor area to threshold
        # on, see this module's docstring); a real named terminal keeps full T0-D "port" status,
        # an unnamed one demotes to T2 "unnamed_pier" (`synth_loads.py`'s defaults: 300 m^2,
        # 0.02 kW/m^2, 20% essential -- the same small-site treatment as any other minor T2 POI,
        # not a documented-but-invented pier-specific figure).
        if tags.get("name"):
            return TierAssignment(Tier.T0D, "port")
        return TierAssignment(Tier.T2, "unnamed_pier")
    if railway == "station":
        return TierAssignment(Tier.T1, "rail_station")
    if amenity == "bus_station":
        return TierAssignment(Tier.T1, "bus")
    if depot == "tram":  # real Tallinn tagging: `depot=tram` (not `depot=trolleybus`)
        return TierAssignment(Tier.T4, "tram_depot")

    if amenity == "hospital" or tags.get("healthcare") == "hospital":
        return TierAssignment(Tier.T0, "hospital")

    if amenity in ("fire_station", "police"):
        return TierAssignment(Tier.T0D, amenity)

    if emergency is not None:
        if emergency in _T0D_EMERGENCY_VALUES:
            return TierAssignment(Tier.T0D, emergency)
        if emergency == "shelter":
            return TierAssignment(Tier.T1, "shelter")
        return None

    if amenity == "shelter":
        if tags.get("shelter_type") in _CIVIL_SHELTER_TYPES:
            return TierAssignment(Tier.T1, "shelter")
        return None

    if landuse == "military" or military is not None:
        return TierAssignment(Tier.T0D, "defence", opaque=True)

    if man_made in _T0_UTILITY_MAN_MADE:
        return TierAssignment(Tier.T0, man_made)

    if man_made in ("mast", "tower"):
        if tower_type == "defensive":
            return TierAssignment(Tier.T0D, "defence", opaque=True)
        if tower_type in _NON_LOAD_TOWER_TYPES:
            return None
        is_telecom = tower_type in _TELECOM_TOWER_TYPES or any(
            key.startswith("communication:") for key in tags
        )
        return TierAssignment(Tier.T0, "telecom") if is_telecom else None

    if amenity in _T1_AMENITY_VALUES:
        return TierAssignment(Tier.T1, _T1_AMENITY_VALUES[amenity])
    if building == "sports_hall" or amenity == "sports_hall":
        return TierAssignment(Tier.T1, "sports_hall")

    if shop == "supermarket":
        return TierAssignment(Tier.T2, "supermarket")

    if amenity == "charging_station":
        return TierAssignment(Tier.T4, "charger")
    if landuse == "industrial" or building == "industrial":
        return TierAssignment(Tier.T4, "industrial")

    if building in _RESIDENTIAL_BUILDING_VALUES:
        return TierAssignment(Tier.T3, "residential")
    if building == "commercial" or shop is not None:
        return TierAssignment(Tier.T3, "commercial")

    return TierAssignment(Tier.T3, "other")
