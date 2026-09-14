"""Proposal cards (docs/PLAN.md §6.10, docs/briefs/S6-lumen-agent.md's shape): the one artefact
every acting tool call produces instead of touching a run directly. `status` starts at
`pending_approval` (L0/L1) or `pending_veto` (L2 -- "act within pre-approved playbooks with a veto
window") and is moved to `approved`/`rejected` by `POST /runs/{id}/agent/proposals`, matching the
existing `risk.actions.ReadinessAction` decision flow (`POST /runs/{id}/actions`) rather than
inventing a second one. No proposal here ever auto-applies to a run -- see docs/API.md's "operator
actions/overrides don't re-simulate" limitation, which applies just as much to the agent's own
proposals as to a human operator's.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from lumen_sim.risk.actions import AutonomyLevel

ProposalStatus = Literal["pending_approval", "pending_veto", "approved", "rejected"]

DEFAULT_VETO_SECONDS = 600


def initial_status(autonomy: AutonomyLevel) -> ProposalStatus:
    return "pending_veto" if autonomy == "L2" else "pending_approval"


def veto_seconds() -> int:
    """How long an L2 `pending_veto` card sits before `agent.veto_scheduler.VetoScheduler`
    auto-applies it (S6 addendum: "an operator's silence within the window is consent, not
    indefinite limbo") -- read fresh on every call, like every other env-configurable knob in this
    package, rather than frozen at import time."""
    return int(os.environ.get("LUMEN_VETO_SECONDS", DEFAULT_VETO_SECONDS))


class KpiDelta(BaseModel):
    """One row of a `ProposalCard`'s KPI-impact table (S6 addendum, so the console can render it
    directly instead of an opaque `{metric: value}` map)."""

    label: str
    before: float
    after: float
    unit: str


class ProposalCard(BaseModel):
    proposal_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    run_id: str
    tick: int
    autonomy: AutonomyLevel
    title: str
    why_now: str
    kpi_deltas: list[KpiDelta] = Field(default_factory=list)
    setpoints: list[dict] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    status: ProposalStatus = "pending_approval"
    tool_name: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    decided_at: datetime | None = None
    decision_note: str | None = None
    # Set only on an L2 `pending_veto` card, by `AgentRuntime.invoke_tool` at creation time -- an
    # `approved`/`rejected` card (decided before or after its window) keeps whatever deadline it
    # already had, purely as a record of when auto-apply *would* have fired.
    veto_deadline: datetime | None = None


def new_veto_deadline() -> datetime:
    return datetime.now(UTC) + timedelta(seconds=veto_seconds())
