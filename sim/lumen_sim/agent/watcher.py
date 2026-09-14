"""The 24/7 precursor watcher (docs/PLAN.md §6.10): runs on state change only, not every tick --
polling a run every tick would burn budget for no reason once a run can span hundreds of ticks.
`WatcherState` is the caller's job to hold between polls (per run id); this module is pure with
respect to it.
"""

from __future__ import annotations

from dataclasses import dataclass

from lumen_sim.agent.llm import AssistantTurn, Provider
from lumen_sim.agent.runtime import AgentRuntime
from lumen_sim.risk.state_machine import RiskState


@dataclass
class WatcherState:
    """`last_seen_state` starts at `normal` -- the risk ladder's own floor -- rather than `None`, so
    a fresh watcher's very first poll of a run that is (still) Normal costs nothing; only an actual
    move up (or down) the ladder counts as the "state change" the watcher exists to catch."""

    last_seen_state: RiskState = RiskState.normal


def poll(
    runtime: AgentRuntime, watcher_state: WatcherState, run_id: str, model: str,
    *, provider: Provider | None = None,
) -> AssistantTurn | None:
    """Checks the run's latest computed tick; if the risk state has moved since the last poll,
    drives one agent turn (raise the state with a rationale, then whatever follow-up the model's
    tools warrant) and returns its final turn. Returns `None` on a no-change poll -- the watcher's
    entire point is to do nothing observable most of the time. `provider`, when given, overrides
    the runtime's own provider for this turn only (see `AgentRuntime.converse`'s docstring --
    `agent.auto_watch.AutoWatcher`'s canned no-key fallback)."""
    state = runtime.invoke_tool(run_id, "get_state", {"run_id": run_id})
    if state.get("ticks_completed", 0) == 0:
        return None
    current = RiskState(state["risk_state"])
    if watcher_state.last_seen_state == current:
        return None
    previous = watcher_state.last_seen_state
    watcher_state.last_seen_state = current

    prompt = (
        f"Risk state moved from {previous.value} to {current.value} "
        f"at tick {state['tick']} of run {run_id}. Call watch_feeds to see what triggered it, call "
        "raise_state with a written rationale, and if the state warrants it propose a dispatch or "
        "shedding response."
    )
    return runtime.converse(run_id, prompt, model, intent=f"watcher:{current.value}", provider=provider)
