"""POST /compare: one scenario, every controller (docs/briefs/S4-lumen-api.md addendum:
"`run_compare` is the reference for the comparison endpoint"). Runs all four controllers on an
identical city/fleet/hazard-timeline off the event loop, in one background thread, and reports
each controller's KPIs once done.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from typing import Literal

from lumen_sim.api.registry import CONTROLLER_NAMES, build_context, build_controller
from lumen_sim.api.runs import build_stepper, wrap_for_risk
from lumen_sim.domain import SHELTER_KINDS
from lumen_sim.kpi import compute_kpis

logger = logging.getLogger(__name__)
CompareStatus = Literal["pending", "running", "completed", "failed"]


@dataclass
class CompareRun:
    id: str
    scenario_id: str
    n_ticks: int
    city_id: str = "tallinn"
    status: CompareStatus = "pending"
    error: str | None = None
    results: dict[str, dict] = field(default_factory=dict)


class CompareManager:
    def __init__(self) -> None:
        self._runs: dict[str, CompareRun] = {}
        self._lock = threading.Lock()

    def create(self, scenario_id: str, max_ticks: int | None = None, city_id: str = "tallinn") -> CompareRun:
        # raises KeyError (unknown scenario), InvalidCityIdError, FileNotFoundError (unknown city),
        # or ApplicabilityError (scenario not applicable to city_id) early -- routes_compare.py maps
        # each to its own status code (S8 pilot fix round 2 item 3: heatwave/dana_flood used to 500
        # here since city_id was never threaded through, so both always ran against Tallinn).
        ctx = build_context(scenario_id, city_id)
        total_ticks = len(ctx.scenario.weather_series_c)
        n_ticks = total_ticks if max_ticks is None else max(1, min(max_ticks, total_ticks))
        run = CompareRun(id=str(uuid.uuid4()), scenario_id=scenario_id, n_ticks=n_ticks, city_id=city_id)
        with self._lock:
            self._runs[run.id] = run
        run.status = "running"
        threading.Thread(target=self._execute, args=(run, scenario_id, city_id), daemon=True).start()
        return run

    def _execute(self, run: CompareRun, scenario_id: str, city_id: str) -> None:
        try:
            for name in CONTROLLER_NAMES:
                ctx = build_context(scenario_id, city_id)  # fresh city/fleet: no shared DER state
                controller = wrap_for_risk(build_controller(name, ctx), ctx, run.n_ticks)
                stepper = build_stepper(ctx, run.n_ticks)
                ticks: list = []
                result = stepper.run(controller, run.n_ticks, on_tick=ticks.append)
                # domain.SHELTER_KINDS (school/community_centre/sports_hall), not a literal
                # `kind == "shelter"` -- no real OSM pipeline ever tags a site that way (S8, Opus
                # review HIGH #5; same fix as api.replay_compute/engine.hub_assignment).
                shelter_sites = [s for s in ctx.city.sites if s.kind in SHELTER_KINDS]
                run.results[name] = compute_kpis(
                    city=ctx.city, result=result, ticks=ticks, ev_clusters=ctx.fleet.ev_clusters,
                    gensets=ctx.fleet.gensets, batteries=ctx.fleet.batteries,
                    shelter_sites=shelter_sites, weather_series_c=ctx.scenario.weather_series_c,
                    start=ctx.scenario.start,
                )
            run.status = "completed"
        except Exception as exc:  # noqa: BLE001 -- surfaced via GET /compare/{id}
            logger.exception("compare %s failed", run.id)
            run.status = "failed"
            run.error = str(exc)

    def get(self, compare_id: str) -> CompareRun | None:
        return self._runs.get(compare_id)
