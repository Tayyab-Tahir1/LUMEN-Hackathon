"""S4 prerequisites: per-tick records (P1), per-asset totals (P3) and per-charger commands (P4)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
import shapely.geometry

from lumen_sim.data.chargers import Charger, ChargerStatus
from lumen_sim.domain import Cell, City, District, EVCluster, FleetType, Genset, Tier
from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.engine.der_sources import DerKind, DerSource
from lumen_sim.engine.dispatch import CellDispatchResult, TierDispatch
from lumen_sim.engine.islands import DispatchIsland
from lumen_sim.engine.records import _island_rows, collect_ticks
from lumen_sim.engine.state import Actions
from lumen_sim.engine.stepper import Stepper

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))
START = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def _city() -> City:
    cell = Cell(id="c1", district_id="d1", group_id="1.1", polygon=SQUARE, centroid_lat=59.4,
                centroid_lon=24.7, population_estimate=3000, breaker_closed=True, energised=True)
    district = District(id="d1", name="D1", polygon=SQUARE, cell_ids=("c1",))
    return City(id="tallinn", name="T", bbox=(0, 0, 1, 1), districts=(district,), cells=(cell,),
                sites=(), edges=())


def _ev() -> EVCluster:
    return EVCluster(id="ev-c1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=10,
                     capacity_kwh_total=400.0, p_charge_kw_total=100.0, p_discharge_kw_total=100.0,
                     v2g_share=1.0, soc_mean=0.8, reserve_soc_mean=0.2,
                     availability_by_hour=(1.0,) * 24)


class _Cut:
    """Cuts c1 every tick and replays one fixed set of intents."""

    def __init__(self, actions: Actions):
        self.actions = actions

    def decide(self, state, forecast):
        return Actions(
            forced_off_cells=frozenset({"c1"}),
            der_setpoints_kw=self.actions.der_setpoints_kw,
            genset_on=self.actions.genset_on,
            genset_level_kw=self.actions.genset_level_kw,
            planned_vs_applied=self.actions.planned_vs_applied,
            islanding_mode="coordinated",
        )


def test_p1_every_tick_emits_one_json_serialisable_record():
    controller = _Cut(Actions(der_setpoints_kw={"ev-c1": -40.0},
                              planned_vs_applied={"ev-c1": (-30.0, -40.0)}))
    stepper = Stepper(city=_city(), hazard_events=(), weather_by_tick=(20.0,) * 4, start=START,
                      ev_clusters=(_ev(),))
    records = collect_ticks(lambda on_tick: stepper.run(controller, n_ticks=4, on_tick=on_tick))

    assert [record.tick for record in records] == [0, 1, 2, 3]
    payload = json.loads(records[0].model_dump_json())
    assert payload["forced_off_cell_ids"] == ["c1"]
    ev_row = next(row for row in payload["der"] if row["asset_id"] == "ev-c1")
    assert ev_row["kind"] == "ev_cluster"
    assert ev_row["produced_kw"] > 0.0
    assert ev_row["soc"] < 0.8
    assert payload["planned_vs_applied"] == [
        {"asset_id": "ev-c1", "planned_kw": -30.0, "applied_kw": -40.0}
    ]
    assert {row["tier"] for row in payload["cells"] if row["cell_id"] == "c1"} == {t.value for t in Tier}
    assert len(payload["islands"]) == 1
    island = payload["islands"][0]
    assert island["dark_cell_ids"] == ["c1"]
    assert island["transit_cell_ids"] == []
    assert island["anchor_cell_id"] == "c1"
    assert island["anchor_asset_id"] == "ev-c1"  # the only grid-forming (storage) source discharging
    assert island["grid_forming_kw"] > 0.0
    c1_rows = [row for row in payload["cells"] if row["cell_id"] == "c1"]
    assert island["essential_demand_kw"] == pytest.approx(
        sum(row["essential_served_kw"] + row["essential_shed_kw"] for row in c1_rows)
    )
    assert island["served_essential_kw"] == pytest.approx(
        sum(row["essential_served_kw"] for row in c1_rows)
    )
    # S4 additions: grid_import_kw is 0 because c1 is forced off every tick; pv_kw is always 0
    # today because no PV DER kind exists in the engine (see records.py's module docstring).
    assert payload["grid_import_kw"] == pytest.approx(0.0)
    assert payload["pv_kw"] == 0.0


def test_p3_per_asset_totals_are_kept_alongside_the_fleet_aggregates():
    genset = Genset(id="g1", cell_id="c1", kw=50.0, fuel_hours=10.0, min_load_frac=0.0)
    controller = _Cut(Actions(der_setpoints_kw={"ev-c1": -40.0}, genset_on={"g1": True}))
    stepper = Stepper(city=_city(), hazard_events=(), weather_by_tick=(20.0,) * 4, start=START,
                      ev_clusters=(_ev(),), gensets=(genset,))
    result = stepper.run(controller, n_ticks=4)

    assert result.fuel_kwh_used_by_genset["g1"] == pytest.approx(result.genset_fuel_kwh_used)
    assert result.produced_kwh_by_asset["g1"] == pytest.approx(result.genset_fuel_kwh_used)
    assert result.produced_kwh_by_asset["ev-c1"] == pytest.approx(
        result.ev_discharged_kwh_by_fleet_type[FleetType.private]
    )
    json.dumps(result.to_dict())


def test_p4_cluster_setpoints_reach_individual_chargers_and_skip_faulted_ones():
    chargers = (
        Charger(id="a", cell_id="c1", max_kw=50.0, connected=True),
        Charger(id="b", cell_id="c1", max_kw=50.0, connected=True),
        Charger(id="f", cell_id="c1", max_kw=50.0, connected=True, status=ChargerStatus.FAULTED),
    )
    fleet = ChargerFleet(cluster_id="ev-c1", cell_id="c1", chargers=chargers)
    controller = _Cut(Actions(der_setpoints_kw={"ev-c1": -40.0}))
    stepper = Stepper(city=_city(), hazard_events=(), weather_by_tick=(20.0,) * 2, start=START,
                      ev_clusters=(_ev(),), charger_fleets=(fleet,))
    records = collect_ticks(lambda on_tick: stepper.run(controller, n_ticks=2, on_tick=on_tick))

    commands = {command.charger_id: command.setpoint_kw for command in records[0].charger_commands}
    produced_kw = next(row.produced_kw for row in records[0].der if row.asset_id == "ev-c1")
    assert commands["f"] == 0.0
    assert commands["a"] + commands["b"] == pytest.approx(-produced_kw)


def _dispatch_result(essential_served, essential_shed) -> CellDispatchResult:
    """All demand parked on T3, every other tier fully served-zero -- keeps the essential-kW math
    in each test a plain single-number check instead of `essential_served * len(Tier)`."""
    zero = TierDispatch(0.0, 0.0, 0.0, 0.0)
    dispatch_by_tier = dict.fromkeys(Tier, zero)
    dispatch_by_tier[Tier.T3] = TierDispatch(essential_served, essential_shed, 0.0, 0.0)
    return CellDispatchResult(dispatch_by_tier, grid_kw=0.0, der_kw=essential_served)


def test_island_rows_anchors_on_the_transit_cell_when_a_live_feeder_forms_the_island():
    island = DispatchIsland(dark=frozenset({"c1"}), transit=frozenset({"c9", "c2"}))
    results = {"c1": _dispatch_result(essential_served=30.0, essential_shed=5.0)}
    sources = (DerSource("g1", "c1", DerKind.genset, offered_kw=30.0),)
    cell_district_id = {"c1": "d1", "c2": "d1", "c9": "d1"}

    (row,) = _island_rows((island,), results, sources, cell_district_id)

    assert row.dark_cell_ids == ["c1"]
    assert row.transit_cell_ids == ["c2", "c9"]
    assert row.anchor_cell_id == "c2"  # lexicographically smallest transit cell, deterministic
    assert row.anchor_asset_id is None  # no single asset forms a transit-backed island
    assert row.grid_forming_kw == 0.0
    assert row.served_essential_kw == pytest.approx(30.0)
    assert row.essential_demand_kw == pytest.approx(35.0)


def test_island_rows_anchors_on_the_largest_grid_forming_source_in_the_dark_cells():
    island = DispatchIsland(dark=frozenset({"c1", "c2"}), transit=frozenset())
    results = {
        "c1": _dispatch_result(essential_served=10.0, essential_shed=0.0),
        "c2": _dispatch_result(essential_served=20.0, essential_shed=0.0),
    }
    sources = (
        DerSource("genset-1", "c1", DerKind.genset, offered_kw=15.0),
        DerSource("battery-1", "c2", DerKind.storage, offered_kw=40.0),
        DerSource("battery-2", "c2", DerKind.storage, offered_kw=0.0),  # offered nothing -- excluded
    )
    cell_district_id = {"c1": "d1", "c2": "d1"}

    (row,) = _island_rows((island,), results, sources, cell_district_id)

    assert row.anchor_cell_id == "c2"
    assert row.anchor_asset_id == "battery-1"  # 40 kW beats genset-1's 15 kW
    assert row.grid_forming_kw == pytest.approx(40.0)
    assert row.served_essential_kw == pytest.approx(30.0)
    assert row.essential_demand_kw == pytest.approx(30.0)


def test_island_rows_splits_one_dispatch_island_per_district_for_the_console():
    """The S5/S6 finding: a raw feeder-graph component can span every district once enough of the
    city is dark at once. Reporting must not call that "one island" -- see docs/ENGINE.md."""
    island = DispatchIsland(dark=frozenset({"c1", "c2"}), transit=frozenset())
    results = {
        "c1": _dispatch_result(essential_served=10.0, essential_shed=0.0),
        "c2": _dispatch_result(essential_served=20.0, essential_shed=0.0),
    }
    sources = (
        DerSource("genset-1", "c1", DerKind.genset, offered_kw=15.0),
        DerSource("battery-1", "c2", DerKind.storage, offered_kw=40.0),
    )
    cell_district_id = {"c1": "d1", "c2": "d2"}

    rows = _island_rows((island,), results, sources, cell_district_id)

    assert {tuple(r.dark_cell_ids) for r in rows} == {("c1",), ("c2",)}
    by_cell = {r.dark_cell_ids[0]: r for r in rows}
    assert by_cell["c1"].anchor_asset_id == "genset-1"
    assert by_cell["c2"].anchor_asset_id == "battery-1"


def test_island_rows_anchors_a_district_slice_on_a_neighbouring_districts_transit_cell():
    """S6 fix #12: a district slice with no *local* transit tie can still be electrically grid-formed
    through a neighbouring district's transit cell -- the min-cost flow that served it saw the whole
    (undivided) feeder-graph component. Must not misreport this as a local genset or "unformed"."""
    island = DispatchIsland(dark=frozenset({"c1", "c2"}), transit=frozenset({"c9"}))
    results = {
        "c1": _dispatch_result(essential_served=10.0, essential_shed=0.0),
        "c2": _dispatch_result(essential_served=20.0, essential_shed=0.0),
    }
    sources = (DerSource("genset-1", "c1", DerKind.genset, offered_kw=15.0),)
    # c9 (the only transit cell) sits in d1, alongside c1 -- so c2's district (d2) slice has no local
    # transit cell of its own, only a live tie reachable through neighbouring d1.
    cell_district_id = {"c1": "d1", "c2": "d2", "c9": "d1"}

    rows = _island_rows((island,), results, sources, cell_district_id)

    by_cell = {r.dark_cell_ids[0]: r for r in rows}
    assert by_cell["c1"].anchor_cell_id == "c9"  # local transit tie wins over the local genset
    assert by_cell["c1"].anchor_district_id == "d1"
    assert by_cell["c2"].anchor_cell_id == "c9"  # reach-back through d1's transit cell, not "unformed"
    assert by_cell["c2"].anchor_district_id == "d1"  # anchor sits outside c2's own district (d2)
    assert by_cell["c2"].anchor_asset_id is None
    assert by_cell["c2"].transit_cell_ids == []  # still reported empty: c9 is not c2's own district


def test_island_rows_tolerates_a_cell_missing_from_the_district_map():
    """S6 fix #11: a cell absent from `cell_district_id` must not `KeyError` -- it reports standalone
    instead of crashing the tick."""
    island = DispatchIsland(dark=frozenset({"c1", "c2"}), transit=frozenset())
    results = {
        "c1": _dispatch_result(essential_served=10.0, essential_shed=0.0),
        "c2": _dispatch_result(essential_served=0.0, essential_shed=5.0),
    }
    cell_district_id = {"c1": "d1"}  # c2 is missing entirely

    rows = _island_rows((island,), results, (), cell_district_id)

    assert {tuple(r.dark_cell_ids) for r in rows} == {("c1",), ("c2",)}
    by_cell = {r.dark_cell_ids[0]: r for r in rows}
    assert by_cell["c2"].anchor_cell_id == "c2"
    assert by_cell["c2"].anchor_district_id == "c2"  # falls back to the cell's own id, not a KeyError


def test_island_rows_falls_back_to_the_smallest_dark_cell_when_unformed():
    island = DispatchIsland(dark=frozenset({"c3", "c1"}), transit=frozenset())
    results = {
        "c1": _dispatch_result(essential_served=0.0, essential_shed=12.0),
        "c3": _dispatch_result(essential_served=0.0, essential_shed=8.0),
    }
    cell_district_id = {"c1": "d1", "c3": "d1"}

    (row,) = _island_rows((island,), results, (), cell_district_id)

    assert row.anchor_cell_id == "c1"
    assert row.anchor_asset_id is None
    assert row.grid_forming_kw == 0.0
    assert row.served_essential_kw == pytest.approx(0.0)
    assert row.essential_demand_kw == pytest.approx(20.0)


class _NoOp:
    """Emits the default `Actions()` every tick -- no forced-off cells, so `c1` stays grid-served."""

    def decide(self, state, forecast):
        return Actions()


def test_grid_import_kw_sums_grid_served_cells_and_ignores_der_only_cells():
    controller = _NoOp()
    stepper = Stepper(city=_city(), hazard_events=(), weather_by_tick=(20.0,) * 2, start=START)
    records = collect_ticks(lambda on_tick: stepper.run(controller, n_ticks=2, on_tick=on_tick))

    expected = sum(row.essential_served_kw + row.comfort_served_kw for row in records[0].cells)
    assert records[0].grid_import_kw == pytest.approx(expected)
    assert records[0].grid_import_kw > 0.0
