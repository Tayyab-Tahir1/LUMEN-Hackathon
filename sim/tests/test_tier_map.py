from lumen_sim.data.tier_map import classify_tags
from lumen_sim.domain.tiers import Tier


def test_hospital_is_t0():
    result = classify_tags({"amenity": "hospital"})
    assert result.tier is Tier.T0
    assert result.kind == "hospital"
    assert result.opaque is False


def test_fire_station_is_t0d():
    assert classify_tags({"amenity": "fire_station"}).tier is Tier.T0D


def test_police_is_t0d():
    assert classify_tags({"amenity": "police"}).tier is Tier.T0D


def test_rescue_station_is_t0d():
    assert classify_tags({"emergency": "rescue_station"}).tier is Tier.T0D


def test_siren_is_t0d():
    assert classify_tags({"emergency": "siren"}).tier is Tier.T0D


def test_ambulance_station_is_t0d():
    assert classify_tags({"emergency": "ambulance_station"}).tier is Tier.T0D


def test_disaster_help_point_is_t0d():
    assert classify_tags({"emergency": "disaster_help_point"}).tier is Tier.T0D


def test_control_centre_is_t0d():
    assert classify_tags({"emergency": "control_centre"}).tier is Tier.T0D


def test_emergency_shelter_is_t1_not_t0d():
    result = classify_tags({"emergency": "shelter"})
    assert result.tier is Tier.T1
    assert result.kind == "shelter"


def test_amenity_shelter_civil_defence_is_t1():
    result = classify_tags({"amenity": "shelter", "shelter_type": "civil_defence"})
    assert result.tier is Tier.T1
    assert result.kind == "shelter"


def test_amenity_shelter_bomb_shelter_is_t1():
    assert classify_tags({"amenity": "shelter", "shelter_type": "bomb_shelter"}).tier is Tier.T1


def test_amenity_shelter_without_shelter_type_is_not_a_load():
    assert classify_tags({"amenity": "shelter"}) is None


def test_fire_hydrant_is_not_a_load():
    assert classify_tags({"emergency": "fire_hydrant"}) is None


def test_defibrillator_is_not_a_load():
    assert classify_tags({"emergency": "defibrillator"}) is None


def test_unlisted_emergency_value_is_not_a_load():
    assert classify_tags({"emergency": "assembly_point"}) is None


def test_water_works_is_t0():
    assert classify_tags({"man_made": "water_works"}).tier is Tier.T0


def test_pumping_station_is_t0():
    assert classify_tags({"man_made": "pumping_station"}).tier is Tier.T0


def test_wastewater_plant_is_t0():
    assert classify_tags({"man_made": "wastewater_plant"}).tier is Tier.T0


def test_communication_mast_is_t0_telecom():
    result = classify_tags({"man_made": "mast", "tower:type": "communication"})
    assert result.tier is Tier.T0
    assert result.kind == "telecom"


def test_radar_tower_is_t0_telecom():
    assert classify_tags({"man_made": "tower", "tower:type": "radar"}).tier is Tier.T0


def test_tower_with_communication_tag_is_t0_telecom_without_tower_type():
    result = classify_tags({"man_made": "tower", "communication:mobile_phone": "yes"})
    assert result.tier is Tier.T0
    assert result.kind == "telecom"


def test_lighting_mast_is_not_a_load():
    assert classify_tags({"man_made": "mast", "tower:type": "lighting"}) is None


def test_observation_tower_is_not_a_load():
    assert classify_tags({"man_made": "tower", "tower:type": "observation"}) is None


def test_bell_tower_is_not_a_load():
    assert classify_tags({"man_made": "tower", "tower:type": "bell_tower"}) is None


def test_defensive_tower_is_opaque_t0d():
    result = classify_tags({"man_made": "tower", "tower:type": "defensive"})
    assert result.tier is Tier.T0D
    assert result.opaque is True


def test_bare_mast_with_no_telecom_indication_is_not_a_load():
    assert classify_tags({"man_made": "mast"}) is None


