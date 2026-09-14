"""Unit tests for the individual tool handlers, against a real (small) run -- no LLM involved."""

from __future__ import annotations

import time

import pytest

from lumen_sim.agent import tools
from lumen_sim.agent.tools import ToolContext, ToolError
from lumen_sim.api.compare import CompareManager
from lumen_sim.api.runs import RunManager


def _wait_until(predicate, timeout_s: float = 20.0, interval_s: float = 0.02) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return predicate()


@pytest.fixture(scope="module")
def ctx() -> ToolContext:
    return ToolContext(run_manager=RunManager(), compare_manager=CompareManager())


@pytest.fixture(scope="module")
def warning_run_id(ctx: ToolContext) -> str:
    """tick 16 of tallinn_coldsnap under lumen_milp is Warning (verified against a real run)."""
    run = ctx.run_manager.create("tallinn_coldsnap", "lumen_milp", max_ticks=17)
    assert _wait_until(lambda: run.status == "completed")
    return run.id


def test_get_state_reports_the_latest_tick(ctx, warning_run_id):
    state = tools.get_state(ctx, warning_run_id)
    assert state["status"] == "completed"
    assert state["risk_state"] == "warning"
    assert state["ticks_completed"] == 17


def test_get_state_refuses_an_unknown_run(ctx):
    with pytest.raises(ToolError):
        tools.get_state(ctx, "not-a-real-run-id")


def test_watch_feeds_lists_active_signals_with_severity(ctx, warning_run_id):
    feeds = tools.watch_feeds(ctx, warning_run_id)
    assert feeds["signals"], "coldsnap must have at least one active precursor signal by Warning"
    assert all("severity" in s for s in feeds["signals"])


def test_propose_dispatch_surfaces_the_milp_plan(ctx, warning_run_id):
    result = tools.propose_dispatch(ctx, warning_run_id)
    assert result["status"] == "ok"
    assert result["proposal"]["run_id"] == warning_run_id
    assert result["proposal"]["autonomy"] == "L1"
    assert result["proposal"]["status"] == "pending_approval"


def test_propose_shedding_refuses_an_unknown_cell(ctx, warning_run_id):
    with pytest.raises(ToolError):
        tools.propose_shedding(ctx, warning_run_id, cell_ids=["not-a-real-cell"], note="test")


def test_propose_shedding_produces_a_pending_approval_card(ctx, warning_run_id):
    run = ctx.run_manager.get(warning_run_id)
    a_real_cell = run.ctx.city.cells[0].id
    result = tools.propose_shedding(ctx, warning_run_id, cell_ids=[a_real_cell], note="capacity gap")
    assert result["proposal"]["status"] == "pending_approval"


def test_assign_hubs_lands_pending_veto_not_pending_approval(ctx, warning_run_id):
    result = tools.assign_hubs(
        ctx, warning_run_id, hub_assignments=[{"asset_id": "ev-1", "site_id": "hub-1"}], note="pre-approved",
    )
    assert result["proposal"]["autonomy"] == "L2"
    assert result["proposal"]["status"] == "pending_veto"


def test_draft_alert_rejects_an_unsupported_language(ctx, warning_run_id):
    with pytest.raises(ToolError):
        tools.draft_alert(
            ctx, warning_run_id, segment="ev_owners", texts=[{"language": "de", "text": "Achtung"}],
        )


def test_draft_alert_accepts_uk_and_et(ctx, warning_run_id):
    result = tools.draft_alert(
        ctx, warning_run_id, segment="ev_owners",
        texts=[
            {"language": "uk", "text": "Увага, можливе відключення"},
            {"language": "et", "text": "Tähelepanu, võimalik katkestus"},
        ],
    )
    assert set(result["languages"]) == {"et", "uk"}
    assert result["proposal"]["autonomy"] == "L2"


def test_answer_citizen_refuses_an_unknown_cell(ctx, warning_run_id):
    result = tools.answer_citizen(ctx, warning_run_id, cell_id="not-a-real-cell", question="is my power on?")
    assert result["grounded"] is False


def test_answer_citizen_refuses_an_off_state_question(ctx, warning_run_id):
    run = ctx.run_manager.get(warning_run_id)
    a_real_cell = run.ctx.city.cells[0].id
    result = tools.answer_citizen(
        ctx, warning_run_id, cell_id=a_real_cell, question="what's the weather like on Mars?",
    )
    assert result["grounded"] is False


def test_answer_citizen_grounds_a_power_status_question(ctx, warning_run_id):
    run = ctx.run_manager.get(warning_run_id)
    a_real_cell = run.ctx.city.cells[0].id
    result = tools.answer_citizen(
        ctx, warning_run_id, cell_id=a_real_cell, question="is my power on right now?",
    )
    assert result["grounded"] is True
    assert "energised" in result


def test_run_scenario_refuses_an_unknown_scenario_id(ctx):
    with pytest.raises(ToolError):
        tools.run_scenario(ctx, scenario_id="not-a-real-scenario", controller_name="lumen_milp")


def test_incident_report_lists_risk_transitions(ctx, warning_run_id):
    report = tools.incident_report(ctx, warning_run_id)
    to_states = {t["to_state"] for t in report["risk_transitions"]}
    assert {"watch", "warning"}.issubset(to_states)
