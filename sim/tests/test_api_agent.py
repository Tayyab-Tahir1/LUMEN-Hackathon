"""Agent REST endpoints (docs/briefs/S6-lumen-agent.md). `routes_agent.runtime` is replaced with a
fresh `AgentRuntime(MockProvider(...))` per test that needs an LLM turn -- never the process
default, which may pick a real `OpenAIProvider` if `OPENAI_API_KEY` happens to be set in the shell
-- so this file can never touch the network regardless of environment.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from lumen_sim.agent.llm import MockProvider, scripted_text, scripted_tool_call
from lumen_sim.agent.runtime import AgentRuntime
from lumen_sim.api import routes_agent
from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.scenarios.library import PRESETS

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    reset_rate_limits()
    yield


def _wait_for_run(run_id: str, timeout_s: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"/runs/{run_id}")
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.1)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


@pytest.fixture(scope="module")
def run_id() -> str:
    # Module-scoped, so it runs before the function-scoped `_reset_rate_limits` autouse fixture
    # for the first test in this file -- reset explicitly rather than inherit whatever count the
    # rate limiter carries in from other test files sharing this process.
    reset_rate_limits()
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "lumen_milp", "max_ticks": 17,
    })
    assert r.status_code == 200
    rid = r.json()["run_id"]
    _wait_for_run(rid)
    return rid


@pytest.fixture
def mock_runtime(monkeypatch):
    """Swaps the module-level `AgentRuntime` for one backed by a fresh `MockProvider`, and restores
    the original afterwards -- the endpoint functions read `routes_agent.runtime` at call time, so
    monkeypatching the module attribute is enough."""
    original = routes_agent.runtime

    def _install(provider: MockProvider) -> AgentRuntime:
        replacement = AgentRuntime(
            provider=provider, run_manager=original.run_manager,
            compare_manager=original.compare_manager, autonomy_ceiling="L2",
        )
        monkeypatch.setattr(routes_agent, "runtime", replacement)
        return replacement

    yield _install


def test_agent_auto_watcher_raised_the_state_and_proposed_dispatch_without_being_polled_by_hand(run_id):
    """S6 addendum: `AutoWatcher` is wired into every run's own tick loop, so a `tallinn_coldsnap`/
    `lumen_milp` run reaching Warning at tick 16 (the `run_id` fixture's run, already fully executed
    by the time this test runs) already has a `raise_state` rationale and an L1 dispatch proposal in
    its audit/proposal queue -- no caller ever drove `converse`/`poll` by hand. No `OPENAI_API_KEY`
    is set for pytest, so this is the deterministic canned playbook, not a real LLM call."""
    proposals = client.get(f"/runs/{run_id}/agent/proposals").json()
    assert any(p["tool_name"] == "propose_dispatch" and p["autonomy"] == "L1" for p in proposals)

    audit = client.get(f"/runs/{run_id}/agent/audit").json()
    kinds = [e["kind"] for e in audit]
    assert "proposal_created" in kinds
    assert any(e["tool_name"] == "raise_state" for e in audit)


def test_agent_auto_watcher_never_proposes_dispatch_for_a_non_milp_run():
    """Regression test: `propose_dispatch` starts a whole second MILP run as a side effect for any
    run not already on `lumen_milp` (see `tools.propose_dispatch`'s docstring) -- the automatic
    canned playbook must never trigger that cascade on every baseline-controller run's every
    escalation, which previously starved `RunManager`'s concurrency semaphore across the whole test
    suite. `lviv_strike` escalates to Emergency from tick 0 on its own current-practice baseline."""
    baseline = PRESETS["lviv_strike"].current_practice_baseline
    r = client.post("/runs", json={
        "scenario_id": "lviv_strike", "controller_name": baseline, "max_ticks": 3,
    })
    assert r.status_code == 200
    lviv_run_id = r.json()["run_id"]
    _wait_for_run(lviv_run_id)

    proposals = client.get(f"/runs/{lviv_run_id}/agent/proposals").json()
    assert not any(p["tool_name"] == "propose_dispatch" for p in proposals)
    audit = client.get(f"/runs/{lviv_run_id}/agent/audit").json()
    assert not any(e.get("tool_name") == "propose_dispatch" for e in audit)


def test_unknown_run_404s_on_every_agent_route():
    assert client.get("/runs/does-not-exist/agent/proposals").status_code == 404
    assert client.get("/runs/does-not-exist/agent/audit").status_code == 404
    assert client.post("/runs/does-not-exist/agent/pause").status_code == 404


def test_pause_then_resume(run_id):
    assert client.post(f"/runs/{run_id}/agent/pause").status_code == 204
    assert routes_agent.runtime.is_paused(run_id)
    assert client.post(f"/runs/{run_id}/agent/pause", params={"resume": True}).status_code == 204
    assert not routes_agent.runtime.is_paused(run_id)


def test_draft_alert_endpoint_round_trips_a_proposal(run_id, mock_runtime):
    mock_runtime(MockProvider(responses=[
        scripted_tool_call("draft_alert", {
            "run_id": run_id, "segment": "ev_owners", "channel": "pwa_push",
            "texts": [{"language": "uk", "text": "Увага"}, {"language": "et", "text": "Tähelepanu"}],
        }),
        scripted_text("Drafted in Ukrainian and Estonian."),
    ]))

    r = client.post("/agent/alerts/draft", json={
        "run_id": run_id, "segment": "ev_owners", "languages": ["uk", "et"],
        "brief": "cold-snap shedding likely tonight",
    })

    assert r.status_code == 200
    body = r.json()
    assert body["tool_name"] == "draft_alert"
    assert body["status"] == "pending_veto"
    assert {row["language"] for row in body["setpoints"]} == {"uk", "et"}

    proposals = client.get(f"/runs/{run_id}/agent/proposals").json()
    assert any(p["proposal_id"] == body["proposal_id"] for p in proposals)
    audit = client.get(f"/runs/{run_id}/agent/audit").json()
    assert any(e["kind"] == "proposal_created" for e in audit)


def test_decide_proposal_endpoint_approves_a_proposal(run_id, mock_runtime):
    runtime = mock_runtime(MockProvider(responses=[
        scripted_tool_call("propose_shedding", {"run_id": run_id, "cell_ids": [], "note": "test"}),
        scripted_text("proposed"),
    ]))
    runtime.converse(run_id, "propose something", model="gpt-5.6-luna", intent="test")
    (proposal,) = runtime.list_proposals(run_id)

    r = client.post(f"/runs/{run_id}/agent/proposals", json={
        "proposal_id": proposal.proposal_id, "decision": "approved", "note": "ok",
    })

    assert r.status_code == 200
    assert r.json()["status"] == "approved"


def test_citizen_endpoint_refuses_an_off_state_question(run_id, mock_runtime):
    cell_id = routes_agent.run_manager.get(run_id).ctx.city.cells[0].id
    mock_runtime(MockProvider(responses=[
        scripted_tool_call("answer_citizen", {
            "run_id": run_id, "cell_id": cell_id, "question": "who won the game?",
        }),
        scripted_text("I can't answer that from Lumen's data."),
    ]))

    r = client.post("/agent/citizen", json={
        "run_id": run_id, "cell_id": cell_id, "question": "who won the game?",
    })

    assert r.status_code == 200
    body = r.json()
    assert body["grounded"] is False
    assert "can't answer" in body["answer"].lower()
