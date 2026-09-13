from lumen_sim.data.synth_fleet import cold_weather_capacity_factor
from lumen_sim.domain import Battery, EVCluster, FleetType, Genset
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.der_dynamics import battery_runtime, ev_cluster_runtime, genset_runtime


def make_ev_cluster(**overrides) -> EVCluster:
    fields = dict(
        id="ev-1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=100,
        capacity_kwh_total=6_000.0, p_charge_kw_total=1_100.0, p_discharge_kw_total=165.0,
        v2g_share=0.15, soc_mean=0.6, reserve_soc_mean=0.3,
        availability_by_hour=tuple(0.8 if h < 6 else 0.3 for h in range(24)),
    )
    fields.update(overrides)
    return EVCluster(**fields)


def test_ev_cluster_runtime_available_kwh_is_above_reserve_floor_only():
    cluster = make_ev_cluster(soc_mean=0.6, reserve_soc_mean=0.3, capacity_kwh_total=1000.0)
    runtime = ev_cluster_runtime(cluster, hour=2, temp_c=20.0)
    # only the V2G pool is dispatchable: 30 % of its 150 kWh (15 % of 1000 kWh) is above reserve,
    # no cold derate at 20 C
    assert runtime.available_kwh == 45.0


def test_ev_cluster_runtime_never_goes_negative_when_soc_below_reserve():
    cluster = make_ev_cluster(soc_mean=0.2, reserve_soc_mean=0.3, capacity_kwh_total=1000.0)
    runtime = ev_cluster_runtime(cluster, hour=2, temp_c=20.0)
    assert runtime.available_kwh == 0.0


def test_ev_cluster_runtime_applies_cold_derate_to_available_kwh():
    cluster = make_ev_cluster(soc_mean=0.6, reserve_soc_mean=0.3, capacity_kwh_total=1000.0)
    warm = ev_cluster_runtime(cluster, hour=2, temp_c=20.0)
    cold = ev_cluster_runtime(cluster, hour=2, temp_c=-25.0)
    assert cold.available_kwh == warm.available_kwh * cold_weather_capacity_factor(-25.0)
    assert cold.available_kwh < warm.available_kwh


def test_ev_cluster_runtime_scales_power_by_hourly_availability():
    cluster = make_ev_cluster(availability_by_hour=tuple(0.8 if h < 6 else 0.3 for h in range(24)))
    night = ev_cluster_runtime(cluster, hour=2, temp_c=20.0)
    day = ev_cluster_runtime(cluster, hour=14, temp_c=20.0)
    assert night.available_kw_charge > day.available_kw_charge
    # the pool's share of the plugged-in charge rating
    assert night.available_kw_charge == cluster.p_charge_kw_total * 0.8 * cluster.v2g_share


def test_genset_runtime_on_when_backup_needed_and_fuel_covers_min_load():
    genset = Genset(id="g1", cell_id="c1", kw=100.0, fuel_hours=48.0, min_load_frac=0.3)
    runtime = genset_runtime(genset, fuel_kwh=100.0 * 48.0, needs_backup=True)
    assert runtime.on is True
    assert runtime.fuel_kwh == 4_800.0


def test_genset_runtime_off_when_fuel_below_min_load_requirement():
    genset = Genset(id="g1", cell_id="c1", kw=100.0, fuel_hours=48.0, min_load_frac=0.3)
    # remaining fuel can't even cover one tick at min-load (30kW * TICK_HOURS)
    tiny_fuel = 30.0 * TICK_HOURS * 0.5
    runtime = genset_runtime(genset, fuel_kwh=tiny_fuel, needs_backup=True)
    assert runtime.on is False


def test_genset_runtime_off_when_backup_not_needed_even_with_fuel():
    genset = Genset(id="g1", cell_id="c1", kw=100.0, fuel_hours=48.0, min_load_frac=0.3)
    runtime = genset_runtime(genset, fuel_kwh=4_800.0, needs_backup=False)
    assert runtime.on is False


def test_battery_runtime_copies_static_fields():
    battery = Battery(
        id="b1", cell_id="c1", capacity_kwh=500.0, p_charge_kw=50.0, p_discharge_kw=50.0, soc=0.8
    )
    runtime = battery_runtime(battery)
    assert runtime.soc == 0.8
    assert runtime.capacity_kwh == 500.0
