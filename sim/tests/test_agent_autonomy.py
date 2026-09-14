from __future__ import annotations

from lumen_sim.agent.autonomy import TOOL_AUTONOMY, autonomy_rank, is_within_ceiling


def test_rank_order_matches_the_plan_ladder():
    assert autonomy_rank("L0") < autonomy_rank("L1") < autonomy_rank("L2") < autonomy_rank("L3")


def test_is_within_ceiling_allows_equal_and_lower_levels():
    assert is_within_ceiling("L0", "L1")
    assert is_within_ceiling("L1", "L1")
    assert not is_within_ceiling("L2", "L1")


def test_no_tool_is_declared_at_l3():
    """docs/PLAN.md §6.10: "the agent cannot call breaker operations at all" -- enforced by there
    being no L3 entry to exceed into in the first place."""
    assert "L3" not in TOOL_AUTONOMY.values()


def test_assign_hubs_and_draft_alert_are_the_l2_playbook_examples():
    assert TOOL_AUTONOMY["assign_hubs"] == "L2"
    assert TOOL_AUTONOMY["draft_alert"] == "L2"


def test_read_only_tools_are_l0():
    for name in ("get_state", "watch_feeds", "run_scenario", "compare_runs", "explain_decision",
                 "incident_report", "answer_citizen"):
        assert TOOL_AUTONOMY[name] == "L0"
