"""One-off: generate the offline transcript cache for the four stage scenarios (docs/PLAN.md
section 3: tallinn_coldsnap, lviv_strike, valencia_blackout, cyber_scada) against the real OpenAI
provider, capped at $2 total (docs/briefs/S6-lumen-agent.md), so the demo can replay them with no
key and no network afterwards (`agent.cache.TranscriptCache`, consulted by
`AgentRuntime`'s budget fallback).

Per scenario: one full watcher-and-proposal pass (a real hazard run, then `watcher.poll()` once),
one multilingual alert draft (ET/RU/UK/ES/EN in one `draft_alert` call), and two grounded citizen
answers. Uses `LUMEN_MODEL_FAST` (Luna) throughout, matching docs/PLAN.md §6.10's model assignment
for "development + tests + watcher + alerts + citizen assistant".

Run from `sim/`: `PY scripts/generate_agent_cache.py`. Requires `OPENAI_API_KEY` in the environment
(never read from `.env` by this script either -- export it yourself, e.g. `set -a && source
../.env && set +a`) and prints the running total after every call plus the final spend; stops early
(without writing an incomplete scenario's file) if a call would cross the cap.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lumen_sim.agent.cache import BudgetTracker, TranscriptCache  # noqa: E402
from lumen_sim.agent.llm import OpenAIProvider, fast_model  # noqa: E402
from lumen_sim.agent.runtime import AgentRuntime  # noqa: E402
from lumen_sim.agent.watcher import WatcherState, poll  # noqa: E402
from lumen_sim.api.compare import CompareManager  # noqa: E402
from lumen_sim.api.runs import RunManager  # noqa: E402

CAP_USD = 2.0
ALERT_LANGUAGES = ("et", "ru", "uk", "es", "en")

# Small tick caps: each scenario only needs to reach its own first meaningful risk escalation
# (verified against a real run before writing this script -- see the S6 reply to the supervisor).
SCENARIOS: tuple[tuple[str, int], ...] = (
    ("tallinn_coldsnap", 17),  # Warning at tick 16
    ("lviv_strike", 2),  # Emergency from tick 0
    ("cyber_scada", 9),  # Emergency by tick 8
    ("valencia_blackout", 2),  # Emergency from tick 0
)


def _wait_until(predicate, timeout_s: float = 120.0, interval_s: float = 0.1) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return predicate()


def _new_cache_entries(runtime: AgentRuntime, seen_keys: set[str]) -> dict[str, dict]:
    """Every response-cache entry that appeared since `seen_keys` was last taken, mutating it to the
    new snapshot in place. `AgentRuntime._chat` keys each *step* of a `converse()` call separately
    now (docs/briefs/S6-agent-fixes.md #4/#5: step index and the message it's reacting to are both
    part of the key) -- diffing the whole cache before/after a call is what lets this script harvest
    exactly the entries that call just wrote without reverse-engineering that internal key scheme."""
    current = runtime.response_cache.items()
    fresh = {key: value for key, value in current.items() if key not in seen_keys}
    seen_keys.update(current)
    return fresh


def main() -> None:
    budget = BudgetTracker(cap_usd=CAP_USD, demo_reserve_usd=0.0)
    run_manager = RunManager()
    runtime = AgentRuntime(
        provider=OpenAIProvider(), run_manager=run_manager, compare_manager=CompareManager(),
        autonomy_ceiling="L2", budget=budget,
    )
    model = fast_model()
    transcripts = TranscriptCache()
    seen_keys: set[str] = set()

    for scenario_id, max_ticks in SCENARIOS:
        if budget.is_tripped():
            print(f"[cache] budget cap reached before {scenario_id} -- stopping")
            break

        print(f"\n=== {scenario_id} (max_ticks={max_ticks}) ===")
        run = run_manager.create(scenario_id, "lumen_milp", max_ticks)
        if not _wait_until(lambda run=run: run.status in ("completed", "failed")):
            print(f"[cache] {scenario_id} run did not finish in time -- skipping")
            continue
        if run.status == "failed":
            print(f"[cache] {scenario_id} run failed ({run.error}) -- skipping")
            continue

        entries: dict[str, dict] = {}

        # 1. One full watcher-and-proposal pass.
        watcher_state = WatcherState()
        poll(runtime, watcher_state, run.id, model=model)
        entries.update(_new_cache_entries(runtime, seen_keys))
        print(f"[cache] watcher pass done -- spent so far: ${budget.spent_usd:.4f}")

        if budget.is_tripped():
            print(f"[cache] budget cap reached mid-{scenario_id} -- writing partial cache")
            transcripts.save(scenario_id, entries)
            break

        # 2. One multilingual alert draft, all five languages in one call.
        alert_prompt = (
            f"For run_id {run.id!r}, draft an alert for segment 'general_public' in these "
            f"languages: {list(ALERT_LANGUAGES)}. Brief: grid stress rising, follow official "
            "guidance. Call draft_alert (with this run_id, channel='pwa_push') with one composed "
            "text per language, then stop."
        )
        runtime.converse(run.id, alert_prompt, model=model, intent="draft_alert:general_public")
        entries.update(_new_cache_entries(runtime, seen_keys))
        print(f"[cache] alert draft done -- spent so far: ${budget.spent_usd:.4f}")

        # 3. Two grounded citizen answers.
        cell_id = run.ctx.city.cells[0].id
        questions = ["Is my power on right now?", "Where is the nearest shelter?"]
        for i, question in enumerate(questions):
            if budget.is_tripped():
                print(f"[cache] budget cap reached before citizen Q{i + 1} -- stopping")
                break
            citizen_prompt = (
                f"For run_id {run.id!r}, a citizen in cell {cell_id!r} asks: {question!r}. "
                "Call answer_citizen (with this run_id and cell_id), then answer plainly."
            )
            runtime.converse(run.id, citizen_prompt, model=model, intent=f"citizen:{i}")
            entries.update(_new_cache_entries(runtime, seen_keys))
            print(f"[cache] citizen Q{i + 1} done -- spent so far: ${budget.spent_usd:.4f}")

        transcripts.save(scenario_id, entries)
        print(f"[cache] wrote {len(entries)} entries for {scenario_id}")

    print(f"\n=== final spend: ${budget.spent_usd:.4f} (cap ${CAP_USD:.2f}) ===")


if __name__ == "__main__":
    main()
