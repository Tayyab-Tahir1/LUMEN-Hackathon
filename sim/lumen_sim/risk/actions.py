"""Readiness actions proposed per risk state (docs/PLAN.md §6.3, §6.8's "prevent" levers).

Autonomy levels follow PLAN §6.10's Lumen Agent frame: L0 observe/explain, L1 recommend (default),
L2 act within a pre-approved playbook with a veto window, L3 never (breakers, T0/T0-D changes --
never appears here; those stay a human/rule-engine decision, not a readiness action). Actions are
data, not code that runs anything: the caller (agent/UI) presents them and the engine only ever
applies ones an operator (or a pre-approved L2 playbook) has approved.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from lumen_sim.risk.state_machine import RiskState

AutonomyLevel = Literal["L0", "L1", "L2", "L3"]

_W = RiskState.watch
_WA = RiskState.warning
_R = RiskState.readiness
_E = RiskState.emergency


@dataclass(frozen=True)
class ReadinessAction:
    id: str
    label: str
    target: str
    autonomy: AutonomyLevel
    states: tuple[RiskState, ...]


ACTIONS: tuple[ReadinessAction, ...] = (
    ReadinessAction(
        id="precharge_ev_fleet", label="Pre-charge EV fleet to 90% SoC", target="ev_clusters",
        autonomy="L2", states=(_R, _E),
    ),
    ReadinessAction(
        id="confirm_genset_fuel", label="Confirm genset fuel levels", target="gensets",
        autonomy="L1", states=(_W, _WA, _R),
    ),
    ReadinessAction(
        id="preassign_shelters", label="Pre-assign shelters to at-risk cells", target="shelters",
        autonomy="L1", states=(_WA, _R),
    ),
    ReadinessAction(
        id="prewarn_segments", label="Pre-warn vulnerable residents and EV owners", target="alerts",
        autonomy="L2", states=(_WA, _R, _E),
    ),
    ReadinessAction(
        id="preposition_mobile_assets", label="Pre-position mobile gensets/EVs at T0-D nodes",
        target="t0d_nodes", autonomy="L1", states=(_R, _E),
    ),
    ReadinessAction(
        id="precompute_shedding_schedule", label="Pre-compute shedding schedule",
        target="scheduler", autonomy="L1", states=(_WA, _R, _E),
    ),
    ReadinessAction(
        id="defer_ev_charging", label="Defer/shift EV charging to shave the deficit",
        target="ev_clusters", autonomy="L1", states=(_W, _WA),
    ),
    ReadinessAction(
        id="preheat_buildings", label="Pre-heat/pre-cool buildings ahead of reserve tightening",
        target="buildings", autonomy="L1", states=(_W, _WA),
    ),
)


def actions_for_state(state: RiskState) -> tuple[ReadinessAction, ...]:
    return tuple(a for a in ACTIONS if state in a.states)
