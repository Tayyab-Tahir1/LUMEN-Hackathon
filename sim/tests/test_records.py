"""S4 prerequisites: per-tick records (P1), per-asset totals (P3) and per-charger commands (P4)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
import shapely.geometry

from lumen_sim.data.chargers import Charger, ChargerStatus
from lumen_sim.domain import Cell, City, District, EVCluster, FleetType, Genset, Tier
from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.engine.records import collect_ticks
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
    assert payload["islands"] == [{"dark_cell_ids": ["c1"], "transit_cell_ids": []}]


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
    assert commands["a"] == pytest.approx(commands["b"])
