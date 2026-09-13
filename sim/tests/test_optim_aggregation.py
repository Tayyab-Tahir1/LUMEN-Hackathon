"""Charger disaggregation (S2's deferred `ChargerFleet`) and EV-cluster -> MILP storage specs."""

from __future__ import annotations

import pytest

from lumen_sim.data.chargers import Charger, ChargerStatus
from lumen_sim.domain import Battery, EVCluster, FleetType, Tier
from lumen_sim.engine.der_dynamics import ev_cluster_runtime, v2g_pool_capacity_kwh
from lumen_sim.optim.aggregation import (
    ChargerFleet,
    battery_storage_specs,
    ev_cluster_storage_specs,
)
from lumen_sim.optim.model import solve_dispatch
from lumen_sim.optim.problem import LoadSpec, OptimProblem

FLAT_AVAILABILITY = (1.0,) * 24


def _charger(cid: str, max_kw: float, connected: bool = True, status=ChargerStatus.AVAILABLE) -> Charger:
    return Charger(id=cid, cell_id="c1", max_kw=max_kw, status=status, connected=connected)


def _fleet(*chargers: Charger) -> ChargerFleet:
    return ChargerFleet(cluster_id="ev-c1", cell_id="c1", chargers=tuple(chargers))


def test_charge_setpoint_is_split_by_headroom_and_sums_to_the_cluster_request():
    fleet = _fleet(_charger("a", 10.0), _charger("b", 30.0))
    applied = fleet.apply_cluster_setpoint(20.0)

    assert applied.total_setpoint_kw == pytest.approx(20.0)
    by_id = {c.id: c.setpoint_kw for c in applied.chargers}
    assert by_id["a"] == pytest.approx(5.0)
    assert by_id["b"] == pytest.approx(15.0)


def test_discharge_setpoint_is_split_by_headroom_and_sums_to_the_cluster_request():
    fleet = _fleet(_charger("a", 10.0), _charger("b", 30.0))
    applied = fleet.apply_cluster_setpoint(-20.0)

    assert applied.total_setpoint_kw == pytest.approx(-20.0)
    by_id = {c.id: c.setpoint_kw for c in applied.chargers}
    assert by_id["a"] == pytest.approx(-5.0)
    assert by_id["b"] == pytest.approx(-15.0)


def test_faulted_and_disconnected_chargers_are_skipped_and_left_at_zero():
    fleet = _fleet(
        _charger("ok", 10.0),
        _charger("faulted", 100.0, status=ChargerStatus.FAULTED),
        _charger("unplugged", 100.0, connected=False),
    )
    applied = fleet.apply_cluster_setpoint(8.0)

    by_id = {c.id: c.setpoint_kw for c in applied.chargers}
    assert by_id["faulted"] == 0.0
    assert by_id["unplugged"] == 0.0
    assert by_id["ok"] == pytest.approx(8.0)
    assert applied.total_setpoint_kw == pytest.approx(8.0)


def test_a_request_beyond_fleet_headroom_is_clamped_to_the_fleet_maximum():
    fleet = _fleet(_charger("a", 10.0), _charger("b", 10.0))
    applied = fleet.apply_cluster_setpoint(100.0)

    assert applied.total_setpoint_kw == pytest.approx(20.0)
    assert all(c.setpoint_kw == pytest.approx(10.0) for c in applied.chargers)


def test_headroom_of_an_empty_or_all_faulted_fleet_is_zero_and_dispatch_is_a_no_op():
    fleet = _fleet(_charger("faulted", 100.0, status=ChargerStatus.FAULTED))
    assert fleet.charge_headroom_kw == 0.0
    assert fleet.discharge_headroom_kw == 0.0
    assert fleet.apply_cluster_setpoint(50.0).total_setpoint_kw == 0.0


def _cluster(**overrides) -> EVCluster:
    base = dict(
        id="ev-c1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=10,
        capacity_kwh_total=600.0, p_charge_kw_total=110.0, p_discharge_kw_total=110.0,
        v2g_share=1.0, soc_mean=0.6, reserve_soc_mean=0.3,
        availability_by_hour=FLAT_AVAILABILITY,
    )
    base.update(overrides)
    return EVCluster(**base)


def test_ev_cluster_spec_carries_reserve_floor_and_availability_scaled_power():
    cluster = _cluster(availability_by_hour=(0.5,) * 24)
    (spec,) = ev_cluster_storage_specs(
        (cluster,), energy_kwh_by_cluster={"ev-c1": 360.0}, start_hour=0, temps_c=(20.0,) * 4,
    )

    assert spec.id == "ev-c1"
    assert spec.cell_id == "c1"
    assert spec.energy_kwh_0 == pytest.approx(360.0)
    assert spec.reserve_kwh == pytest.approx(180.0)  # 0.3 * 600
    assert spec.p_charge_kw[0] == pytest.approx(55.0)  # 110 * 0.5 availability
    assert spec.p_discharge_kw[0] == pytest.approx(55.0)


