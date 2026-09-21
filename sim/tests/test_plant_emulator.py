"""The SCADA emulator's encoder and generated point map, without starting a process."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from scada_emulator import (  # noqa: E402
    IMPORT_CAP_TAG,
    WEATHER_TAG,
    EmulatorConfig,
    TelemetryEncoder,
    default_config,
    demand_tag,
    energised_tag,
)

from lumen_sim.data.loaders import load_city  # noqa: E402
from lumen_sim.domain import Tier  # noqa: E402
from lumen_sim.plant.point_map import PointMap  # noqa: E402
from lumen_sim.plant.twin import TwinPrior  # noqa: E402

START = datetime(2026, 1, 15, 0, 0, tzinfo=UTC)
CELLS = ("haabersti-c0", "haabersti-c1", "haabersti-c10")


@pytest.fixture(scope="module")
def records():
    twin = TwinPrior.from_scenario("tallinn_coldsnap", start=START, horizon_ticks=12, hazard_aware=True)
    from lumen_sim.scenarios.assets import build_baselines

    out = []
    twin.stepper.run(
        build_baselines(twin.city, twin.ctx.fleet)["tallinn_line_rotation"], 6, on_tick=out.append
    )
    return twin, out


def test_the_generated_point_map_validates_against_the_city(records):
    twin, _ = records
    config = default_config(
        twin.city, twin.ctx.fleet, n_cells=6, freeze_cells=2, freeze_from=3, accel=900.0
    )
    point_map = PointMap.from_yaml(config.point_map_yaml()).validate_against_city(
        load_city("tallinn"), asset_ids=twin.asset_ids()
    )

    assert point_map.city_id == "tallinn"
    # one energised + three metered tiers per cell, plus SoC/fuel per mapped asset, plus the two
    # city-wide points
    expected = len(config.cell_ids) * 4 + len(config.cluster_ids) + len(config.genset_ids) + 2
    assert len(point_map.points) == expected


def test_max_age_scales_with_the_demo_clock():
    slow = EmulatorConfig(cell_ids=CELLS, accel=1.0)
    fast = EmulatorConfig(cell_ids=CELLS, accel=900.0)

    assert slow.max_age_s(3) == pytest.approx(2700.0)  # 3 x 15 minutes, real time
    assert fast.max_age_s(3) == pytest.approx(3.0)  # 3 x 1 second, at 900x
    assert fast.max_age_s(0.001) == pytest.approx(2.0)  # floored, never absurdly small


def test_every_emitted_tag_is_in_the_generated_point_map(records):
    twin, ticks = records
    config = default_config(
        twin.city, twin.ctx.fleet, n_cells=4, freeze_cells=1, freeze_from=None, accel=900.0
    )
    mapped = {p.tag for p in PointMap.from_yaml(config.point_map_yaml()).points}

    rows = TelemetryEncoder(config).rows(ticks[0], START)

    assert {row["tag"] for row in rows} <= mapped
    assert WEATHER_TAG in mapped
    assert IMPORT_CAP_TAG in mapped


def test_a_frozen_feed_keeps_its_old_timestamp_and_value(records):
    twin, ticks = records
    config = EmulatorConfig(cell_ids=CELLS, freeze_from_tick=2, freeze_cell_ids=CELLS[:1], noise_frac=0.0)
    encoder = TelemetryEncoder(config)

    before = {r["tag"]: r for r in encoder.rows(ticks[1], START)}
    after = {r["tag"]: r for r in encoder.rows(ticks[3], START + timedelta(minutes=30))}

    frozen_tag = energised_tag(CELLS[0])
    live_tag = energised_tag(CELLS[1])
    assert after[frozen_tag]["ts"] == before[frozen_tag]["ts"]  # the data stopped
    assert after[live_tag]["ts"] != before[live_tag]["ts"]  # the packets kept coming


def test_freezing_one_cell_does_not_freeze_its_prefix_neighbours(records):
    """`HAABERSTI-C1` is a prefix of `HAABERSTI-C10`: the frozen set is built from tags, not text."""
    twin, ticks = records
    config = EmulatorConfig(
        cell_ids=CELLS, freeze_from_tick=1, freeze_cell_ids=("haabersti-c1",), noise_frac=0.0
    )
    encoder = TelemetryEncoder(config)
    encoder.rows(ticks[0], START)
    after = {r["tag"]: r for r in encoder.rows(ticks[2], START + timedelta(minutes=30))}

    assert after[energised_tag("haabersti-c1")]["ts"] == START.isoformat()
    assert after[energised_tag("haabersti-c10")]["ts"] != START.isoformat()


def test_demand_rows_carry_the_tick_s_total_demand(records):
    twin, ticks = records
    config = EmulatorConfig(cell_ids=CELLS, noise_frac=0.0)
    rows = {r["tag"]: r["value"] for r in TelemetryEncoder(config).rows(ticks[0], START)}

    record_total = sum(
        row.essential_served_kw + row.essential_shed_kw + row.comfort_served_kw + row.comfort_shed_kw
        for row in ticks[0].cells
        if row.cell_id == CELLS[0] and row.tier == Tier.T3.value
    )
    assert rows[demand_tag(CELLS[0], Tier.T3)] == pytest.approx(record_total)


def test_dropped_points_are_simply_absent(records):
    twin, ticks = records
    config = EmulatorConfig(cell_ids=CELLS, drop_probability=1.0)

    assert TelemetryEncoder(config).rows(ticks[0], START) == []
