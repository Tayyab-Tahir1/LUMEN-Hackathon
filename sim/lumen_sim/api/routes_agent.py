"""Lumen Agent endpoints (docs/PLAN.md §6.10, docs/briefs/S6-lumen-agent.md): proposal review,
audit trail, pause, and the two standalone agent actions (alert drafting, citizen Q&A) that don't
need a full conversational turn to be useful from the console.

`runtime` is one process-wide `AgentRuntime` sharing `routes_runs.manager` / `routes_compare.manager`
-- the same run registry the REST run lifecycle uses, not a second one -- so a proposal the agent
makes about `run_id` is about the same run `GET /runs/{id}` reports on.
"""

from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from lumen_sim.agent.audit import AuditEntry
from lumen_sim.agent.auto_watch import AutoWatcher
from lumen_sim.agent.autonomy import autonomy_rank
from lumen_sim.agent.llm import OfflineProvider, OpenAIProvider, ProviderUnavailable, fast_model
from lumen_sim.agent.proposals import ProposalCard
from lumen_sim.agent.runtime import AgentRuntime
from lumen_sim.agent.veto_scheduler import VetoScheduler
from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.routes_compare import manager as compare_manager
from lumen_sim.api.routes_runs import manager as run_manager
from lumen_sim.risk.actions import AutonomyLevel

logger = logging.getLogger(__name__)

router = APIRouter(tags=["agent"])


def _default_provider():
    try:
        return OpenAIProvider()
    except ProviderUnavailable:
        # No key in this environment: `OfflineProvider` refuses every call, which sends
        # `AgentRuntime._chat` straight to the transcript cache -- the documented offline demo path
        # -- instead of an empty-script `MockProvider` raising a bare `AssertionError`
        # (docs/briefs/S6-agent-fixes.md #10).
        return OfflineProvider()


# "L1 recommend" is the PLAN §6.10 default; an operator raises it for a demo/console session that
# wants L2 playbooks (assign_hubs, draft_alert) to actually land `pending_veto` cards instead of
# being refused at the ceiling -- env-configurable like every other process-wide knob in this API
# (`LUMEN_MAX_CONCURRENT_RUNS`, `LUMEN_RUN_TTL_MIN`), not yet a runtime-changeable REST setting.
_MAX_OPERATOR_CEILING: AutonomyLevel = "L2"  # L3 is never a valid ceiling -- there is no L3 tool at all


def _resolve_autonomy_ceiling() -> AutonomyLevel:
    """Validated at import (docs/briefs/S6-agent-fixes.md #8): an unset/valid env value passes
    through unchanged, but garbage or an attempt to raise the ceiling past L2 is clamped, not passed
    on unchecked to `AgentRuntime.autonomy_ceiling`."""
    raw = os.environ.get("LUMEN_AGENT_AUTONOMY_CEILING", "L1")
    try:
        rank = autonomy_rank(raw)  # type: ignore[arg-type]
    except KeyError:
        logger.warning("LUMEN_AGENT_AUTONOMY_CEILING=%r is not a valid autonomy level; using L1", raw)
        return "L1"
    max_rank = autonomy_rank(_MAX_OPERATOR_CEILING)
    if rank > max_rank:
        logger.warning(
            "LUMEN_AGENT_AUTONOMY_CEILING=%r exceeds the max operator ceiling; clamping to %s",
            raw, _MAX_OPERATOR_CEILING,
        )
        return _MAX_OPERATOR_CEILING
    return raw  # type: ignore[return-value]


_AUTONOMY_CEILING = _resolve_autonomy_ceiling()

runtime = AgentRuntime(
    provider=_default_provider(), run_manager=run_manager, compare_manager=compare_manager,
    autonomy_ceiling=_AUTONOMY_CEILING,
)

# S6 addendum: wires the watcher into every run's own tick loop (docs/PLAN.md §6.10's "runs on
# state change only", now actually driven by the run instead of needing a caller to poll it by
# hand) and starts the veto-window auto-apply background thread. `app.py`'s lifespan starts/stops
# `veto_scheduler`; the tick hook itself needs no such lifecycle -- it just stops firing once
# `run_manager` stops producing ticks.
_auto_watcher = AutoWatcher(runtime, model=fast_model())
run_manager.add_tick_hook(_auto_watcher.on_tick)
veto_scheduler = VetoScheduler(runtime)


def _require_run(run_id: str) -> None:
    if run_manager.get(run_id) is None:
        raise HTTPException(status_code=404, detail=f"no run {run_id}")


class ProposalDecisionRequest(BaseModel):
    proposal_id: str
    decision: str  # "approved" | "rejected"
    note: str | None = None


class AlertDraftRequest(BaseModel):
    run_id: str
    segment: str
    languages: list[str]
    brief: str
    channel: str = "pwa_push"


