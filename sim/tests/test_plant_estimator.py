"""State estimation from partial telemetry: the twin is the prior (docs/LIVE.md §1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from lumen_sim.domain import Tier
from lumen_sim.plant.estimator import EstimationFailed, StateEstimator
from lumen_sim.plant.point_map import PointMap
from lumen_sim.plant.port import Quality
from lumen_sim.plant.telemetry import TelemetryBuffer, TelemetryPoint
from lumen_sim.plant.twin import TwinPrior

START = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)
CELL = "haabersti-c0"
OTHER = "haabersti-c1"


@pytest.fixture(scope="module")
def twin() -> TwinPrior:
    return TwinPrior.from_scenario("tallinn_coldsnap", start=START, horizon_ticks=48)


def make_map(rows: list[dict]) -> PointMap:
    return PointMap.load({"points": rows})


def estimator_for(twin: TwinPrior, rows: list[dict]) -> StateEstimator:
    return StateEstimator(point_map=make_map(rows), twin=twin)


def buffer_with(points: list[TelemetryPoint], *, now: datetime = START) -> dict:
    buffer = TelemetryBuffer()
    buffer.ingest(points, received_at=now)
    return buffer.snapshot()


# --- the twin fills everything nobody maps -----------------------------------------------------


def test_an_empty_point_map_still_yields_a_complete_state(twin):
    snapshot = estimator_for(twin, []).estimate(tick=0, now=START, values={})

    assert snapshot.state.demand_by_cell.keys() == {c.id for c in twin.city.cells}
    assert snapshot.state.energised_cells == twin.all_cell_ids
    assert snapshot.state.weather_now_c == twin.temperature_c(0)
    assert snapshot.quality == ()
    assert snapshot.degraded_cell_ids == frozenset()


def test_a_measured_tier_total_replaces_the_prior_and_keeps_its_essential_share(twin):
    est = estimator_for(twin, [{"tag": "P", "target": f"cell.{CELL}.tier.T3.demand_kw"}])
    prior = twin.demand_by_cell(0)[CELL][Tier.T3]
    share = prior.essential_kw / prior.total_kw

    snapshot = est.estimate(
        tick=0, now=START, values=buffer_with([TelemetryPoint("P", 400.0, START)])
    )
    measured = snapshot.state.demand_by_cell[CELL][Tier.T3]

    assert measured.total_kw == pytest.approx(400.0)
    assert measured.essential_kw == pytest.approx(400.0 * share)
    # every other cell is still the twin's own number
    assert snapshot.state.demand_by_cell[OTHER] == twin.demand_by_cell(0)[OTHER]


def test_units_are_converted_on_the_way_in(twin):
    est = estimator_for(
        twin, [{"tag": "P", "target": f"cell.{CELL}.tier.T3.demand_kw", "unit": "mw"}]
    )
    snapshot = est.estimate(tick=0, now=START, values=buffer_with([TelemetryPoint("P", 1.5, START)]))

    assert snapshot.state.demand_by_cell[CELL][Tier.T3].total_kw == pytest.approx(1500.0)


# --- freshness and degraded mode ---------------------------------------------------------------


def test_a_fresh_point_is_good_and_degrades_nothing(twin):
    est = estimator_for(twin, [{"tag": "B", "target": f"cell.{CELL}.energised", "max_age_s": 120}])
    snapshot = est.estimate(
        tick=0, now=START, values=buffer_with([TelemetryPoint("B", "open", START)])
    )

    assert snapshot.quality[0].quality is Quality.good
    assert CELL not in snapshot.state.energised_cells
    assert snapshot.degraded_cell_ids == frozenset()


def test_a_point_past_its_max_age_is_stale_and_degrades_its_cell(twin):
    est = estimator_for(twin, [{"tag": "B", "target": f"cell.{CELL}.energised", "max_age_s": 120}])
    now = START + timedelta(minutes=10)
    snapshot = est.estimate(tick=0, now=now, values=buffer_with([TelemetryPoint("B", 0, START)]))

    assert snapshot.quality[0].quality is Quality.stale
    assert snapshot.quality[0].age_s == pytest.approx(600.0)
    assert snapshot.degraded_cell_ids == frozenset({CELL})
    # `substitute: model` -> the twin's own value, so the cell is back to energised
    assert CELL in snapshot.state.energised_cells


def test_a_point_that_never_arrives_is_missing_and_degrades_its_cell(twin):
    est = estimator_for(twin, [{"tag": "B", "target": f"cell.{CELL}.energised"}])
    snapshot = est.estimate(tick=0, now=START, values={})

    assert snapshot.quality[0].quality is Quality.missing
    assert snapshot.degraded_cell_ids == frozenset({CELL})


def test_a_source_flagged_bad_reading_is_substituted_and_degrades(twin):
    est = estimator_for(twin, [{"tag": "B", "target": f"cell.{CELL}.energised"}])
    snapshot = est.estimate(
        tick=0, now=START, values=buffer_with([TelemetryPoint("B", 0, START, quality="BAD")])
    )

    assert snapshot.quality[0].quality is Quality.substituted
    assert snapshot.degraded_cell_ids == frozenset({CELL})


def test_last_good_policy_holds_the_previous_reading(twin):
    est = estimator_for(
        twin,
        [{"tag": "F", "target": "grid.import_cap_kw", "max_age_s": 60, "substitute": "last_good"}],
    )
    est.estimate(tick=0, now=START, values=buffer_with([TelemetryPoint("F", 300_000.0, START)]))

    later = START + timedelta(minutes=30)
    snapshot = est.estimate(
        tick=1, now=later, values=buffer_with([TelemetryPoint("F", 300_000.0, START)])
    )

    assert snapshot.quality[0].quality is Quality.stale
    assert snapshot.quality[0].source == "last_good"
    assert snapshot.state.grid_import_cap_kw == pytest.approx(300_000.0)


def test_fail_policy_stops_and_names_the_tag(twin):
    est = estimator_for(twin, [{"tag": "CRITICAL", "target": "weather.temp_c", "substitute": "fail"}])
    with pytest.raises(EstimationFailed, match="CRITICAL"):
        est.estimate(tick=0, now=START, values={})


# --- topology -----------------------------------------------------------------------------------


def test_an_open_tie_becomes_a_damaged_edge_and_changes_the_islands(twin):
    rows = [
        {"tag": "B0", "target": f"cell.{CELL}.energised"},
        {"tag": "B1", "target": f"cell.{OTHER}.energised"},
        {"tag": "TIE", "target": f"feeder.{CELL}~{OTHER}.status"},
    ]
    est = StateEstimator(
        point_map=make_map(rows).validate_against_city(twin.city), twin=twin
    )
    dark_both = [TelemetryPoint("B0", 0, START), TelemetryPoint("B1", 0, START)]

    tied = est.estimate(tick=0, now=START, values=buffer_with([*dark_both, TelemetryPoint("TIE", 1, START)]))
    cut = est.estimate(tick=0, now=START, values=buffer_with([*dark_both, TelemetryPoint("TIE", 0, START)]))

    assert frozenset({CELL, OTHER}) in cut.state.damaged_edges
    assert frozenset({CELL, OTHER}) not in tied.state.damaged_edges
    tied_island = next(i for i in tied.state.islands if CELL in i)
    cut_island = next(i for i in cut.state.islands if CELL in i)
    assert OTHER in tied_island
    assert OTHER not in cut_island


def test_an_unresolved_feeder_pair_is_refused_at_estimation_time(twin):
    est = estimator_for(twin, [{"tag": "TIE", "target": f"feeder.{CELL}-{OTHER}.status"}])
    from lumen_sim.plant.point_map import PointMapError

    with pytest.raises(PointMapError, match="validate_against_city"):
        est.estimate(tick=0, now=START, values=buffer_with([TelemetryPoint("TIE", 0, START)]))


# --- DER ----------------------------------------------------------------------------------------


def test_soc_telemetry_overwrites_the_tracked_pack_energy(twin):
    cluster = twin.ctx.fleet.ev_clusters[0]
    est = estimator_for(
        twin, [{"tag": "SOC", "target": f"ev_cluster.{cluster.id}.soc", "unit": "percent"}]
    )
    snapshot = est.estimate(
        tick=0, now=START, values=buffer_with([TelemetryPoint("SOC", 30.0, START)])
    )
    runtime = next(c for c in snapshot.state.der.ev_clusters if c.id == cluster.id)

    assert runtime.soc_mean == pytest.approx(0.30)
    assert est.energy_kwh[cluster.id] == pytest.approx(0.30 * twin.capacity_kwh()[cluster.id])


def test_genset_fuel_telemetry_is_tracked_and_degrades_its_own_cell(twin):
    genset = twin.ctx.fleet.gensets[0]
    est = estimator_for(twin, [{"tag": "TANK", "target": f"genset.{genset.id}.fuel_kwh"}])

    good = est.estimate(tick=0, now=START, values=buffer_with([TelemetryPoint("TANK", 120.0, START)]))
    assert next(g for g in good.state.der.gensets if g.id == genset.id).fuel_kwh == pytest.approx(120.0)
    assert good.degraded_cell_ids == frozenset()

    stale = est.estimate(tick=1, now=START + timedelta(hours=5), values={})
    assert stale.degraded_cell_ids == frozenset({genset.cell_id})


# --- forecast -------------------------------------------------------------------------------------


def test_forecast_comes_from_the_twin_and_has_the_right_shape(twin):
    window = estimator_for(twin, []).forecast(tick=3, horizon_ticks=4)

    assert window.ticks == (4, 5, 6, 7)
    assert len(window.demand_by_cell) == 4
    assert window.temperature_c == tuple(twin.temperature_c(t) for t in (4, 5, 6, 7))


def test_newest_telemetry_timestamp_is_reported_for_the_watchdog(twin):
    est = estimator_for(
        twin,
        [{"tag": "A", "target": "weather.temp_c"}, {"tag": "B", "target": "grid.import_cap_kw"}],
    )
    later = START + timedelta(minutes=3)
    snapshot = est.estimate(
        tick=0,
        now=later,
        values=buffer_with([TelemetryPoint("A", -5.0, START), TelemetryPoint("B", 1.0, later)]),
    )

    assert snapshot.newest_telemetry_at == later
    assert snapshot.telemetry_age_s(later) == pytest.approx(0.0)


def test_an_unparseable_reading_is_substituted_rather_than_ending_the_session(twin):
    est = estimator_for(twin, [{"tag": "P", "target": f"cell.{CELL}.tier.T3.demand_kw"}])

    snapshot = est.estimate(
        tick=0, now=START, values=buffer_with([TelemetryPoint("P", "n/a", START)])
    )

    assert snapshot.quality[0].quality is Quality.substituted
    assert snapshot.degraded_cell_ids == frozenset({CELL})
    assert snapshot.state.demand_by_cell[CELL][Tier.T3] == twin.demand_by_cell(0)[CELL][Tier.T3]