def test_cold_derates_extraction_and_discharge_power_but_not_the_pack_ceiling():
    cluster = _cluster()
    (warm,) = ev_cluster_storage_specs(
        (cluster,), energy_kwh_by_cluster={"ev-c1": 360.0}, start_hour=0, temps_c=(20.0,) * 4,
    )
    (cold,) = ev_cluster_storage_specs(
        (cluster,), energy_kwh_by_cluster={"ev-c1": 360.0}, start_hour=0, temps_c=(-25.0,) * 4,
    )

    assert cold.usable_kwh[0] == warm.usable_kwh[0]
    assert warm.extraction_factor[0] == pytest.approx(1.0)
    assert cold.extraction_factor[0] == pytest.approx(0.7)
    assert cold.p_discharge_kw[0] < warm.p_discharge_kw[0]


def test_only_the_v2g_pool_of_a_fleet_is_dispatchable_on_both_energy_and_power():
    cluster = _cluster(v2g_share=0.25, p_discharge_kw_total=27.5)  # 600 kWh fleet -> 150 kWh pool
    (spec,) = ev_cluster_storage_specs(
        (cluster,), energy_kwh_by_cluster={}, start_hour=0, temps_c=(20.0,) * 2
    )

    assert spec.usable_kwh[0] == pytest.approx(150.0)
    assert spec.reserve_kwh == pytest.approx(45.0)  # 0.3 x 150
    assert spec.energy_kwh_0 == pytest.approx(90.0)  # 0.6 x 150
    assert spec.p_charge_kw[0] == pytest.approx(27.5)  # 110 kW x 25 %
    assert spec.p_discharge_kw[0] == pytest.approx(27.5)


def test_the_model_extracts_exactly_what_the_engine_reports_as_available():
    """H3: one cold convention on both sides -- the energy the MILP can plan to deliver from a pack
    equals the engine's `available_kwh` (times the discharge efficiency)."""
    cluster = _cluster(v2g_share=0.5, p_discharge_kw_total=55.0)
    temp_c, n = -15.0, 64
    runtime = ev_cluster_runtime(cluster, hour=0, temp_c=temp_c)
    (spec,) = ev_cluster_storage_specs(
        (cluster,), {cluster.id: v2g_pool_capacity_kwh(cluster) * cluster.soc_mean},
        start_hour=0, temps_c=(temp_c,) * n,
    )
    problem = OptimProblem(
        cells=("c1",), n_ticks=n, loads=(LoadSpec("c1", Tier.T0, (1000.0,) * n, (0.0,) * n),),
        storages=(spec,),
    )
    solution = solve_dispatch(problem, time_limit_s=20.0, mip_gap=0.0)
    delivered_kwh = sum(solution.storage_discharge_kw[(spec.id, t)] for t in range(n)) * 0.25

    assert delivered_kwh / spec.eta_discharge == pytest.approx(runtime.available_kwh, rel=1e-6)


def test_a_non_v2g_cluster_offers_no_discharge_power():
    # synth_fleet bakes the V2G share into the discharge rating, so a non-V2G cluster has none
    cluster = _cluster(v2g_share=0.0, p_discharge_kw_total=0.0)
    (spec,) = ev_cluster_storage_specs(
        (cluster,), energy_kwh_by_cluster={"ev-c1": 360.0}, start_hour=0, temps_c=(20.0,) * 4,
    )
    assert all(p == 0.0 for p in spec.p_discharge_kw)


def test_battery_specs_use_the_full_capacity_with_no_reserve():
    battery = Battery(id="bat-1", cell_id="c1", capacity_kwh=100.0, p_charge_kw=20.0,
                      p_discharge_kw=25.0, soc=0.4)
    (spec,) = battery_storage_specs((battery,), energy_kwh_by_battery={"bat-1": 40.0}, n_ticks=3)

    assert spec.energy_kwh_0 == pytest.approx(40.0)
    assert spec.reserve_kwh == 0.0
    assert spec.usable_kwh == (100.0, 100.0, 100.0)
    assert spec.p_charge_kw == (20.0, 20.0, 20.0)
    assert spec.p_discharge_kw == (25.0, 25.0, 25.0)


def test_the_v2g_share_already_in_the_discharge_rating_is_not_applied_a_second_time():
    """`synth_fleet` sets p_discharge_kw_total = n x V2G share x charger kW; re-multiplying by
    `v2g_share` would square the derate (15 % -> 2.25 % for private cars)."""
    cluster = _cluster(v2g_share=0.15, p_discharge_kw_total=16.5)
    (spec,) = ev_cluster_storage_specs(
        (cluster,), energy_kwh_by_cluster={"ev-c1": 360.0}, start_hour=0, temps_c=(20.0,) * 4,
    )
    assert spec.p_discharge_kw[0] == pytest.approx(16.5)
