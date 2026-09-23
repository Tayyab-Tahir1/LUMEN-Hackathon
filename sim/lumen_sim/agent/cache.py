"""Response cache, budget guardrail and the offline transcript cache (docs/PLAN.md §6.10):

- `scenario_state_hash` keys a response cache entry to "this scenario, at this tick, in this risk
  state" so a replayed run (same scenario, same controller, same hazard timeline -- deterministic)
  costs nothing the second time, and so the offline transcripts recorded once with the real
  provider can be looked up by the same key at demo time.
- `BudgetTracker` is the hard spend cap: `LUMEN_AGENT_BUDGET_USD` (default 6.0) minus a
  `demo_reserve_usd` (default 2.0) is the *usable* budget for anything before the final demo: once
  spend crosses it, `AgentRuntime` stops calling the real provider and falls back to the response
  cache / offline transcripts (docs/briefs/S6-lumen-agent.md), preserving the reserve for game day.
- `TranscriptCache` reads/writes `sim/data/agent_cache/<scenario_id>.json`: one JSON file per stage
  scenario, `{state_hash: {"turn": {...}, "model": ..., "tool_name": ...}}`, generated once against
  the real provider (`scripts/generate_agent_cache.py`, capped at $2 total) and replayed forever
  after -- no key, no network and no spend needed to demo offline.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_BUDGET_USD = 6.0
DEFAULT_DEMO_RESERVE_USD = 2.0

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "agent_cache"


def budget_cap_usd() -> float:
    # `or`, not a default arg: docker compose passes an unset .env knob through as "" (S9 addendum).
    return float(os.environ.get("LUMEN_AGENT_BUDGET_USD") or DEFAULT_BUDGET_USD)


def scenario_state_hash(scenario_id: str, tick: int, risk_state: str, intent: str, message: str = "") -> str:
    """`intent` is the tool/prompt family (e.g. "watcher_raise_state", "draft_alert:ET"); `message`
    is the actual prompt text for this turn (docs/briefs/S6-agent-fixes.md #5) -- two citizens in
    different cells, or asking different questions, share the same `intent` ("citizen") but must
    never share a cache entry, since the message itself is where the cell id and the question live."""
    raw = f"{scenario_id}|{tick}|{risk_state}|{intent}|{message}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


@dataclass
class BudgetTracker:
    """`spent_usd` is money already booked against completed calls; `reserved_usd` is money
    provisionally set aside for calls currently in flight. `try_reserve`/`reconcile` are the only
    way to move money between "nothing", "reserved" and "spent" -- both take `_lock`, so concurrent
    requests (FastAPI's sync route handlers run in a threadpool, i.e. real OS threads) cannot both
    observe room under the cap and both proceed (docs/briefs/S6-agent-fixes.md #2: the previous
    check-then-record was a classic TOCTOU race)."""

    cap_usd: float = field(default_factory=budget_cap_usd)
    demo_reserve_usd: float = DEFAULT_DEMO_RESERVE_USD
    spent_usd: float = 0.0
    reserved_usd: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    @property
    def usable_cap_usd(self) -> float:
        return max(0.0, self.cap_usd - self.demo_reserve_usd)

    def is_tripped(self) -> bool:
        with self._lock:
            return self.spent_usd + self.reserved_usd >= self.usable_cap_usd

    def try_reserve(self, amount: float) -> bool:
        """Atomically reserves `amount` iff `spent + reserved + amount` still fits under the usable
        cap; otherwise reserves nothing and returns `False`. The one gate a real-provider call must
        pass before it may be made at all."""
        with self._lock:
            if self.spent_usd + self.reserved_usd + amount > self.usable_cap_usd:
                return False
            self.reserved_usd += amount
            return True

    def reconcile(self, reserved_amount: float, actual_amount: float) -> None:
        """Releases a `try_reserve`d amount and books the real cost in its place -- called whether
        the call that reserved it succeeded (actual may differ from the estimate) or raised (actual
        `0.0`, releasing the reservation with nothing spent)."""
        with self._lock:
            self.reserved_usd = max(0.0, self.reserved_usd - reserved_amount)
            self.spent_usd += actual_amount

    def record(self, cost_usd: float) -> None:
        """Books a cost with no prior reservation -- for callers (tests, cache-fallback bookkeeping)
        that never went through `try_reserve`."""
        with self._lock:
            self.spent_usd += cost_usd


@dataclass
class ResponseCache:
    """In-memory cache for one `AgentRuntime`'s lifetime, keyed by `scenario_state_hash`. Distinct
    from `TranscriptCache`, which is the on-disk, pre-generated fallback for a fully offline demo."""

    _entries: dict[str, dict] = field(default_factory=dict)

    def get(self, key: str) -> dict | None:
        return self._entries.get(key)

    def put(self, key: str, value: dict) -> None:
        self._entries[key] = value

    def items(self) -> dict[str, dict]:
        """A snapshot of every entry (`scripts/generate_agent_cache.py`: diffing this before/after a
        `converse()` call is how it harvests exactly the entries that call just wrote, without having
        to reverse-engineer `AgentRuntime._chat`'s internal key scheme -- step index, message hash and
        all -- from the outside)."""
        return dict(self._entries)


class TranscriptCache:
    """On-disk cache of real-provider transcripts for the stage scenarios, generated once
    (`scripts/generate_agent_cache.py`) and replayed with no key and no network at demo time."""

    def __init__(self, cache_dir: Path = CACHE_DIR) -> None:
        self.cache_dir = cache_dir

    def _path(self, scenario_id: str) -> Path:
        return self.cache_dir / f"{scenario_id}.json"

    def load(self, scenario_id: str) -> dict[str, dict]:
        path = self._path(scenario_id)
        if not path.exists():
            return {}
        return json.loads(path.read_text())

    def get(self, scenario_id: str, key: str) -> dict | None:
        return self.load(scenario_id).get(key)

    def save(self, scenario_id: str, entries: dict[str, dict]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._path(scenario_id).write_text(json.dumps(entries, indent=2, sort_keys=True))
