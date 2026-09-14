"""`AgentRuntime`: the loop that owns every model call, tool call, proposal and audit entry
(docs/PLAN.md §6.10 -- "we own the loop, not the Agents SDK, so every tool call/approval is
logged"). One instance per process (like `api.runs.RunManager`); `api/routes_agent.py` is its only
caller.

Call order per turn (`converse`): build messages -> budget check -> `provider.chat()` (or a cache/
transcript fallback if the budget is tripped) -> log the model call -> execute every tool call the
model made (`invoke_tool`, which is the single choke point autonomy and refusal both go through) ->
feed tool results back -> repeat until the model stops calling tools or `max_steps` is hit.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from pydantic import ValidationError

from lumen_sim.agent.audit import AuditEntry, AuditLog
from lumen_sim.agent.autonomy import TOOL_AUTONOMY, is_within_ceiling
from lumen_sim.agent.cache import BudgetTracker, ResponseCache, TranscriptCache, scenario_state_hash
from lumen_sim.agent.llm import AssistantTurn, Message, Provider, ProviderUnavailable, ToolCall, price_usd
from lumen_sim.agent.proposals import ProposalCard, new_veto_deadline
from lumen_sim.agent.tools import TOOL_ARGS, TOOL_HANDLERS, TOOL_SPECS, ToolContext, ToolError
from lumen_sim.api.compare import CompareManager
from lumen_sim.api.runs import RunManager
from lumen_sim.risk.actions import AutonomyLevel
from lumen_sim.risk.state_machine import RiskState

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are the Lumen Agent, a governed copilot for blackout-survivability operations. You "
    "observe and recommend; you never control breakers or T0/T0-D changes, and no such tool "
    "exists for you to call. Ground every claim in a tool result -- never invent grid state."
)

MAX_TURN_STEPS = 6

# A conservative ceiling on a single turn's output tokens, used only to size the *pre-call budget
# reservation* (docs/briefs/S6-agent-fixes.md #2) -- not a real limit passed to the provider. No
# tool schema in this package produces a response anywhere near this large; reserving high means a
# borderline call fails the cap closed instead of slipping through, and `reconcile()` corrects the
# reservation down to the real cost immediately after the call returns.
MAX_OUTPUT_TOKENS_ESTIMATE = 4_000


def _estimate_input_tokens(messages: list[Message]) -> int:
    """`len(json) / 4` (the brief's own estimate): cheap, deterministic, and only ever used to decide
    how much to *reserve* before a real call -- the actual cost booked afterwards always comes from
    the provider's real `usage` counts."""
    raw = json.dumps([{"role": m.role, "content": m.content} for m in messages])
    return max(1, len(raw) // 4)


class RuntimeError_(RuntimeError):
    """Distinguishes an intentional refusal (autonomy, unknown tool) from a bug -- unused directly,
    kept for symmetry with `tools.ToolError`; refusals are returned as tool results, not raised."""


@dataclass
class AgentRuntime:
    provider: Provider
    run_manager: RunManager
    compare_manager: CompareManager = field(default_factory=CompareManager)
    autonomy_ceiling: AutonomyLevel = "L1"
    budget: BudgetTracker = field(default_factory=BudgetTracker)
    response_cache: ResponseCache = field(default_factory=ResponseCache)
    transcript_cache: TranscriptCache = field(default_factory=TranscriptCache)
    audit: AuditLog = field(default_factory=AuditLog)
    proposals: dict[str, ProposalCard] = field(default_factory=dict)
    paused_run_ids: set[str] = field(default_factory=set)

    def _tool_context(self) -> ToolContext:
        return ToolContext(run_manager=self.run_manager, compare_manager=self.compare_manager)

    # -- pause -----------------------------------------------------------------------------

    def pause(self, run_id: str) -> None:
        self.paused_run_ids.add(run_id)

    def resume(self, run_id: str) -> None:
        self.paused_run_ids.discard(run_id)

    def is_paused(self, run_id: str) -> bool:
        return run_id in self.paused_run_ids

    # -- proposals ---------------------------------------------------------------------------

    def audit_log(self, run_id: str) -> list[AuditEntry]:
        return self.audit.entries(run_id=run_id)

    def list_proposals(self, run_id: str) -> list[ProposalCard]:
        return sorted(
            (p for p in self.proposals.values() if p.run_id == run_id), key=lambda p: p.created_at
        )

    def decide_proposal(self, proposal_id: str, decision: str, note: str | None = None) -> ProposalCard:
        proposal = self.proposals.get(proposal_id)
        if proposal is None:
            raise KeyError(proposal_id)
        updated = proposal.model_copy(update={
            "status": "approved" if decision == "approved" else "rejected",
            "decided_at": datetime.now(UTC), "decision_note": note,
        })
        self.proposals[proposal_id] = updated
        self.audit.record(AuditEntry(
            kind="proposal_approved" if decision == "approved" else "proposal_rejected",
            run_id=proposal.run_id, detail=proposal.title, proposal_id=proposal_id,
        ))
        return updated

    # -- the loop ------------------------------------------------------------------------------

    def converse(
        self, run_id: str, user_message: str, model: str, *, intent: str, max_steps: int = MAX_TURN_STEPS,
        provider: Provider | None = None,
    ) -> AssistantTurn:
        """`provider`, when given, overrides `self.provider` for this turn only -- used by the
        automatic per-tick watcher (`agent.auto_watch.AutoWatcher`) to hand in a deterministic
        canned script when no real `OPENAI_API_KEY` is configured, so an unattended demo still
        produces proposal cards for a state escalation instead of a degraded fallback answer, while
        every other caller keeps using the runtime's own real provider untouched."""
        if self.is_paused(run_id):
            return AssistantTurn(content="agent is paused for this run -- no tool calls made")
        messages: list[Message] = [
            Message("system", SYSTEM_PROMPT), Message("user", user_message),
        ]
        for step_index in range(max_steps):
            result = self._chat(run_id, messages, model, intent, step_index, provider=provider)
            turn = result.turn
            if not turn.tool_calls:
                return turn
            messages.append(Message("assistant", turn.content or "", tool_calls=turn.tool_calls))
            for call in turn.tool_calls:
                tool_result = self.invoke_tool(run_id, call.name, call.arguments)
                messages.append(Message(
                    "tool", json.dumps(tool_result), tool_call_id=call.id, name=call.name,
                ))
        return AssistantTurn(content="stopped after max tool-call steps without a final answer")

    def _chat(
        self, run_id: str, messages: list[Message], model: str, intent: str, step_index: int = 0,
        *, provider: Provider | None = None,
    ):
        active_provider = provider if provider is not None else self.provider
        run = self.run_manager.get(run_id)
        scenario_id = run.scenario_id if run else "unknown"
        tick = run.ticks[-1].tick if run and run.ticks else 0
        risk_state = (
            list(RiskState)[int(run.ticks[-1].risk.get("state", 0))].value
            if run and run.ticks else RiskState.normal.value
        )
        # `step_index` plus the message this step is actually reacting to (docs/briefs/S6-agent-
        # fixes.md #4 and #5): step 0's message is the turn's own user prompt (so two citizens in
        # different cells, or asking different questions, never share a key even at the same tick),
        # and every later step's message is the tool result the model just saw -- so no two steps of
        # one multi-step turn ever collide on the same cache entry either.
        last_message = messages[-1].content if messages else ""
        key = scenario_state_hash(scenario_id, tick, risk_state, intent, f"{step_index}|{last_message}")

        estimated_cost = price_usd(
            model, _estimate_input_tokens(messages), MAX_OUTPUT_TOKENS_ESTIMATE,
        )
        if not self.budget.try_reserve(estimated_cost):
            return self._budget_fallback(run_id, scenario_id, key, model, reason="budget cap reached")

        try:
            result = active_provider.chat(messages, TOOL_SPECS, model)
        except ProviderUnavailable as exc:
            # No live provider at all (docs/briefs/S6-agent-fixes.md #10) -- release the reservation
            # (nothing was actually spent) and serve from cache exactly like a tripped budget would.
            self.budget.reconcile(estimated_cost, 0.0)
            return self._budget_fallback(run_id, scenario_id, key, model, reason=str(exc))
        except Exception:
            self.budget.reconcile(estimated_cost, 0.0)
            raise
        self.budget.reconcile(estimated_cost, result.cost_usd)
        self.audit.record(AuditEntry(
            kind="llm_response", run_id=run_id, model=result.model, input_tokens=result.input_tokens,
            output_tokens=result.output_tokens, cost_usd=result.cost_usd,
            detail=result.turn.content or f"{len(result.turn.tool_calls)} tool call(s)",
        ))
        self.response_cache.put(key, {
            "turn": _turn_to_dict(result.turn), "model": result.model,
        })
        return result

    def _budget_fallback(self, run_id: str, scenario_id: str, key: str, model: str, *, reason: str):
        cached = self.response_cache.get(key) or self.transcript_cache.get(scenario_id, key)
        if cached is not None:
            self.audit.record(AuditEntry(
                kind="budget_fallback", run_id=run_id, detail=f"{reason}; replayed cache key {key}",
            ))
            return _CachedResult(_turn_from_dict(cached["turn"]), cached.get("model", model))
        self.audit.record(AuditEntry(
            kind="budget_fallback", run_id=run_id, detail=f"{reason}; no cache entry for key {key}",
        ))
        return _CachedResult(
            AssistantTurn(content=f"{reason} and no offline transcript is cached for this state"),
            model,
        )

    # -- tool dispatch: the single choke point ------------------------------------------------

    def invoke_tool(self, run_id: str, tool_name: str, arguments: dict) -> dict:
        """Refuses (never raises) a call to a tool that doesn't exist -- covering L3 by omission,
        since no breaker/T0-D tool is ever defined in `tools.TOOL_HANDLERS` -- one above the
        runtime's `autonomy_ceiling`, one with invalid arguments, or any call at all while the run is
        paused (docs/briefs/S6-agent-fixes.md #9: this is the one choke point every caller goes
        through, including `watcher.poll()`'s direct `get_state` call, so pausing here actually stops
        the agent from doing anything to the run, not just from `converse` starting a new turn).
        Every outcome (refused or executed) is audited."""
        if self.is_paused(run_id):
            self.audit.record(AuditEntry(
                kind="tool_refused", run_id=run_id, tool_name=tool_name,
                detail=f"run {run_id} is paused -- {tool_name!r} refused",
            ))
            return {"error": f"run {run_id} is paused", "refused": True}

        handler = TOOL_HANDLERS.get(tool_name)
        if handler is None:
            self.audit.record(AuditEntry(
                kind="tool_refused", run_id=run_id, tool_name=tool_name,
                detail=f"{tool_name!r} is not a tool this agent has -- refused",
            ))
            return {"error": f"unknown tool {tool_name!r}", "refused": True}

        level = TOOL_AUTONOMY[tool_name]
        if not is_within_ceiling(level, self.autonomy_ceiling):
            self.audit.record(AuditEntry(
                kind="tool_refused", run_id=run_id, tool_name=tool_name,
                detail=f"{tool_name!r} needs autonomy {level}, ceiling is {self.autonomy_ceiling}",
            ))
            return {"error": f"{tool_name!r} exceeds the current autonomy ceiling", "refused": True}

        # Model-supplied (or transcript-cache-replayed) arguments are untrusted input: validate
        # against the tool's own Pydantic model *before* it ever reaches the handler
        # (docs/briefs/S6-agent-fixes.md #6), rather than splatting an arbitrary dict as kwargs.
        try:
            validated_args = TOOL_ARGS[tool_name].model_validate(arguments).model_dump()
        except ValidationError as exc:
            self.audit.record(AuditEntry(
                kind="tool_refused", run_id=run_id, tool_name=tool_name,
                detail=f"invalid arguments for {tool_name!r}: {exc}",
            ))
            return {"error": f"invalid arguments for {tool_name!r}", "refused": True}

        try:
            result = handler(self._tool_context(), **validated_args)
        except ToolError as exc:
            self.audit.record(AuditEntry(
                kind="tool_refused", run_id=run_id, tool_name=tool_name, detail=str(exc),
            ))
            return {"error": str(exc), "refused": True}
        except Exception as exc:  # a handler bug/edge case is an audited refusal, never a 500
            logger.exception("tool handler %r raised on validated arguments", tool_name)
            self.audit.record(AuditEntry(
                kind="tool_refused", run_id=run_id, tool_name=tool_name,
                detail=f"{tool_name!r} raised {exc.__class__.__name__}: {exc}",
            ))
            return {"error": f"{tool_name!r} failed unexpectedly", "refused": True}

        self.audit.record(AuditEntry(
            kind="tool_call", run_id=run_id, tool_name=tool_name, detail=json.dumps(result)[:500],
            grounded=result.get("grounded") if isinstance(result, dict) else None,
        ))
        if isinstance(result, dict) and result.get("status") == "ok" and "proposal" in result:
            card = ProposalCard.model_validate(result["proposal"])
            if card.status == "pending_veto" and card.veto_deadline is None:
                # S6 addendum: an L2 card is not indefinite limbo -- `VetoScheduler` auto-applies it
                # (via this same `decide_proposal`, never a second "apply" path) once this elapses
                # with no explicit rejection.
                card = card.model_copy(update={"veto_deadline": new_veto_deadline()})
            self.proposals[card.proposal_id] = card
            self.audit.record(AuditEntry(
                kind="proposal_created", run_id=run_id, tool_name=tool_name, detail=card.title,
                proposal_id=card.proposal_id,
            ))
        return result


@dataclass(frozen=True)
class _CachedResult:
    turn: AssistantTurn
    model: str


def _turn_to_dict(turn: AssistantTurn) -> dict:
    return {
        "content": turn.content,
        "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in turn.tool_calls],
    }


def _turn_from_dict(data: dict) -> AssistantTurn:
    return AssistantTurn(
        content=data.get("content"),
        tool_calls=tuple(
            ToolCall(c["id"], c["name"], c["arguments"]) for c in data.get("tool_calls", [])
        ),
    )
