"""Wires `watcher.poll` into every run's own tick loop (S6 addendum): without this, nothing ever
called the watcher on a real run, so `GET /runs/{id}/agent/proposals`/`.../audit` stayed empty for
the run's entire lifetime -- a caller had to drive `converse`/`poll` by hand. `AutoWatcher.on_tick`
is registered with `api.runs.RunManager.add_tick_hook` from `api/routes_agent.py`, so this module
(unlike `api/runs.py`) is allowed to import the agent package freely.
"""

from __future__ import annotations

import logging
import threading

from lumen_sim.agent.llm import MockProvider, OpenAIProvider, scripted_text, scripted_tool_call
from lumen_sim.agent.runtime import AgentRuntime
from lumen_sim.agent.watcher import WatcherState, poll
from lumen_sim.api.runs import Run
from lumen_sim.risk.state_machine import RiskState

logger = logging.getLogger(__name__)

# `restoration` deliberately excluded: it ranks with `normal` (see `risk.state_machine._RANK`'s
# comment) and is a recovery lull, not an escalation worth a fresh proposal.
_RISK_ORDER = (
    RiskState.normal, RiskState.watch, RiskState.warning, RiskState.readiness, RiskState.emergency,
)
DISPATCH_PROPOSAL_FLOOR = RiskState.warning  # L1 dispatch proposal from Warning upward
PLAYBOOK_FLOOR = RiskState.readiness  # L2 pre-charge/alert playbook from Readiness upward


def _at_or_above(state: RiskState, floor: RiskState) -> bool:
    if state not in _RISK_ORDER or floor not in _RISK_ORDER:
        return False
    return _RISK_ORDER.index(state) >= _RISK_ORDER.index(floor)


def _canned_watcher_script(
    run_id: str, previous: RiskState, current: RiskState, tick: int, model: str,
    *, controller_name: str,
) -> MockProvider:
    """Deterministic scripted fallback for the automatic per-tick hook when no real
    `OPENAI_API_KEY` is configured, so an unattended demo box still produces proposal cards for a
    real state escalation -- the on-disk transcript cache only covers the four stage scenarios' own
    hazard timing, not every tick a live demo run might happen to escalate at. Every tool call here
    still runs for real through `invoke_tool` -- only the "which tool, with what arguments" decision
    is canned; the resulting `ProposalCard`s carry the run's own real MILP plan/dark cells.

    `controller_name` gates the L1 `propose_dispatch` step: that tool starts a whole *second*,
    full-size MILP run as a side effect for any run not already on `lumen_milp` (`tools.py`'s own
    docstring), which an automatic, unattended per-tick hook must never trigger on every baseline-
    controller run's every escalation -- that cascade is what made a real `RunManager`'s
    `MAX_CONCURRENT_RUNS` semaphore starve every other run sharing it in testing. A human explicitly
    asking the agent to `propose_dispatch` on a baseline run still gets the companion run; the
    unattended canned playbook just never asks for it automatically."""
    rationale = (
        f"risk state moved from {previous.value} to {current.value} at tick {tick} "
        "(offline demo playbook -- no OPENAI_API_KEY; see docs/AGENT.md's budget guardrail section)"
    )
    responses = [
        scripted_tool_call("watch_feeds", {"run_id": run_id}, model=model),
        scripted_tool_call(
            "raise_state", {"run_id": run_id, "to_state": current.value, "rationale": rationale},
            model=model,
        ),
    ]
    if controller_name == "lumen_milp" and _at_or_above(current, DISPATCH_PROPOSAL_FLOOR):
        responses.append(scripted_tool_call("propose_dispatch", {"run_id": run_id}, model=model))
    if _at_or_above(current, PLAYBOOK_FLOOR):
        responses.append(scripted_tool_call(
            "assign_hubs", {
                "run_id": run_id, "hub_assignments": [],
                "note": f"pre-charge mobile assets ahead of {current.value}",
            }, model=model,
        ))
        responses.append(scripted_tool_call(
            "draft_alert", {
                "run_id": run_id, "segment": "general_public", "channel": "pwa_push",
                "texts": [
                    {
                        "language": "en",
                        "text": f"Grid risk has escalated to {current.value}. Follow official guidance.",
                    },
                    {
                        "language": "et",
                        "text": f"Võrgurisk on tõusnud tasemele {current.value}. Järgige ametlikke juhiseid.",
                    },
                ],
            }, model=model,
        ))
    responses.append(scripted_text(
        f"Escalated to {current.value} at tick {tick}; see the proposal queue for recommended actions.",
        model=model,
    ))
    return MockProvider(responses=responses)


class AutoWatcher:
    """One `WatcherState` per run id, driven by `RunManager`'s per-tick hook. Uses the runtime's
    own (real) provider when a key is configured; falls back to `_canned_watcher_script` otherwise,
    per run and per transition, so an unattended demo still shows proposal cards."""

    def __init__(self, runtime: AgentRuntime, model: str) -> None:
        self.runtime = runtime
        self.model = model
        self._states: dict[str, WatcherState] = {}
        self._lock = threading.Lock()

    def on_tick(self, run: Run) -> None:
        with self._lock:
            state = self._states.setdefault(run.id, WatcherState())
        try:
            if isinstance(self.runtime.provider, OpenAIProvider):
                poll(self.runtime, state, run.id, model=self.model)
                return
            self._poll_with_canned_fallback(run, state)
        except Exception:
            logger.exception("auto-watcher poll failed for run %s", run.id)

    def _poll_with_canned_fallback(self, run: Run, state: WatcherState) -> None:
        # Peek at the run's own current state first (a free, local `get_state` tool call) so a
        # canned script is only ever built -- and `get_state`/`watch_feeds` only ever double-called
        # -- on an actual transition tick, not on the overwhelmingly common no-change tick.
        snapshot = self.runtime.invoke_tool(run.id, "get_state", {"run_id": run.id})
        if snapshot.get("ticks_completed", 0) == 0:
            return
        current = RiskState(snapshot["risk_state"])
        if current == state.last_seen_state:
            return
        previous = state.last_seen_state
        script = _canned_watcher_script(
            run.id, previous, current, snapshot["tick"], self.model,
            controller_name=run.controller_name,
        )
        poll(self.runtime, state, run.id, model=self.model, provider=script)
