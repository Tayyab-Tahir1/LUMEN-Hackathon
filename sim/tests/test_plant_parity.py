"""Parity: a live session through `SimulatedPlant` is the batch `Stepper` run (docs/LIVE.md §4).

`SimulatedPlant` uses the Stepper's own controller callback as the plant seam, so this is a
structural claim, not a statistical one -- the two paths execute the same physics in the same
order. These tests assert it record for record, which is what makes every other number a live
session reports comparable with a batch run's.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.state import Actions, ForecastWindow, SimState
from lumen_sim.plant.runner import LiveRunner
from lumen_sim.plant.safety import LiveMode, SafetyGate
from lumen_sim.plant.simulated import SimulatedPlant
from lumen_sim.plant.twin import TwinPrior
from lumen_sim.scenarios.assets import build_baselines

START = datetime(2026, 1, 15, 0, 0, tzinfo=UTC)
N_TICKS = 8

#: Fields the live path deliberately rewrites: the runner stamps its own telemetry-health risk
#: scores and a `live_mode` alert on every record (docs/LIVE.md §5). Everything else must match.
_LIVE_ONLY_FIELDS = ("risk", "alerts")


class NoopController:
    """Stands in for Lumen on the runner side when the test is about the plant path."""

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        return Actions()


def build_twin() -> TwinPrior:
    return TwinPrior.from_scenario(
        "tallinn_coldsnap", start=START, horizon_ticks=N_TICKS + 4, hazard_aware=True
    )


def compare(batch: TickRecord, live: TickRecord) -> None:
    left = batch.model_dump(mode="json")
    right = live.model_dump(mode="json")
    for field in _LIVE_ONLY_FIELDS:
        left.pop(field)
        right.pop(field)
    assert left == right


def run_both(controller_name: str, n_ticks: int = N_TICKS) -> tuple[list[TickRecord], list[TickRecord]]:
    batch_twin = build_twin()
    batch: list[TickRecord] = []
    batch_twin.stepper.run(
        build_baselines(batch_twin.ctx.city, batch_twin.ctx.fleet)[controller_name],
        n_ticks,
        on_tick=batch.append,
    )

    live_twin = build_twin()
    plant = SimulatedPlant(
        live_twin,
        build_baselines(live_twin.ctx.city, live_twin.ctx.fleet)[controller_name],
        n_ticks=n_ticks,
    )
    runner = LiveRunner(
        plant=plant, controller=NoopController(), twin=live_twin,
        gate=SafetyGate(mode=LiveMode.advisory), accel=1e9,
    )
    try:
        runner.run(max_ticks=n_ticks)
    finally:
        plant.close()
    assert runner.error is None
    return batch, runner.records()


@pytest.mark.parametrize(
    "controller_name", ["tallinn_line_rotation", "valencia_gensets_only", "lviv_groups_diesel"]
)
def test_simulated_plant_reproduces_the_batch_run_record_for_record(controller_name):
    batch, live = run_both(controller_name)

    assert len(live) == len(batch) == N_TICKS
    for batch_record, live_record in zip(batch, live, strict=True):
        compare(batch_record, live_record)


def test_energy_totals_derived_from_the_two_paths_agree():
    batch, live = run_both("lviv_groups_diesel")

    def served_kwh(records: list[TickRecord]) -> float:
        return sum(row.essential_served_kw for r in records for row in r.cells) * 0.25

    assert served_kwh(live) == pytest.approx(served_kwh(batch))


def test_the_live_path_adds_its_mode_alert_and_telemetry_health_risk():
    _, live = run_both("tallinn_line_rotation", n_ticks=2)

    assert ("live_mode", "advisory") in {(a.kind, a.detail) for a in live[0].alerts}
    assert live[0].risk["telemetry_cells_degraded"] == 0.0  # a simulator sees everything


@pytest.mark.slow
def test_the_milp_path_is_identical_through_the_plant_port():
    """The headline controller, through the port, tick for tick. Seconds, not milliseconds."""
    from lumen_sim.api.registry import build_controller

    n_ticks = 4
    batch_twin = build_twin()
    batch: list[TickRecord] = []
    batch_twin.stepper.run(build_controller("lumen_milp", batch_twin.ctx), n_ticks, on_tick=batch.append)

    live_twin = build_twin()
    plant = SimulatedPlant(live_twin, build_controller("lumen_milp", live_twin.ctx), n_ticks=n_ticks)
    runner = LiveRunner(
        plant=plant, controller=NoopController(), twin=live_twin,
        gate=SafetyGate(mode=LiveMode.advisory), accel=1e9,
    )
    try:
        runner.run(max_ticks=n_ticks)
    finally:
        plant.close()

    assert runner.error is None
    for batch_record, live_record in zip(batch, runner.records(), strict=True):
        compare(batch_record, live_record)
