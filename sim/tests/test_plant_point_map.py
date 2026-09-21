"""Point-map parsing, unit conversion and city validation (docs/LIVE.md §2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from lumen_sim.data.loaders import load_city
from lumen_sim.domain import Tier
from lumen_sim.plant.point_map import (
    PointMap,
    PointMapError,
    PointSpec,
    TargetKind,
    ValueKind,
    convert_to_si,
    parse_target,
)

# Resolved from this file, not the cwd: the DoD command is `pytest sim/tests -q` from the repo
# root, so a relative path here only works when pytest happens to run from `sim/`.
EXAMPLE_YAML = Path(__file__).resolve().parents[1] / "data" / "templates" / "point_map.example.yaml"


def spec(target: str, **kwargs) -> PointSpec:
    return PointSpec.load({"tag": kwargs.pop("tag", "TAG"), "target": target, **kwargs})


# --- target grammar --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("target", "kind", "entity"),
    [
        ("cell.haabersti-c0.energised", TargetKind.cell_energised, "haabersti-c0"),
        ("cell.x.tier.T0D.demand_kw", TargetKind.cell_tier_demand_kw, "x"),
        ("ev_cluster.ev-private-x.soc", TargetKind.ev_cluster_soc, "ev-private-x"),
        ("battery.b1.soc", TargetKind.battery_soc, "b1"),
        ("genset.g1.fuel_kwh", TargetKind.genset_fuel_kwh, "g1"),
        ("charger.cp1.status", TargetKind.charger_status, "cp1"),
        ("grid.import_cap_kw", TargetKind.grid_import_cap_kw, None),
        ("weather.temp_c", TargetKind.weather_temp_c, None),
    ],
)
def test_parse_target_shapes(target, kind, entity):
    parsed = parse_target(target)
    assert parsed.kind is kind
    assert parsed.entity_id == entity


def test_parse_target_carries_the_tier():
    assert parse_target("cell.x.tier.T2.demand_kw").tier is Tier.T2


def test_unknown_target_names_the_supported_shapes():
    with pytest.raises(PointMapError, match="unknown target"):
        parse_target("cell.x.voltage_v")


def test_explicit_feeder_pair_is_parsed_without_a_city():
    parsed = parse_target("feeder.a~b.status")
    assert parsed.edge_key == frozenset({"a", "b"})


# --- units -----------------------------------------------------------------------------------


def test_unit_defaults_to_the_targets_canonical_unit():
    assert spec("weather.temp_c").unit == "c"
    assert spec("cell.x.tier.T1.demand_kw").unit == "kw"
    assert spec("cell.x.energised").unit == "bool"


def test_unit_mismatch_is_rejected_naming_the_tag():
    with pytest.raises(PointMapError, match="TANK.*does not fit"):
        spec("genset.g1.fuel_kwh", tag="TANK", unit="mw")


@pytest.mark.parametrize(
    ("target", "unit", "raw", "expected"),
    [
        ("cell.x.tier.T1.demand_kw", "mw", 1.5, 1500.0),
        ("cell.x.tier.T1.demand_kw", "w", 2500.0, 2.5),
        ("genset.g1.fuel_kwh", "mwh", 0.25, 250.0),
        ("weather.temp_c", "k", 268.15, -5.0),
        ("weather.temp_c", "f", 32.0, 0.0),
        ("battery.b1.soc", "percent", 42.0, 0.42),
    ],
)
def test_convert_to_si(target, unit, raw, expected):
    assert convert_to_si(raw, spec(target, unit=unit)) == pytest.approx(expected)


def test_scale_and_offset_run_before_the_unit_conversion():
    # A litre gauge on a diesel set: 100 L x 3.5 kWh/L.
    assert convert_to_si(100.0, spec("genset.g1.fuel_kwh", scale=3.5)) == pytest.approx(350.0)


def test_fractions_are_clamped():
    assert convert_to_si(140.0, spec("battery.b1.soc", unit="percent")) == 1.0
    assert convert_to_si(-3.0, spec("battery.b1.soc", unit="percent")) == 0.0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(1, True), (0, False), ("closed", True), ("OPEN", False), ("true", True), (False, False)],
)
def test_boolean_tokens(raw, expected):
    assert convert_to_si(raw, spec("cell.x.energised")) is expected


def test_unparseable_boolean_is_rejected():
    with pytest.raises(PointMapError, match="not a recognised boolean"):
        convert_to_si("maybe", spec("cell.x.energised"))


def test_non_numeric_value_names_the_tag():
    with pytest.raises(PointMapError, match="'P1'"):
        convert_to_si("n/a", spec("cell.x.tier.T1.demand_kw", tag="P1"))


def test_status_passes_through_as_a_string():
    assert convert_to_si("Charging", spec("charger.cp1.status")) == "Charging"


# --- map-level validation --------------------------------------------------------------------


def test_duplicate_target_is_rejected():
    with pytest.raises(PointMapError, match="duplicate target"):
        PointMap.load(
            {"points": [
                {"tag": "A", "target": "weather.temp_c"},
                {"tag": "B", "target": "weather.temp_c"},
            ]}
        )


def test_duplicate_tag_is_rejected():
    with pytest.raises(PointMapError, match="duplicate tag"):
        PointMap.load(
            {"points": [
                {"tag": "A", "target": "weather.temp_c"},
                {"tag": "A", "target": "grid.import_cap_kw"},
            ]}
        )


def test_yaml_must_be_a_mapping():
    with pytest.raises(PointMapError, match="must be a YAML mapping"):
        PointMap.from_yaml("- just\n- a\n- list\n")


def test_unknown_cell_is_rejected_against_the_city():
    city = load_city("tallinn")
    point_map = PointMap.load(
        {"points": [{"tag": "T", "target": "cell.nowhere-c99.energised"}]}
    )
    with pytest.raises(PointMapError, match="unknown cell"):
        point_map.validate_against_city(city)


def test_unknown_asset_is_rejected_when_asset_ids_are_supplied():
    city = load_city("tallinn")
    point_map = PointMap.load({"points": [{"tag": "T", "target": "genset.nope.fuel_kwh"}]})
    point_map.validate_against_city(city)  # no asset ids -> not checked
    with pytest.raises(PointMapError, match="unknown asset"):
        point_map.validate_against_city(city, asset_ids=frozenset({"genset-real"}))


def test_feeder_pair_is_resolved_against_the_real_edge_list():
    city = load_city("tallinn")
    point_map = PointMap.load(
        {"points": [{"tag": "TIE", "target": "feeder.haabersti-c0-haabersti-c1.status"}]}
    )
    resolved = point_map.validate_against_city(city)
    assert resolved.points[0].parsed.edge_key == frozenset({"haabersti-c0", "haabersti-c1"})


def test_unknown_feeder_pair_is_rejected():
    city = load_city("tallinn")
    point_map = PointMap.load(
        {"points": [{"tag": "TIE", "target": "feeder.haabersti-c0-nomme-c0.status"}]}
    )
    with pytest.raises(PointMapError, match="no feeder edge"):
        point_map.validate_against_city(city)


# --- the shipped template ----------------------------------------------------------------------


def test_example_template_validates_against_the_bundled_tallinn_pack():
    point_map = PointMap.from_yaml(EXAMPLE_YAML).validate_against_city(load_city("tallinn"))
    assert point_map.city_id == "tallinn"
    assert len(point_map.points) == 11
    kinds = {p.parsed.kind for p in point_map.points}
    assert TargetKind.cell_energised in kinds
    assert TargetKind.grid_import_cap_kw in kinds
    assert all(p.parsed.value_kind in set(ValueKind) for p in point_map.points)
