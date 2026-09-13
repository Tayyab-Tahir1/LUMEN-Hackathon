"""Dynamic shelter activation once the risk engine reaches Readiness/Emergency (S4-fixes M4)."""

from __future__ import annotations

from datetime import datetime

from lumen_sim.domain import Cell, City, District, Site, Tier
from lumen_sim.engine.baselines import TallinnLineRotation
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.engine.records import collect_ticks
from lumen_sim.engine.stepper import Stepper
from lumen_sim.risk.signals import make_signal


def _city() -> City:
    cell = Cell(
        id="c1", district_id="d1", group_id="1.1", polygon={"type": "Polygon", "coordinates": []},
        centroid_lat=59.4, centroid_lon=24.7, population_estimate=1000,
        breaker_closed=True, energised=True,
    )
    shelter = Site(
        id="shelter-1", name="School shelter", tier=Tier.T1, kind="shelter",
        lat=59.4, lon=24.7, cell_id="c1", floor_area_m2=2000.0,
    )
    return City(
        id="toy", name="Toy", bbox=(24.6, 59.3, 24.8, 59.5),
        districts=(District(id="d1", name="D1", cell_ids=("c1",)),),
        cells=(cell,), sites=(shelter,), edges=(),
    )


def _stepper(risk_signals_by_tick) -> Stepper:
    city = _city()
    event = HazardEvent(
        trigger_tick=1, affected_cell_ids=frozenset({"c1"}), curve=RestorationCurve.STEP,
        restoration_start_tick=10,
    )
    return Stepper(
        city=city, hazard_events=(event,), weather_by_tick=tuple(0.0 for _ in range(4)),
        start=datetime(2026, 1, 15), risk_signals_by_tick=risk_signals_by_tick,
    )


def test_no_risk_engine_never_activates_dynamically():
    controller = TallinnLineRotation(critical_cell_ids=frozenset())
    ticks = collect_ticks(lambda on_tick: _stepper({}).run(controller, 4, on_tick=on_tick))
    assert all(t.activated_shelter_ids == [] for t in ticks)


def test_shelter_activates_once_readiness_reached_in_a_dark_cell():
    # A single Emergency-severity signal from tick 0 escalates immediately (no hysteresis needed
    # to go up), so by tick 1 (when c1 goes dark) the state machine is already at Emergency.
    hot_signal = make_signal("security_cyber_indicator", 0.95)
    signals_by_tick = {t: (hot_signal,) for t in range(4)}
    ticks = collect_ticks(
        lambda on_tick: _stepper(signals_by_tick).run(
            TallinnLineRotation(critical_cell_ids=frozenset()), 4, on_tick=on_tick
        )
    )
    assert ticks[0].activated_shelter_ids == []  # cell still energised at tick 0
    assert ticks[1].activated_shelter_ids == ["shelter-1"]  # dark + risk >= readiness