def test_bare_tower_with_no_telecom_indication_is_not_a_load():
    assert classify_tags({"man_made": "tower"}) is None


def test_school_is_t1_shelter():
    result = classify_tags({"amenity": "school"})
    assert result.tier is Tier.T1
    assert result.kind == "school"


def test_sports_hall_is_t1():
    assert classify_tags({"building": "sports_hall"}).tier is Tier.T1


def test_community_centre_is_t1():
    assert classify_tags({"amenity": "community_centre"}).tier is Tier.T1


def test_pharmacy_is_t1():
    assert classify_tags({"amenity": "pharmacy"}).tier is Tier.T1


def test_fuel_station_is_t1():
    assert classify_tags({"amenity": "fuel"}).tier is Tier.T1


def test_nursing_home_is_t1():
    assert classify_tags({"amenity": "nursing_home"}).tier is Tier.T1


def test_supermarket_is_t2():
    assert classify_tags({"shop": "supermarket"}).tier is Tier.T2


def test_substation_is_not_a_load():
    assert classify_tags({"power": "substation"}) is None


def test_charging_station_is_charger_t4():
    result = classify_tags({"amenity": "charging_station"})
    assert result.tier is Tier.T4
    assert result.kind == "charger"


def test_industrial_landuse_is_t4():
    assert classify_tags({"landuse": "industrial"}).tier is Tier.T4


def test_military_site_is_opaque_t0d():
    result = classify_tags({"landuse": "military"})
    assert result.tier is Tier.T0D
    assert result.opaque is True


def test_residential_building_defaults_t3():
    result = classify_tags({"building": "residential"})
    assert result.tier is Tier.T3


def test_commercial_building_defaults_t3():
    result = classify_tags({"building": "commercial"})
    assert result.tier is Tier.T3


def test_unrecognised_tags_default_t3():
    result = classify_tags({"building": "yes"})
    assert result.tier is Tier.T3


# --- S8: transport hubs (docs/API.md "Transport hubs in the site registry") -------------------


def test_aerodrome_is_t0d_airport():
    result = classify_tags({"aeroway": "aerodrome"})
    assert result.tier is Tier.T0D
    assert result.kind == "airport"
    assert result.opaque is False


def test_named_ferry_terminal_is_t0d_port():
    result = classify_tags({"amenity": "ferry_terminal", "name": "A-terminal"})
    assert result.tier is Tier.T0D
    assert result.kind == "port"


def test_unnamed_ferry_terminal_demotes_to_t2_unnamed_pier():
    # Bug fix regression (S8, Opus review MEDIUM #8): an unnamed jetty is not a real passenger
    # terminal -- the old rule gave every `amenity=ferry_terminal` element full T0-D "port" status
    # regardless of `name`, inflating T0-D demand with minor unnamed piers.
    result = classify_tags({"amenity": "ferry_terminal"})
    assert result.tier is Tier.T2
    assert result.kind == "unnamed_pier"


def test_railway_station_is_t1_rail_station():
    result = classify_tags({"railway": "station"})
    assert result.tier is Tier.T1
    assert result.kind == "rail_station"


def test_bus_station_is_t1_bus():
    result = classify_tags({"amenity": "bus_station"})
    assert result.tier is Tier.T1
    assert result.kind == "bus"


def test_tram_depot_is_t4_tram_depot():
    result = classify_tags({"depot": "tram", "landuse": "industrial"})
    assert result.tier is Tier.T4
    assert result.kind == "tram_depot"


def test_depot_tram_alone_without_landuse_still_matches():
    result = classify_tags({"depot": "tram"})
    assert result.tier is Tier.T4
    assert result.kind == "tram_depot"


def test_trolleybus_depot_is_not_misclassified_as_tram():
    # Real OSM data: Paldiski mnt depoo is `depot=trolleybus`, not a tram depot -- must not match.
    result = classify_tags({"depot": "trolleybus", "landuse": "industrial"})
    assert result.kind != "tram_depot"
