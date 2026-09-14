"""Autonomy levels (docs/PLAN.md §6.10): L0 observe/explain, L1 recommend (default), L2 act within
a pre-approved playbook with a veto window, L3 never. Reuses `risk.actions.AutonomyLevel` (the same
four-value type the readiness actions already carry) rather than defining a second one.

Hard constraints live in the MILP and rule engine; the agent only ever sees the tools below, and no
L3 tool is defined anywhere in this package -- `AgentRuntime.invoke_tool` refuses any tool name that
is not in `TOOL_AUTONOMY` outright (a hallucinated or malicious "operate_breaker" call refuses the
same way an unknown tool name does), so there is no code path from the agent to a breaker or a
T0/T0-D change. This mirrors `docs/PLAN.md`'s "the agent cannot call breaker operations at all".
"""

from __future__ import annotations

from lumen_sim.risk.actions import AutonomyLevel

_RANK: dict[AutonomyLevel, int] = {"L0": 0, "L1": 1, "L2": 2, "L3": 3}

# Every tool this agent exposes, and the autonomy level it operates at. `draft_alert`/`assign_hubs`
# are the PLAN §6.10 L2 examples ("prepared alerts", "assign hubs") but this package only ever
# *drafts*/*proposes* -- nothing here sends an alert or commits a dispatch to a running simulation
# (see `docs/API.md`'s "Known limitations": actions don't re-simulate) -- so their ProposalCard
# lands as `pending_veto` rather than `pending_approval`, per `proposals.initial_status`.
TOOL_AUTONOMY: dict[str, AutonomyLevel] = {
    "get_state": "L0",
    "watch_feeds": "L0",
    "raise_state": "L1",
    "run_scenario": "L0",
    "compare_runs": "L0",
    "propose_dispatch": "L1",
    "propose_shedding": "L1",
    "assign_hubs": "L2",
    "draft_alert": "L2",
    "explain_decision": "L0",
    "incident_report": "L0",
    "answer_citizen": "L0",
}


def autonomy_rank(level: AutonomyLevel) -> int:
    return _RANK[level]


def is_within_ceiling(level: AutonomyLevel, ceiling: AutonomyLevel) -> bool:
    return autonomy_rank(level) <= autonomy_rank(ceiling)
