"""`VetoScheduler`: auto-applies an un-decided `pending_veto` card once its veto window elapses,
through the same `decide_proposal` a human approval uses (S6 addendum). Never touches the network --
`MockProvider` throughout, and every deadline here is set directly rather than waiting on the real
`LUMEN_VETO_SECONDS` clock.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from lumen_sim.agent.llm import MockProvider, scripted_text, scripted_tool_call
from lumen_sim.agent.proposals import ProposalCard
from lumen_sim.agent.runtime import AgentRuntime
from lumen_sim.agent.veto_scheduler import VetoScheduler
from lumen_sim.api.runs import RunManager


def _runtime_with_pending_veto_card(veto_deadline) -> tuple[AgentRuntime, str]:
    manager = RunManager()
    run = manager.create("tallinn_coldsnap", "lumen_milp", max_ticks=2)
    deadline = time.time() + 20.0
    while time.time() < deadline and run.status not in ("completed", "failed"):
        time.sleep(0.02)
    provider = MockProvider(responses=[
        scripted_tool_call("assign_hubs", {
            "run_id": run.id, "hub_assignments": [], "note": "pre-charge",
        }),
        scripted_text("assigned"),
    ])
    runtime = AgentRuntime(provider=provider, run_manager=manager, autonomy_ceiling="L2")
    runtime.converse(run.id, "assign hubs", model="gpt-5.6-luna", intent="test")
    (card,) = runtime.list_proposals(run.id)
    assert card.status == "pending_veto"
    runtime.proposals[card.proposal_id] = card.model_copy(update={"veto_deadline": veto_deadline})
    return runtime, card.proposal_id


def test_expired_pending_veto_card_is_auto_applied():
    runtime, proposal_id = _runtime_with_pending_veto_card(datetime.now(UTC) - timedelta(seconds=1))
    scheduler = VetoScheduler(runtime, poll_interval_s=0.05)

    scheduler.start()
    try:
        deadline = time.time() + 5.0
        while time.time() < deadline and runtime.proposals[proposal_id].status == "pending_veto":
            time.sleep(0.02)
    finally:
        scheduler.stop()

    applied = runtime.proposals[proposal_id]
    assert applied.status == "approved"
    assert "veto window elapsed" in (applied.decision_note or "")
    assert any(e.kind == "proposal_approved" for e in runtime.audit.entries(run_id=applied.run_id))


def test_a_card_within_its_window_is_left_alone():
    runtime, proposal_id = _runtime_with_pending_veto_card(datetime.now(UTC) + timedelta(hours=1))
    scheduler = VetoScheduler(runtime, poll_interval_s=0.05)

    scheduler.start()
    time.sleep(0.3)
    scheduler.stop()

    assert runtime.proposals[proposal_id].status == "pending_veto"


def test_a_human_rejection_in_the_gap_is_never_overwritten():
    """The scheduler re-checks a card is still `pending_veto` immediately before applying it -- an
    operator's own decision, landing between the sweep's snapshot and the apply, must win."""
    runtime, proposal_id = _runtime_with_pending_veto_card(datetime.now(UTC) - timedelta(seconds=1))
    runtime.decide_proposal(proposal_id, "rejected", note="operator vetoed")

    scheduler = VetoScheduler(runtime, poll_interval_s=0.05)
    scheduler.start()
    time.sleep(0.3)
    scheduler.stop()

    assert runtime.proposals[proposal_id].status == "rejected"
    assert runtime.proposals[proposal_id].decision_note == "operator vetoed"


def test_stop_is_idempotent_and_bounded():
    manager = RunManager()
    runtime = AgentRuntime(provider=MockProvider(responses=[]), run_manager=manager)
    scheduler = VetoScheduler(runtime, poll_interval_s=0.05)

    scheduler.start()
    scheduler.stop()
    scheduler.stop()  # must not raise or hang on a second call


def test_invoke_tool_sets_a_veto_deadline_only_on_the_l2_pending_veto_card_it_creates():
    manager = RunManager()
    run = manager.create("tallinn_coldsnap", "lumen_milp", max_ticks=2)
    deadline = time.time() + 20.0
    while time.time() < deadline and run.status not in ("completed", "failed"):
        time.sleep(0.02)
    runtime = AgentRuntime(provider=MockProvider(responses=[]), run_manager=manager, autonomy_ceiling="L2")

    l2_result = runtime.invoke_tool(run.id, "assign_hubs", {
        "run_id": run.id, "hub_assignments": [], "note": "pre-charge",
    })
    l1_result = runtime.invoke_tool(run.id, "propose_shedding", {
        "run_id": run.id, "cell_ids": [], "note": "test",
    })

    l2_card = runtime.proposals[l2_result["proposal"]["proposal_id"]]
    l1_card = runtime.proposals[l1_result["proposal"]["proposal_id"]]
    assert l2_card.status == "pending_veto"
    assert l2_card.veto_deadline is not None
    assert l1_card.status == "pending_approval"
    assert l1_card.veto_deadline is None


def test_proposal_card_kpi_deltas_render_as_label_before_after_unit_rows():
    card = ProposalCard(
        run_id="r1", tick=1, autonomy="L1", title="t", why_now="w",
        kpi_deltas=[{"label": "Essential served", "before": 10.0, "after": 30.0, "unit": "kW"}],
    )
    dumped = card.model_dump(mode="json")
    assert dumped["kpi_deltas"] == [
        {"label": "Essential served", "before": 10.0, "after": 30.0, "unit": "kW"}
    ]


def test_proposal_card_veto_deadline_defaults_to_none_and_serialises_as_iso_when_set():
    card = ProposalCard(run_id="r1", tick=1, autonomy="L2", title="t", why_now="w")
    assert card.veto_deadline is None

    deadline = datetime.now(UTC) + timedelta(seconds=600)
    with_deadline = card.model_copy(update={"veto_deadline": deadline})
    dumped = with_deadline.model_dump(mode="json")
    assert dumped["veto_deadline"] == deadline.isoformat().replace("+00:00", "Z")
