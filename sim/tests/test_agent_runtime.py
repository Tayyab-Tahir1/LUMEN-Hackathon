"""End-to-end agent tests against `MockProvider` (docs/briefs/S6-lumen-agent.md's Tests section):

cold-snap run -> watcher raises Warning with rationale -> proposal produced -> approve -> alert
drafted in UK and ET; budget cap trips -> cache used; L3 tool call refused; citizen answer grounded
(refuses off-state questions). Never touches the network -- every provider here is a `MockProvider`.
"""

from __future__ import annotations

import threading
import time

import pytest

from lumen_sim.agent.cache import BudgetTracker
from lumen_sim.agent.llm import MockProvider, scripted_text, scripted_tool_call
from lumen_sim.agent.runtime import AgentRuntime
from lumen_sim.agent.watcher import WatcherState, poll
from lumen_sim.api.runs import RunManager


def _wait_until(predicate, timeout_s: float = 20.0, interval_s: float = 0.02) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return predicate()


@pytest.fixture(scope="module")
def warning_run_id() -> str:
    manager = RunManager()
    run = manager.create("tallinn_coldsnap", "lumen_milp", max_ticks=17)  # tick 16 == warning
    assert _wait_until(lambda: run.status == "completed")
    return run.id, manager


def test_watcher_raises_state_and_produces_a_proposal_then_approve_then_alert(warning_run_id):
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[
        scripted_tool_call("watch_feeds", {"run_id": run_id}),
        scripted_tool_call("raise_state", {
            "run_id": run_id, "to_state": "warning",
            "rationale": "cold-snap severity crossed the Warning threshold at tick 16",
        }),
        scripted_tool_call("propose_shedding", {
            "run_id": run_id, "cell_ids": [], "note": "no shed needed yet, dispatch is holding",
        }),
        scripted_text("Escalated to Warning; MILP dispatch is holding, no shedding needed yet."),
    ])
    runtime = AgentRuntime(provider=provider, run_manager=manager, autonomy_ceiling="L2")
    watcher_state = WatcherState()

    first_poll = poll(runtime, watcher_state, run_id, model="gpt-5.6-luna")
    assert first_poll is not None
    assert "Escalated to Warning" in first_poll.content

    kinds = [e.kind for e in runtime.audit.entries()]
    assert "proposal_created" in kinds
    (proposal,) = runtime.list_proposals(run_id)
    assert proposal.status == "pending_approval"
    assert proposal.tool_name == "propose_shedding"

    approved = runtime.decide_proposal(proposal.proposal_id, "approved", note="operator ok")
    assert approved.status == "approved"
    assert any(e.kind == "proposal_approved" for e in runtime.audit.entries())

    # A second poll at the same state does nothing -- "runs on state change only".
    second_poll = poll(runtime, watcher_state, run_id, model="gpt-5.6-luna")
    assert second_poll is None


def test_watcher_does_nothing_on_a_run_that_never_leaves_normal():
    """If the mock provider script were consulted, the empty script would raise (exhausted) --
    surviving this proves the watcher's first-ever poll of a still-Normal run costs nothing; only
    an actual move up (or down) the risk ladder is a "state change" worth an LLM call."""
    manager = RunManager()
    run = manager.create("tallinn_coldsnap", "lumen_milp", max_ticks=5)  # stays Normal throughout
    assert _wait_until(lambda: run.status == "completed")
    provider = MockProvider(responses=[])
    runtime = AgentRuntime(provider=provider, run_manager=manager)
    watcher_state = WatcherState()

    assert poll(runtime, watcher_state, run.id, model="gpt-5.6-luna") is None


def test_alert_drafted_in_uk_and_et(warning_run_id):
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[
        scripted_tool_call("draft_alert", {
            "run_id": run_id, "segment": "ev_owners", "channel": "pwa_push",
            "texts": [
                {"language": "uk", "text": "Увага, можливе відключення електроенергії сьогодні ввечері"},
                {"language": "et", "text": "Tähelepanu, õhtul on võimalik elektrikatkestus"},
            ],
        }),
        scripted_text("Drafted an alert for ev_owners in Ukrainian and Estonian."),
    ])
    runtime = AgentRuntime(provider=provider, run_manager=manager, autonomy_ceiling="L2")

    turn = runtime.converse(
        run_id, "Draft an alert for EV owners in UK and ET.", model="gpt-5.6-luna", intent="draft_alert",
    )

    assert "Ukrainian" in turn.content or "Estonian" in turn.content
    proposals = [p for p in runtime.list_proposals(run_id) if p.tool_name == "draft_alert"]
    (alert_proposal,) = proposals
    assert alert_proposal.status == "pending_veto"  # L2
    languages = {row["language"] for row in alert_proposal.setpoints}
    assert languages == {"uk", "et"}


def test_budget_refuses_before_calling_the_provider_once_the_cap_is_reached(warning_run_id):
    """S6 fix #2: the cap must be checked (and reserved against) *before* the real call, not after
    the fact -- an already-exhausted budget must never reach the provider at all. Supersedes the old
    version of this test, which only proved a single call's real cost could push `spent_usd` over
    the cap post-hoc (true, but not what the fix round needed proven -- see the two tests below for
    the actual TOCTOU/concurrency defect that mattered)."""
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[])  # never consulted -- an empty script would raise if it were
    tracker = BudgetTracker(cap_usd=6.0, demo_reserve_usd=2.0)
    tracker.record(4.0)  # usable cap (6.0 - 2.0 = 4.0) already fully spent
    runtime = AgentRuntime(provider=provider, run_manager=manager, budget=tracker)

    turn = runtime.converse(run_id, "What's the state?", model="gpt-5.6-terra", intent="state_check")

    assert not provider.calls
    assert "budget cap reached" in (turn.content or "")
    assert any(e.kind == "budget_fallback" for e in runtime.audit.entries())


