"""The rule-based priority stack the MILP falls back to when it cannot return a usable solution.

This is deliberately the dumbest defensible controller: offer every DER a de-energised cell can
reach, and let `engine.dispatch`/`engine.islands` allocate it essential-first in tier order. It
never sheds proactively and never charges, so it can neither deadlock nor make a shortage worse --
the properties you want from the thing that runs when the optimiser has just failed. It is also
what `DegradedController` wraps when SCADA is lost (docs/PLAN.md 6.5 item 3).
"""

from __future__ import annotations

from dataclasses import dataclass

from lumen_sim.engine.state import Actions, ForecastWindow, SimState


@dataclass(frozen=True)
class HeuristicFallback:
    """Runs every reachable genset and exports every reachable pack into de-energised cells.

    `genset_ids` / `storage_ids` scope the controller to the assets it is allowed to command;
    empty means "everything the state shows". Offering full power is safe: the Stepper draws only
    what the cell's demand actually needs and depletes only what it drew.
    """

    genset_ids: frozenset[str] = frozenset()
    storage_ids: frozenset[str] = frozenset()

    def _may_command(self, asset_id: str, allowed: frozenset[str]) -> bool:
        return not allowed or asset_id in allowed

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        dark_cells = frozenset(state.demand_by_cell) - state.energised_cells
        genset_on = {
            genset.id: True
            for genset in state.der.gensets
            if genset.cell_id in dark_cells and self._may_command(genset.id, self.genset_ids)
        }
        setpoints: dict[str, float] = {
            cluster.id: -cluster.available_kw_discharge
            for cluster in state.der.ev_clusters
            if cluster.cell_id in dark_cells and self._may_command(cluster.id, self.storage_ids)
        }
        setpoints.update(
            {
                battery.id: -battery.p_discharge_kw
                for battery in state.der.batteries
                if battery.cell_id in dark_cells and self._may_command(battery.id, self.storage_ids)
            }
        )
        # No plan means no coordinated islanding: every asset serves only its own site.
        return Actions(genset_on=genset_on, der_setpoints_kw=setpoints, islanding_mode="site_local")
