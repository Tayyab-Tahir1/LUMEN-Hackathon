"""Audit log (docs/PLAN.md §6.10): every proposal, approval, rejection and tool call, with tokens
and cost -- the EU AI Act Annex III(2) logging/interruptibility requirement this whole package is
designed to. Append-only, in-memory, one per `AgentRuntime` (mirrors `api.runs.Run`'s "one process,
one demo" scope -- see that module's docstring).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

AuditEventKind = Literal[
    "llm_response", "tool_call", "tool_refused", "proposal_created", "proposal_approved",
    "proposal_rejected", "budget_fallback",
]


class AuditEntry(BaseModel):
    entry_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    kind: AuditEventKind
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    run_id: str | None = None
    tool_name: str | None = None
    detail: str = ""
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    proposal_id: str | None = None
    grounded: bool | None = None  # set on an `answer_citizen` tool_call entry (docs/briefs/S6-
    # agent-fixes.md #3): the structured result's own `grounded` flag, not a substring match over
    # `detail`'s serialised JSON -- "false" appearing anywhere in a *grounded* answer's payload
    # (e.g. a dark cell's `"energised": false`) used to flip this to ungrounded by accident.


class AuditLog:
    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []

    def record(self, entry: AuditEntry) -> AuditEntry:
        self._entries.append(entry)
        return entry

    def entries(self, run_id: str | None = None) -> list[AuditEntry]:
        if run_id is None:
            return list(self._entries)
        return [e for e in self._entries if e.run_id == run_id]

    def total_cost_usd(self) -> float:
        return sum(e.cost_usd for e in self._entries)