class CitizenQuestionRequest(BaseModel):
    run_id: str
    cell_id: str
    question: str


class CitizenAnswerResponse(BaseModel):
    grounded: bool
    answer: str


@router.get("/runs/{run_id}/agent/proposals", response_model=list[ProposalCard],
            operation_id="list_agent_proposals")
def list_agent_proposals(run_id: str) -> list[ProposalCard]:
    _require_run(run_id)
    return runtime.list_proposals(run_id)


@router.post("/runs/{run_id}/agent/proposals", response_model=ProposalCard,
             dependencies=[Depends(rate_limit)], operation_id="decide_agent_proposal")
def decide_agent_proposal(run_id: str, body: ProposalDecisionRequest) -> ProposalCard:
    _require_run(run_id)
    if body.decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'approved' or 'rejected'")
    try:
        proposal = runtime.decide_proposal(body.proposal_id, body.decision, body.note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"no proposal {body.proposal_id}") from exc
    if proposal.run_id != run_id:
        raise HTTPException(status_code=404, detail=f"proposal {body.proposal_id} is not on run {run_id}")
    return proposal


@router.get("/runs/{run_id}/agent/audit", response_model=list[AuditEntry], operation_id="get_agent_audit")
def get_agent_audit(run_id: str) -> list[AuditEntry]:
    _require_run(run_id)
    return runtime.audit_log(run_id)


@router.post("/runs/{run_id}/agent/pause", status_code=204, dependencies=[Depends(rate_limit)],
             operation_id="pause_agent")
def pause_agent(run_id: str, resume: bool = False) -> None:
    """`?resume=true` un-pauses instead -- the brief's one pause endpoint doing both, matching
    `POST /runs/{id}/cells/{cell}/shed` vs `.../restore`'s pattern of a boolean flip on one run."""
    _require_run(run_id)
    runtime.resume(run_id) if resume else runtime.pause(run_id)


@router.post("/agent/alerts/draft", response_model=ProposalCard, dependencies=[Depends(rate_limit)],
             operation_id="draft_agent_alert")
def draft_agent_alert(body: AlertDraftRequest) -> ProposalCard:
    _require_run(body.run_id)
    prompt = (
        f"For run_id {body.run_id!r}, draft an alert for segment {body.segment!r} in these "
        f"languages: {body.languages}. Brief: {body.brief}. Call draft_alert (with this run_id, "
        f"channel={body.channel!r}) with one composed text per language, then stop."
    )
    # Snapshot the proposal ids that exist *before* this call so the result only ever returns a card
    # this converse() actually created -- never a stale or another caller's card left over from an
    # earlier draft on the same run (docs/briefs/S6-agent-fixes.md #7).
    before_ids = {p.proposal_id for p in runtime.list_proposals(body.run_id)}
    turn = runtime.converse(body.run_id, prompt, model=fast_model(), intent=f"draft_alert:{body.segment}")
    drafts = [
        p for p in runtime.list_proposals(body.run_id)
        if p.tool_name == "draft_alert" and p.proposal_id not in before_ids
    ]
    if not drafts:
        raise HTTPException(
            status_code=502, detail=f"agent did not draft an alert: {turn.content or 'no response'}"
        )
    return drafts[-1]


@router.post("/agent/citizen", response_model=CitizenAnswerResponse, dependencies=[Depends(rate_limit)],
             operation_id="ask_agent_citizen")
def ask_agent_citizen(body: CitizenQuestionRequest) -> CitizenAnswerResponse:
    _require_run(body.run_id)
    prompt = (
        f"For run_id {body.run_id!r}, a citizen in cell {body.cell_id!r} asks: {body.question!r}. "
        "Call answer_citizen (with this run_id and cell_id), then answer plainly."
    )
    # Same before/after snapshot as the alert draft above, over audit entries rather than proposals
    # (an ungrounded refusal never creates a proposal at all): only this call's own `answer_citizen`
    # tool_call entries decide `grounded`, never a stale one from an earlier question on this run.
    before_count = len(runtime.audit_log(body.run_id))
    turn = runtime.converse(body.run_id, prompt, model=fast_model(), intent="citizen")
    new_entries = runtime.audit_log(body.run_id)[before_count:]
    citizen_calls = [
        e for e in new_entries if e.tool_name == "answer_citizen" and e.kind == "tool_call"
    ]
    # `grounded` comes straight from the tool's own structured result (docs/briefs/S6-agent-fixes.md
    # #3), never from substring-matching the serialised audit `detail` -- a *grounded* answer about a
    # currently-dark cell serialises `"energised": false`, and "false" appearing anywhere in that
    # JSON used to flip this flag the wrong way.
    grounded = bool(citizen_calls) and citizen_calls[-1].grounded is True
    return CitizenAnswerResponse(grounded=grounded, answer=turn.content or "")