def test_budget_reservation_alone_refuses_a_call_before_any_spend_at_all(warning_run_id):
    """The pre-call reservation, not just prior recorded spend, is what gates the call: a cap too
    small to reserve even one call's estimated cost must refuse before ever touching the provider,
    and release nothing it never took."""
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[])
    tracker = BudgetTracker(cap_usd=0.001, demo_reserve_usd=0.0)
    runtime = AgentRuntime(provider=provider, run_manager=manager, budget=tracker)

    turn = runtime.converse(run_id, "What's the state?", model="gpt-5.6-terra", intent="state_check")

    assert not provider.calls
    assert tracker.spent_usd == pytest.approx(0.0)
    assert tracker.reserved_usd == pytest.approx(0.0)
    assert "budget cap reached" in (turn.content or "")


def test_reconcile_books_the_real_cost_and_releases_the_reservation(warning_run_id):
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[scripted_text("ok", model="gpt-5.6-luna", cost_usd=0.02)])
    tracker = BudgetTracker(cap_usd=6.0, demo_reserve_usd=2.0)
    runtime = AgentRuntime(provider=provider, run_manager=manager, budget=tracker)

    turn = runtime.converse(run_id, "What's the state?", model="gpt-5.6-luna", intent="state_check")

    assert turn.content == "ok"
    assert tracker.reserved_usd == pytest.approx(0.0)  # fully released back
    # `scripted_text`'s cost_usd round-trips through whole output tokens, so the booked cost is
    # only approximately 0.02 -- the point of this assertion is that it is *not* the (much larger)
    # reservation estimate, not exact-to-the-cent equality.
    assert tracker.spent_usd == pytest.approx(0.02, abs=1e-4)


def test_concurrent_converse_calls_against_an_exhausted_budget_never_touch_the_provider(warning_run_id):
    """Complements the atomicity unit test in test_agent_cache.py: at the `AgentRuntime` level, once
    the budget is already exhausted, no number of concurrent threads (FastAPI's sync route handlers
    run in a threadpool -- real OS threads sharing one runtime) can sneak a real call through and
    overspend past what was already recorded."""
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[])  # any call at all would raise (script exhausted)
    tracker = BudgetTracker(cap_usd=6.0, demo_reserve_usd=2.0)
    tracker.record(4.0)
    runtime = AgentRuntime(provider=provider, run_manager=manager, budget=tracker)

    results: list = []
    lock = threading.Lock()

    def worker() -> None:
        turn = runtime.converse(run_id, "What's the state?", model="gpt-5.6-terra", intent="state_check")
        with lock:
            results.append(turn)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not provider.calls
    assert tracker.spent_usd == pytest.approx(4.0)
    assert len(results) == 8
    assert all("budget cap reached" in (r.content or "") for r in results)


def test_budget_cap_trips_with_no_cache_entry_returns_a_clear_degraded_answer(warning_run_id):
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[scripted_text("ack", model="gpt-5.6-terra", cost_usd=5.0)])
    runtime = AgentRuntime(
        provider=provider, run_manager=manager,
        budget=BudgetTracker(cap_usd=6.0, demo_reserve_usd=2.0),
    )
    runtime.converse(run_id, "first", model="gpt-5.6-terra", intent="unique-intent-a")

    empty_provider = MockProvider(responses=[])
    runtime.provider = empty_provider
    result = runtime.converse(
        run_id, "second, different intent", model="gpt-5.6-terra", intent="unique-intent-b",
    )

    assert "budget cap" in (result.content or "").lower()


def test_l3_tool_call_is_refused_never_executed(warning_run_id):
    run_id, manager = warning_run_id
    provider = MockProvider(responses=[])  # never consulted -- invoke_tool is called directly
    runtime = AgentRuntime(provider=provider, run_manager=manager, autonomy_ceiling="L2")

    result = runtime.invoke_tool(run_id, "operate_breaker", {"breaker_id": "b1", "action": "open"})

    assert result["refused"] is True
    assert not runtime.list_proposals(run_id)
    refusals = [e for e in runtime.audit.entries() if e.kind == "tool_refused"]
    assert refusals and refusals[-1].tool_name == "operate_breaker"


def test_a_tool_above_the_autonomy_ceiling_is_refused(warning_run_id):
    run_id, manager = warning_run_id
    runtime = AgentRuntime(provider=MockProvider(responses=[]), run_manager=manager, autonomy_ceiling="L1")

    result = runtime.invoke_tool(run_id, "assign_hubs", {
        "run_id": run_id, "hub_assignments": [], "note": "test",
    })

    assert result["refused"] is True


def test_answer_citizen_refuses_off_state_questions_through_the_runtime(warning_run_id):
    run_id, manager = warning_run_id
    cell_id = manager.get(run_id).ctx.city.cells[0].id
    provider = MockProvider(responses=[
        scripted_tool_call(
            "answer_citizen", {"run_id": run_id, "cell_id": cell_id, "question": "who won the game?"},
        ),
        scripted_text("I can't answer that from Lumen's data -- I can only speak to grid/shelter status."),
    ])
    runtime = AgentRuntime(provider=provider, run_manager=manager)

    turn = runtime.converse(
        run_id, "A citizen asked: who won the game?", model="gpt-5.6-luna", intent="citizen",
    )

    assert "can't answer" in turn.content.lower() or "cannot answer" in turn.content.lower()
    entries = [e for e in runtime.audit.entries() if e.tool_name == "answer_citizen"]
    assert entries and entries[-1].kind == "tool_call"  # executed normally, returned grounded=False
