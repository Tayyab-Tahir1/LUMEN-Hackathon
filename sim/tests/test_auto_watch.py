"""`auto_watch`'s canned no-key playbook and its risk-floor gating (S6 addendum). Unit-level, no
run/API scaffolding needed -- `test_api_agent.py` covers the end-to-end wiring through a real run.
"""

from __future__ import annotations

from lumen_sim.agent.auto_watch import _at_or_above, _canned_watcher_script
from lumen_sim.risk.state_machine import RiskState


def _tool_names(mock_provider) -> list[str]:
    names = []
    for scripted in mock_provider.responses:
        result = scripted([], [])
        names.extend(call.name for call in result.turn.tool_calls)
    return names


def test_at_or_above_orders_the_risk_ladder_excluding_restoration():
    assert _at_or_above(RiskState.warning, RiskState.watch)
    assert _at_or_above(RiskState.warning, RiskState.warning)
    assert not _at_or_above(RiskState.watch, RiskState.warning)
    assert not _at_or_above(RiskState.restoration, RiskState.warning)


def test_canned_script_below_warning_only_watches_and_raises():
    script = _canned_watcher_script(
        "r1", RiskState.normal, RiskState.watch, tick=1, model="gpt-5.6-luna",
        controller_name="lumen_milp",
    )
    assert _tool_names(script) == ["watch_feeds", "raise_state"]


def test_canned_script_at_warning_adds_a_dispatch_proposal_for_a_milp_run():
    script = _canned_watcher_script(
        "r1", RiskState.watch, RiskState.warning, tick=5, model="gpt-5.6-luna",
        controller_name="lumen_milp",
    )
    assert _tool_names(script) == ["watch_feeds", "raise_state", "propose_dispatch"]


def test_canned_script_at_warning_skips_dispatch_proposal_for_a_non_milp_run():
    """Regression: `propose_dispatch` starts a companion MILP run as a side effect on any run not
    already on `lumen_milp` -- the canned playbook must never trigger that automatically."""
    script = _canned_watcher_script(
        "r1", RiskState.watch, RiskState.warning, tick=5, model="gpt-5.6-luna",
        controller_name="baseline",
    )
    assert "propose_dispatch" not in _tool_names(script)


def test_canned_script_at_readiness_adds_the_l2_playbook():
    script = _canned_watcher_script(
        "r1", RiskState.warning, RiskState.readiness, tick=8, model="gpt-5.6-luna",
        controller_name="lumen_milp",
    )
    names = _tool_names(script)
    assert names == ["watch_feeds", "raise_state", "propose_dispatch", "assign_hubs", "draft_alert"]
