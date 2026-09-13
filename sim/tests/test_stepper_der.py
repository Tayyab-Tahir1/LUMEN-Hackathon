"""Stepper-owned DER dynamics deferred from S2: EV/battery SoC integration from controller
setpoints, partial-load genset dispatch, and T0-D siren/radio backup-battery depletion (M4)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import shapely.geometry

from lumen_sim.data.synth_fleet import build_t0d_backup_batteries
from lumen_sim.domain import (
    Battery,
    Cell,
    City,
    District,
    EVCluster,
    FeederEdge,
    FleetType,
    Genset,
    Site,
    Tier,
)
from lumen_sim.engine.clock import TICKS_PER_HOUR
from lumen_sim.engine.der_dynamics import ev_cluster_runtime
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.engine.state import Actions
from lumen_sim.engine.stepper import Stepper

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))
FLAT = (1.0,) * 24
START = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def _city(sites: tuple[Site, ...] = (), population: int = 500) -> City:
    cell = Cell(id="c1", district_id="d1", group_id="1.1", polygon=SQUARE, centroid_lat=59.4,
                centroid_lon=24.7, population_estimate=population, breaker_closed=True,
                energised=True, site_ids=tuple(s.id for s in sites))
    district = District(id="d1", name="D1", polygon=SQUARE, cell_ids=("c1",))
    return City(id="tallinn", name="T", bbox=(0, 0, 1, 1), districts=(district,), cells=(cell,),
                sites=sites, edges=())


def _ev(capacity_kwh: float = 400.0, soc: float = 0.8, reserve: float = 0.2, v2g: float = 1.0) -> EVCluster:
    return EVCluster(id="ev-c1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=10,
                     capacity_kwh_total=capacity_kwh, p_charge_kw_total=100.0,
                     p_discharge_kw_total=100.0 * v2g, v2g_share=v2g, soc_mean=soc,
                     reserve_soc_mean=reserve, availability_by_hour=FLAT)


class _Fixed:
    """Replays a fixed `Actions` every tick and records the DER state it was handed. These tests are
    about energy accounting, so the controller islands in coordinated mode (tests/test_site_local.py
    covers site-local dispatch)."""

    def __init__(self, actions: Actions, cut: frozenset[str] = frozenset({"c1"})):
        self.actions = actions
        self.cut = cut
        self.ev_soc: list[float] = []
        self.battery_soc: list[float] = []

    def decide(self, state, forecast):
        self.ev_soc.append(state.der.ev_clusters[0].soc_mean if state.der.ev_clusters else 0.0)
        self.battery_soc.append(state.der.batteries[0].soc if state.der.batteries else 0.0)
        return Actions(
            forced_off_cells=self.cut,
            der_setpoints_kw=self.actions.der_setpoints_kw,
            genset_on=self.actions.genset_on,
            genset_level_kw=self.actions.genset_level_kw,
            islanding_mode="coordinated",
        )


def test_a_negative_ev_setpoint_supplies_a_dark_cell_and_drains_the_pack():
    city = _city()
    controller = _Fixed(Actions(der_setpoints_kw={"ev-c1": -40.0}))
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(20.0,) * 8, start=START,
                      ev_clusters=(_ev(),))
    result = stepper.run(controller, n_ticks=8)

    assert controller.ev_soc[0] == pytest.approx(0.8)
    assert controller.ev_soc[-1] < controller.ev_soc[0]
    assert result.ev_discharged_kwh_by_fleet_type[FleetType.private] > 0.0
    assert result.essential_shed_kwh_by_tier[Tier.T3] < 8 * 0.25 * 40.0  # some demand was covered


def test_the_owner_reserve_floor_clips_a_setpoint_the_pack_cannot_honour():
    city = _city()
    # 400 kWh pack at 21 % SoC with a 20 % reserve = 4 kWh usable; 100 kW for 8 ticks is 200 kWh.
    controller = _Fixed(Actions(der_setpoints_kw={"ev-c1": -100.0}))
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(20.0,) * 8, start=START,
                      ev_clusters=(_ev(soc=0.21),))
    result = stepper.run(controller, n_ticks=8)

    assert min(controller.ev_soc) >= 0.2 - 1e-9
    assert result.ev_discharged_kwh_by_fleet_type[FleetType.private] <= 4.0 + 1e-6


def test_a_positive_setpoint_recharges_the_pack_while_the_cell_is_grid_served():
    city = _city()
    controller = _Fixed(Actions(der_setpoints_kw={"ev-c1": 40.0}), cut=frozenset())
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(20.0,) * 8, start=START,
                      ev_clusters=(_ev(soc=0.5),))
    stepper.run(controller, n_ticks=8)

    assert controller.ev_soc[-1] > controller.ev_soc[0]


def test_genset_level_kw_caps_partial_load_output_and_slows_the_fuel_burn():
    site = Site(id="h1", name="H", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7,
                cell_id="c1", floor_area_m2=40_000.0)
    city = _city((site,), population=3000)
    genset = Genset(id="g1", cell_id="c1", kw=400.0, fuel_hours=10.0, min_load_frac=0.0)

    full = _Fixed(Actions(genset_on={"g1": True}))
    capped = _Fixed(Actions(genset_on={"g1": True}, genset_level_kw={"g1": 100.0}))
    n = 4 * TICKS_PER_HOUR
    kwargs = dict(city=city, hazard_events=(), weather_by_tick=(-10.0,) * n, start=START,
                  gensets=(genset,))
    full_result = Stepper(**kwargs).run(full, n_ticks=n)
    capped_result = Stepper(**kwargs).run(capped, n_ticks=n)

    assert capped_result.genset_fuel_kwh_used < full_result.genset_fuel_kwh_used
    assert capped_result.genset_fuel_kwh_used == pytest.approx(100.0 * 4, rel=0.05)


def test_t0d_siren_backup_batteries_are_sized_from_the_sites_own_backup_hours():
    siren = Site(id="s1", name="Siren", tier=Tier.T0D, kind="siren_synthetic", lat=59.4, lon=24.7,
                 cell_id="c1", backup_fuel_hours=6.0)
    city = _city((siren,))
    (battery,) = build_t0d_backup_batteries(city, coldest_temp_c=-25.0)

    assert battery.cell_id == "c1"
    assert battery.soc == 1.0
    assert battery.capacity_kwh == pytest.approx(battery.p_discharge_kw * 6.0)


def test_a_t0d_backup_battery_covers_its_site_then_runs_flat():
    siren = Site(id="s1", name="Siren", tier=Tier.T0D, kind="siren_synthetic", lat=59.4, lon=24.7,
                 cell_id="c1", backup_fuel_hours=2.0)
    city = _city((siren,), population=0)
    (battery,) = build_t0d_backup_batteries(city, coldest_temp_c=-25.0)
    controller = _Fixed(Actions(der_setpoints_kw={battery.id: -battery.p_discharge_kw}))
    n = 4 * TICKS_PER_HOUR
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(-25.0,) * n, start=START,
                      batteries=(battery,))
    result = stepper.run(controller, n_ticks=n)

    assert controller.battery_soc[0] == 1.0
    assert controller.battery_soc[-1] == pytest.approx(0.0, abs=1e-6)
    # a 0.5 kW siren going silent is a real shortfall (strict clock) but below the 5 kW
    # materiality floor, so it does not end the tier's survival hours
    assert result.strict_survival_hours_by_tier[Tier.T0D] == pytest.approx(2.0, abs=0.5)
    assert result.survival_hours_by_tier[Tier.T0D] == pytest.approx(4.0)


def test_a_battery_setpoint_is_clipped_at_an_empty_pack():
    battery = Battery(id="b1", cell_id="c1", capacity_kwh=10.0, p_charge_kw=10.0,
                      p_discharge_kw=10.0, soc=0.0)
    city = _city()
    controller = _Fixed(Actions(der_setpoints_kw={"b1": -10.0}))
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(20.0,) * 4, start=START,
                      batteries=(battery,))
    stepper.run(controller, n_ticks=4)

    assert all(soc >= -1e-9 for soc in controller.battery_soc)


def test_autonomous_backup_packs_carry_their_dark_cell_without_any_controller_command():
    """Siren/ESTER packs are UPS-style: they switch in when the feeder drops, so a baseline that
    never issues storage setpoints still gets them (otherwise the comparison is not like-for-like)."""
    siren = Site(id="s1", name="Siren", tier=Tier.T0D, kind="siren_synthetic", lat=59.4, lon=24.7,
                 cell_id="c1", backup_fuel_hours=2.0)
    city = _city((siren,), population=0)
    (battery,) = build_t0d_backup_batteries(city, coldest_temp_c=-25.0)
    controller = _Fixed(Actions())  # no setpoints at all
    n = 4 * TICKS_PER_HOUR
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(-25.0,) * n, start=START,
                      batteries=(battery,), autonomous_backup_ids=frozenset({battery.id}))
    result = stepper.run(controller, n_ticks=n)

    assert result.battery_discharged_kwh > 0.0
    assert result.strict_survival_hours_by_tier[Tier.T0D] == pytest.approx(2.0, abs=0.5)


def test_a_cold_pack_delivers_only_its_extractable_share_of_the_energy_above_reserve():
    city = _city(population=3000)
    controller = _Fixed(Actions(der_setpoints_kw={"ev-c1": -100.0}))
    n = 8 * TICKS_PER_HOUR
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(-25.0,) * n, start=START,
                      ev_clusters=(_ev(soc=0.8),))
    result = stepper.run(controller, n_ticks=n)

    # 240 kWh above the 20 % reserve, 70 % extractable at -25 C, 95 % discharge efficiency
    assert result.ev_discharged_kwh_by_fleet_type[FleetType.private] == pytest.approx(
        240.0 * 0.7 * 0.95, rel=0.01
    )
    assert min(controller.ev_soc) == pytest.approx(0.2, abs=1e-4)


def test_charging_fills_the_pack_to_its_nominal_ceiling_even_in_the_cold():
    city = _city()
    controller = _Fixed(Actions(der_setpoints_kw={"ev-c1": 100.0}), cut=frozenset())
    n = 4 * TICKS_PER_HOUR
    stepper = Stepper(city=city, hazard_events=(), weather_by_tick=(-25.0,) * n, start=START,
                      ev_clusters=(_ev(soc=0.5),))
    stepper.run(controller, n_ticks=n)

    assert max(controller.ev_soc) == pytest.approx(1.0)


def test_the_engine_dispatches_only_the_v2g_pool_of_a_fleets_energy():
    runtime = ev_cluster_runtime(_ev(soc=0.8, reserve=0.2, v2g=0.25), hour=0, temp_c=20.0)

    assert runtime.available_kwh == pytest.approx(60.0)  # (0.8 - 0.2) x 25 % of 400 kWh
    assert runtime.available_kw_charge == pytest.approx(25.0)  # only the V2G cars' chargers
    assert runtime.available_kw_discharge == pytest.approx(25.0)


def _chain_city() -> City:
    """A(genset, dark) - B(energised) - C(hospital, dark)."""
    cells = tuple(
        Cell(id=cid, district_id="d1", group_id="1.1", polygon=SQUARE, centroid_lat=59.4,
             centroid_lon=24.7, population_estimate=0, breaker_closed=True, energised=True)
        for cid in ("A", "B", "C")
    )
    hospital = Site(id="h", name="H", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7,
                    cell_id="C", floor_area_m2=2000.0)
    edges = (FeederEdge(a="A", b="B", cap_kw=4000.0, energised=True),
             FeederEdge(a="B", b="C", cap_kw=4000.0, energised=True))
    return City(id="tallinn", name="T", bbox=(0, 0, 1, 1),
                districts=(District(id="d1", name="D1", polygon=SQUARE, cell_ids=("A", "B", "C")),),
                cells=cells, sites=(hospital,), edges=edges)


def _run_chain(damaged: frozenset[frozenset[str]]):
    city = _chain_city()
    outage = HazardEvent(trigger_tick=0, affected_cell_ids=frozenset({"A", "C"}),
                         curve=RestorationCurve.STEP, restoration_start_tick=99)
    genset = Genset(id="g", cell_id="A", kw=2000.0, fuel_hours=10.0, min_load_frac=0.0)
    stepper = Stepper(city=city, hazard_events=(outage,), weather_by_tick=(-10.0,) * 4, start=START,
                      gensets=(genset,), damaged_edges=damaged)
    return stepper.run(_Fixed(Actions(genset_on={"g": True}), cut=frozenset()), n_ticks=4)


def test_stepper_backfeeds_a_dark_hospital_through_a_reenergised_neighbour():
    result = _run_chain(frozenset())
    assert result.essential_shed_kwh_by_tier[Tier.T0] == pytest.approx(0.0)
    assert result.genset_fuel_kwh_used > 0.0


def test_stepper_does_not_backfeed_across_a_damaged_tie():
    result = _run_chain(frozenset({frozenset({"B", "C"})}))
    assert result.essential_shed_kwh_by_tier[Tier.T0] > 0.0
    assert result.genset_fuel_kwh_used == pytest.approx(0.0)


def test_stepper_enforces_the_import_cap_on_a_controller_that_sheds_nothing():
    city = _city(population=3000)
    n = 4
    uncapped = Stepper(city=city, hazard_events=(), weather_by_tick=(-10.0,) * n, start=START)
    base = uncapped.run(_Fixed(Actions(), cut=frozenset()), n_ticks=n)
    served_kw = sum(base.essential_served_kwh_by_tier.values()) + sum(
        base.comfort_served_kwh_by_tier.values()
    )
    cap_kw = 0.5 * served_kw / (n * 0.25)

    capped = Stepper(city=city, hazard_events=(), weather_by_tick=(-10.0,) * n, start=START,
                     grid_import_cap_kw=cap_kw).run(_Fixed(Actions(), cut=frozenset()), n_ticks=n)
    served_capped_kwh = (sum(capped.essential_served_kwh_by_tier.values())
                         + sum(capped.comfort_served_kwh_by_tier.values()))
    assert served_capped_kwh <= cap_kw * n * 0.25 + 1e-6
    assert capped.import_cap_shed_kwh == pytest.approx(served_kw - served_capped_kwh, rel=1e-6)
    assert capped.ticks_import_cap_enforced == n


def test_a_tier_exempt_cut_cell_still_charges_from_its_priority_feeder():
    """A tier-exempt cut keeps T0-D..T2 on the grid, so the cell is still grid-served for charging."""

    class _ExemptCharge:
        def decide(self, state, forecast):
            return Actions(forced_off_cells=frozenset({"c1"}), tier_exempt=True,
                           der_setpoints_kw={"ev-c1": 40.0})

    stepper = Stepper(city=_city(), hazard_events=(), weather_by_tick=(20.0,) * 4, start=START,
                      ev_clusters=(_ev(soc=0.5),))
    result = stepper.run(_ExemptCharge(), n_ticks=4)
    assert result.charged_kwh_by_asset.get("ev-c1", 0.0) > 0.0
