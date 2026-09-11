"""Current-practice controllers: the documented baseline each city actually runs today.

Every controller implements the widened `Controller` protocol (S2-fixes H1) the S3 MILP will also
implement: `decide(state, forecast) -> Actions` is a pure function of the tick's `SimState` (see
docs/ENGINE.md) -- it only ever emits *intents* (which cells to force off, which gensets should
run). The Stepper owns all resulting DER state (genset fuel burn, min-load enforcement, EV/battery
SoC); no controller here mutates or threads state itself.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from lumen_sim.engine.scheduler import RotatingScheduler
from lumen_sim.engine.state import Actions, ForecastWindow, SimState


class Controller:
    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions: ...


@dataclass(frozen=True)
class TallinnLineRotation:
    """Elektrilevi's documented practice under an import-capacity shortfall: cut just enough
    cells, ranked by real demand, to cover the deficit between city demand and available import,
    rotating *which* cells bear the cut every 2-hour block so no one cell carries it twice in a
    row -- critical cells are never touched, and no DER/V2G is used at all (the weaknesses --
    line-level not tier-level, no EV support -- are the Lumen replay's headline delta).

    C2 fix: the old controller used *population* as a kW proxy, which made demand values so far
    below `max_shed_kw` that every eligible cell was always selected and the "rotation" never
    actually rotated (see docs/briefs/S2-fixes.md). Demand now comes from the tick's real
    `state.demand_by_cell`; `state.grid_import_cap_kw` (H3) drives a `deficit_kw` signal, so *no*
    cells are cut while demand is within what's available -- rotation only bites once there is a
    real shortfall.

    Rotation mechanics: `k` (how many cells to cut) is sized from the deficit and the eligible
    cells' *average* demand, then a fixed cell-id-ordered ring is used as the rotation sequence --
    a sliding window of size `k` that advances by `k` cells every block, so every cell is cut
    exactly once per `ceil(n/k)`-block cycle and never twice consecutively (guaranteed when
    `k <= n/2`; a deficit needing more than half the city is out of this simple scheme's scope --
    the S3 MILP handles that exactly). The window's *actual* cut total is then trimmed (dropping
    its highest-demand members first) to hard-enforce `max_shed_kw`, since sizing by the average
    is an estimate, not exact.
    """

    critical_cell_ids: frozenset[str]
    max_shed_kw: float = 200_000.0
    block_ticks: int = 8  # 2 hours at 15-minute ticks

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        eligible = sorted(cid for cid in state.demand_by_cell if cid not in self.critical_cell_ids)
        n = len(eligible)
        if n == 0:
            return Actions()

        demand_kw = {
            cid: sum(td.total_kw for td in state.demand_by_cell[cid].values()) for cid in eligible
        }
        total_demand = sum(demand_kw.values())
        deficit_kw = (
            0.0
            if state.grid_import_cap_kw is None
            else max(0.0, total_demand - state.grid_import_cap_kw)
        )
        shed_target_kw = min(deficit_kw, self.max_shed_kw)
        average_demand = total_demand / n
        if shed_target_kw <= 0 or average_demand <= 0:
            return Actions()

        k = min(n, max(1, math.ceil(shed_target_kw / average_demand)))
        block_index = state.tick // self.block_ticks
        start = (block_index * k) % n
        window = [eligible[(start + i) % n] for i in range(k)]

        forced_off: set[str] = set()
        cumulative = 0.0
        for cell_id in sorted(window, key=lambda cid: (-demand_kw[cid], cid)):
            if cumulative + demand_kw[cell_id] > self.max_shed_kw:
                continue
            forced_off.add(cell_id)
            cumulative += demand_kw[cell_id]
        return Actions(forced_off_cells=frozenset(forced_off), tier_exempt=False)


@dataclass(frozen=True)
class ValenciaGensetsOnly:
    """Diesel gensets at hospitals only, switched on independently with no city-wide
    coordination and no EV/V2G participation -- exposes the "diesel-only, no prioritisation
    beyond hospitals" weakness the Valencia replay targets.

    `genset_ids` scopes this controller to the gensets it's allowed to command (hospital gensets
    only -- resilience-centre gensets belong to a different owner in reality); the Stepper
    enforces fuel/min-load, this controller only expresses intent (run whenever ungrided).
    """

    genset_ids: frozenset[str]

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        genset_on = {
            genset.id: True
            for genset in state.der.gensets
            if genset.id in self.genset_ids and genset.cell_id not in state.energised_cells
        }
        return Actions(genset_on=genset_on)


@dataclass(frozen=True)
class LvivGroupsDiesel:
    """6x2 hourly group rotation plus Points-of-Invincibility diesel hubs with finite fuel; no
    EVs -- exposes "hubs starved of fuel/coverage" and the unused-EV opportunity.
    """

    scheduler: RotatingScheduler
    cell_group_id: dict[str, str]
    genset_ids: frozenset[str]

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        forced_off = self.scheduler.cells_to_shed(state.tick, self.cell_group_id)
        genset_on = {
            genset.id: True
            for genset in state.der.gensets
            if genset.id in self.genset_ids
            and (genset.cell_id in forced_off or genset.cell_id not in state.energised_cells)
        }
        return Actions(forced_off_cells=forced_off, genset_on=genset_on, tier_exempt=True)
