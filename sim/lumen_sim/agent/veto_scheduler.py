"""Auto-applies an un-decided L2 `pending_veto` proposal once its veto window elapses (S6 addendum:
"an operator's silence within the window is consent, not indefinite limbo" -- PLAN §6.10's "act
within a pre-approved playbook, with a veto window" was previously only half-built, since nothing
ever closed the window). Runs as a daemon thread polling on a short interval, stoppable via a
`threading.Event` so `app.py`'s shutdown hook can join it -- in particular so `uvicorn --reload`'s
restart cycle (kill the worker process, start a new one on every file change) never hangs waiting
for an unbounded background thread to notice it should stop.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime

from lumen_sim.agent.runtime import AgentRuntime

logger = logging.getLogger(__name__)

_DEFAULT_POLL_INTERVAL_S = 1.0


class VetoScheduler:
    def __init__(self, runtime: AgentRuntime, poll_interval_s: float = _DEFAULT_POLL_INTERVAL_S) -> None:
        self.runtime = runtime
        self._poll_interval_s = poll_interval_s
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="lumen-veto-scheduler")
        self._thread.start()

    def stop(self, timeout_s: float = 2.0) -> None:
        """Idempotent, and bounded: joins with a timeout rather than forever, so a slow/stuck
        `decide_proposal` call can never itself hang process shutdown -- the whole point of this
        method existing."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.wait(self._poll_interval_s):
            self._apply_expired()

    def _apply_expired(self) -> None:
        now = datetime.now(UTC)
        # Snapshot first: `decide_proposal` mutates `self.runtime.proposals` in place, and iterating
        # a dict while another thread (an operator's own decision, arriving concurrently over the
        # API) mutates it would risk `RuntimeError: dictionary changed size during iteration`.
        expired = [
            p for p in self.runtime.proposals.values()
            if p.status == "pending_veto" and p.veto_deadline is not None and p.veto_deadline <= now
        ]
        for proposal in expired:
            # Re-check immediately before acting: an operator may have approved/rejected it in the
            # gap between the snapshot above and this call. Auto-apply must never overwrite a human
            # decision that landed in that window.
            current = self.runtime.proposals.get(proposal.proposal_id)
            if current is None or current.status != "pending_veto":
                continue
            try:
                self.runtime.decide_proposal(
                    proposal.proposal_id, "approved",
                    note=f"veto window elapsed at {proposal.veto_deadline.isoformat()} with no rejection",
                )
            except KeyError:
                continue  # deleted concurrently -- nothing left to apply
