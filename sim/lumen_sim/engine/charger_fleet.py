"""Cluster setpoint -> per-charger commands (S2's deferred M7 `ChargerFleet`, wired into the Stepper).

The engine dispatches *clusters*; an OCPP backend commands *chargers*. `ChargerFleet` splits a signed
cluster setpoint (negative = V2G discharge) across the connected, non-`FAULTED` chargers behind the
cluster, in proportion to each one's remaining headroom, and clamps the request to what the fleet can
carry, so the per-charger commands sum to the cluster setpoint whenever that is physically possible.
It lives in the engine (not `optim`) because the Stepper applies it every tick.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from lumen_sim.data.chargers import Charger, ChargerStatus, disaggregate_cluster_setpoint
from lumen_sim.domain import EVCluster


@dataclass(frozen=True)
class ChargerFleet:
    """The physical chargers behind one EV cluster, and the disaggregation of its setpoint."""

    cluster_id: str
    cell_id: str
    chargers: tuple[Charger, ...]

    @property
    def dispatchable(self) -> tuple[Charger, ...]:
        """Chargers that can actually be commanded: a vehicle is plugged in and no fault is latched."""
        return tuple(
            c for c in self.chargers if c.connected and c.status is not ChargerStatus.FAULTED
        )

    @property
    def charge_headroom_kw(self) -> float:
        return sum(max(0.0, c.max_kw - c.setpoint_kw) for c in self.dispatchable)

    @property
    def discharge_headroom_kw(self) -> float:
        return sum(max(0.0, c.max_kw + c.setpoint_kw) for c in self.dispatchable)

    @property
    def total_setpoint_kw(self) -> float:
        return sum(c.setpoint_kw for c in self.chargers)

    def apply_cluster_setpoint(self, cluster_setpoint_kw: float) -> ChargerFleet:
        """Splits a signed cluster setpoint across the fleet.

        The request is first clamped to the fleet's directional headroom, so the per-charger
        commands sum back to exactly what was asked for whenever that is physically possible, and
        to the fleet maximum when it is not. Chargers that cannot be commanded are left at zero.
        """
        if not self.dispatchable:
            return replace(self, chargers=tuple(replace(c, setpoint_kw=0.0) for c in self.chargers))
        headroom = self.charge_headroom_kw if cluster_setpoint_kw >= 0 else self.discharge_headroom_kw
        clamped = math.copysign(min(abs(cluster_setpoint_kw), headroom), cluster_setpoint_kw)
        return replace(self, chargers=disaggregate_cluster_setpoint(self.chargers, clamped))

    def commanded(self, cluster_setpoint_kw: float) -> ChargerFleet:
        """This tick's per-charger commands, from a clean slate.

        Headroom is `max_kw - setpoint_kw`, so reusing last tick's setpoints would shrink it; each
        tick's command therefore starts from every charger at zero.
        """
        idle = replace(self, chargers=tuple(replace(c, setpoint_kw=0.0) for c in self.chargers))
        return idle.apply_cluster_setpoint(cluster_setpoint_kw)


def build_charger_fleets(
    clusters: tuple[EVCluster, ...], chargers_by_cell: dict[str, tuple[Charger, ...]]
) -> tuple[ChargerFleet, ...]:
    """One `ChargerFleet` per cluster, holding the chargers sited in that cluster's cell."""
    return tuple(
        ChargerFleet(
            cluster_id=cluster.id,
            cell_id=cluster.cell_id,
            chargers=chargers_by_cell.get(cluster.cell_id, ()),
        )
        for cluster in clusters
    )
