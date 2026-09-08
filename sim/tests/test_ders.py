import pytest
from pydantic import ValidationError

from lumen_sim.domain.ders import PV, Battery, EVCluster, FleetType, Genset


def make_ev_cluster(**overrides) -> EVCluster:
    fields = dict(
        id="ev-cluster-1",
        cell_id="cell-1",
        fleet_type=FleetType.private,
        n_vehicles=50,
        capacity_kwh_total=2500.0,
        p_charge_kw_total=500.0,
        p_discharge_kw_total=400.0,
        v2g_share=0.15,
        soc_mean=0.6,
        reserve_soc_mean=0.3,
        availability_by_hour=[0.5] * 24,
    )
    fields.update(overrides)
    return EVCluster(**fields)


def test_ev_cluster_accepts_valid_fields():
    cluster = make_ev_cluster()
    assert cluster.id == "ev-cluster-1"
    assert cluster.fleet_type is FleetType.private


def test_ev_cluster_rejects_negative_capacity_kwh():
    with pytest.raises(ValidationError):
        make_ev_cluster(capacity_kwh_total=-1)


def test_ev_cluster_rejects_negative_charge_kw():
    with pytest.raises(ValidationError):
        make_ev_cluster(p_charge_kw_total=-1)


def test_ev_cluster_requires_24_hour_availability():
    with pytest.raises(ValidationError):
        make_ev_cluster(availability_by_hour=[0.5] * 23)


def test_ev_cluster_rejects_availability_outside_unit_range():
    with pytest.raises(ValidationError):
        make_ev_cluster(availability_by_hour=[0.5] * 23 + [1.5])


def test_ev_cluster_rejects_v2g_share_outside_unit_range():
    with pytest.raises(ValidationError):
        make_ev_cluster(v2g_share=1.5)


def test_battery_has_id_and_rejects_negative_capacity():
    battery = Battery(
        id="battery-1", cell_id="cell-1", capacity_kwh=100, p_charge_kw=20, p_discharge_kw=20, soc=0.5
    )
    assert battery.id == "battery-1"
    with pytest.raises(ValidationError):
        Battery(
            id="battery-2", cell_id="cell-1", capacity_kwh=-1, p_charge_kw=20, p_discharge_kw=20, soc=0.5
        )


def test_pv_has_id_and_rejects_negative_capacity():
    pv = PV(id="pv-1", cell_id="cell-1", capacity_kw=50)
    assert pv.id == "pv-1"
    with pytest.raises(ValidationError):
        PV(id="pv-2", cell_id="cell-1", capacity_kw=-1)


def test_genset_has_id_and_rejects_negative_fuel_hours():
    genset = Genset(id="genset-1", cell_id="cell-1", kw=100, fuel_hours=48, min_load_frac=0.3)
    assert genset.id == "genset-1"
    with pytest.raises(ValidationError):
        Genset(id="genset-2", cell_id="cell-1", kw=100, fuel_hours=-1, min_load_frac=0.3)
