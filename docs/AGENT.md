# Lumen Agent (S6)

A governed copilot, never the controller (docs/PLAN.md §6.10). Hard constraints (breaker
operations, T0/T0-D changes) live in the MILP and rule engine and are never exposed to the agent as
a tool at all -- there is no code path from a tool call to a breaker, so there is nothing for an
autonomy check to fail open on.

## Module map (`sim/lumen_sim/agent/`)

| File | What it owns |
|---|---|
| `llm.py` | The provider adapter: one tool-calling chat interface. `OpenAIProvider` (Responses API, function calling, `strict` structured outputs), `MockProvider` (deterministic, scripted) and `OfflineProvider` (no key: refuses every call, routing straight to the transcript cache). Model ids, pricing table. |
| `autonomy.py` | `TOOL_AUTONOMY`: every tool's L0-L3 level (reuses `risk.actions.AutonomyLevel`, not a second type). No entry is ever `"L3"`. |
| `proposals.py` | `ProposalCard`, `KpiDelta`, `initial_status` (`pending_approval` for L0/L1, `pending_veto` for L2) and `veto_seconds`/`new_veto_deadline` (`LUMEN_VETO_SECONDS`, default 600). |
| `audit.py` | `AuditLog`/`AuditEntry`: every LLM call, tool call, refusal, proposal and decision, with tokens/cost/`grounded`, filterable by `run_id`. |
| `cache.py` | `scenario_state_hash`, `BudgetTracker` (the hard spend cap, atomic reserve/reconcile), `ResponseCache` (in-memory, per run process) and `TranscriptCache` (on-disk, `sim/data/agent_cache/<scenario_id>.json`). |
| `tools.py` | The 12 tools themselves (`TOOL_SPECS`, `TOOL_HANDLERS`, `TOOL_ARGS`) and `ToolContext`. |
| `runtime.py` | `AgentRuntime`: owns the loop (`converse`), the single tool-dispatch choke point (`invoke_tool`, also where pause is enforced), proposal decisions and pause/resume. |
| `watcher.py` | `poll()`: runs on state change only, not every tick. |
| `auto_watch.py` | `AutoWatcher`: wires `poll()` into every run's own tick loop via `RunManager.add_tick_hook`; falls back to a deterministic canned script when no key is configured. |
| `veto_scheduler.py` | `VetoScheduler`: a daemon thread that auto-applies an un-decided `pending_veto` card once `ProposalCard.veto_deadline` elapses, through the same `decide_proposal` a human approval uses. Started/stopped by `api/app.py`'s lifespan. |

API: `sim/lumen_sim/api/routes_agent.py` -- `GET /runs/{id}/agent/proposals` and
`POST /runs/{id}/agent/proposals` (decision in the body: `{"proposal_id", "decision", "note"}`, not
in the URL), `GET /runs/{id}/agent/audit`, `POST /runs/{id}/agent/pause` (`?resume=true` to
un-pause), `POST /agent/alerts/draft`, `POST /agent/citizen` -- unchanged by the S6 addendum below;
only `ProposalCard`'s own body grew two fields (`kpi_deltas`'s shape, `veto_deadline`). One
process-wide `AgentRuntime` sharing `routes_runs.manager` / `routes_compare.manager` -- the same run
registry the REST run lifecycle uses, not a second one.

## We own the loop

Not the OpenAI Agents SDK: `AgentRuntime.converse` builds the message list itself, calls
`provider.chat()`, and routes every resulting tool call through `invoke_tool` -- the one place
autonomy is checked, refusals are decided, and the audit log is written -- before feeding the tool
result back and looping (bounded by `MAX_TURN_STEPS = 6`). This is what makes every tool call,
approval and rejection loggable (EU AI Act Annex III(2): human oversight, operational constraints
the system cannot override, interruptibility, logging).

## Model ids (verified 2026-09-23, GPT-6 launch)

Verified against the account's own `client.models.list()` (a free, no-generation call) on
2026-09-23, the day after the GPT-6 launch, cross-checked against
[OpenAI's API pricing page](https://developers.openai.com/api/docs/pricing) (Standard tier):

| Env var | Default | Verified id | Price (input / output, per 1M tokens) |
|---|---|---|---|
| `LUMEN_MODEL_FAST` | `gpt-6-luna` | exists in the account's model list | $0.10 / $0.50 |
| `LUMEN_MODEL_STRONG` | `gpt-6-sol` | exists in the account's model list | $2.00 / $10.00 |

Both support the Responses API with function calling and structured outputs at every reasoning
level, which is what this adapter uses. Against the S6 defaults this halves the fast tier
(`gpt-5.6-luna` was $0.20 / $1.20, so a typical watcher, alert or citizen call now costs about
40 % of what it did) and swaps Terra for Sol at the same input price and a lower output price.
`gpt-6-astra` ($10 / $50) exists in the list and is priced in `MODEL_PRICING` so it fails the cap
closed at its real rate, but is never used; PLAN §6.10's "no Sol/Astra" was written when Sol was
the GPT-5.6 flagship, and its intent, no flagship-priced calls, still holds. The GPT-5.6 ids stay
in the pricing table for anyone pinning them via env.
`MODEL_PRICING` in `llm.py` is the single place these numbers live; **re-verify both the ids and
the prices before relying on this table for a real budget**, since neither is guaranteed to still
be current by the time this is read. `price_usd()` matches `model` against `MODEL_PRICING` by exact
id first, then by longest-matching prefix (the real Responses API returns a dated snapshot id like
`gpt-5.6-luna-2026-07-30`, not the bare alias requested, and it must still price like `gpt-5.6-luna`
rather than falling through). Anything matching nothing at all is charged `UNKNOWN_MODEL_RATE`
($10/$30 per 1M, well above Sol's own rate) -- **never `0.0`**: a renamed/retired id must fail the
budget cap closed, not silently cost nothing forever (docs/briefs/S6-agent-fixes.md #1 -- this was
the first of two critical budget bugs the Opus review of this package found; see "Fix round" below).

Model *assignment* (docs/PLAN.md §6.10): development + tests + watcher + alerts + citizen assistant
use `LUMEN_MODEL_FAST`; final-demo dispatch proposals + incident reports use `LUMEN_MODEL_STRONG`.
This package does not enforce that split itself (every tool works with either model) -- callers
(the watcher, the API routes) pass whichever model the brief assigns to their use case via the
`model=` argument on `AgentRuntime.converse`.

## Autonomy levels

| Level | Meaning | Tools |
|---|---|---|
| L0 | Observe/explain | `get_state`, `watch_feeds`, `run_scenario`, `compare_runs`, `explain_decision`, `incident_report`, `answer_citizen` |
| L1 (default) | Recommend | `raise_state`, `propose_dispatch`, `propose_shedding` |
| L2 | Act within a pre-approved playbook, with a veto window | `assign_hubs`, `draft_alert` |
| L3 | Never | *(no tool -- there is nothing to call)* |

`AgentRuntime.autonomy_ceiling` (default `"L1"`, env `LUMEN_AGENT_AUTONOMY_CEILING` for the API
process -- same env-configurable-knob pattern as `LUMEN_MAX_CONCURRENT_RUNS`/`LUMEN_RUN_TTL_MIN`)
is the operator's dial: a tool call above the ceiling is refused by `invoke_tool` before the handler
ever runs, same as a call to a tool name that doesn't exist at all (both are logged as
`tool_refused`) -- confirmed live: at the `"L1"` default, a real `draft_alert` call correctly comes
back "exceeded the current autonomy ceiling"; raising it to `"L2"` lets the same call through.
`routes_agent._resolve_autonomy_ceiling` validates the env value at import time: an unrecognised
string falls back to `"L1"`, and any attempt to set it above `"L2"` (there is no L3 tool to raise a
ceiling *to*) clamps to `"L2"`, both logged as a warning rather than passed through unchecked
(docs/briefs/S6-agent-fixes.md #8). Nothing in this package ever mutates a
running simulation or sends anything -- every "acting" tool produces a `ProposalCard` an operator
must explicitly decide on via `POST /runs/{id}/agent/proposals`, or, for an L2 card, that
`VetoScheduler` auto-applies once its veto window elapses with no rejection (see "Automatic
per-tick watcher and the veto window" below) -- either way through the exact same `decide_proposal`
call and `proposal_approved` audit entry, never a second "apply" path. "Operator actions don't
re-simulate" (docs/API.md's "Known limitations") still applies just as much to an approved proposal,
auto-applied or not: nothing here ever mutates the run it's about.

## Budget guardrail

`LUMEN_AGENT_BUDGET_USD` (default `6.0`) minus a `demo_reserve_usd` (default `2.0`) is the *usable*
budget for anything before the final demo. The cap **fails closed and reserves before it spends**
(docs/briefs/S6-agent-fixes.md #2): before every real `provider.chat()` call, `AgentRuntime._chat`
estimates the call's cost from `len(json)/4` input tokens plus a conservative
`MAX_OUTPUT_TOKENS_ESTIMATE` and calls `BudgetTracker.try_reserve(estimate)` -- which, under a
`threading.Lock`, only sets the reservation aside and returns `True` if `spent + reserved + estimate`
still fits the usable cap. FastAPI's sync route handlers run in a threadpool (real OS threads sharing
one `AgentRuntime`), so this lock is what stops concurrent requests from all reading "room under the
cap" before any of them writes back -- a plain post-hoc `spent_usd += cost` (the pre-fix-round
version) let exactly that race through. A refused reservation, or a live provider that raises
`ProviderUnavailable` (no `OPENAI_API_KEY` -- see below), sends the call straight to fallback:

1. Looks up the response cache (this process's own history, keyed by `scenario_state_hash`), then
2. The on-disk transcript cache (`sim/data/agent_cache/<scenario_id>.json`, generated once against
   the real provider -- see below), then
3. Falls back to a plain "budget cap reached, no offline transcript for this state" answer.

A successful call's reservation is released and the real cost booked via `BudgetTracker.reconcile`
(also lock-guarded) immediately after the call returns -- or after it raises, reconciling to `0.0`
spent so a failed call never eats into the budget it reserved. Every fallback is logged as a
`budget_fallback` audit entry. `MockProvider` calls default to `0.0` cost so pytest can never trip
this on its own; a test that wants to exercise the cap constructs a scripted response with an
explicit `cost_usd`. See `sim/tests/test_agent_cache.py` for `BudgetTracker`'s own atomicity proof
(20 racing threads, exactly `floor(cap / reservation)` may succeed) and
`test_agent_runtime.py::test_concurrent_converse_calls_against_an_exhausted_budget_never_touch_the_
provider` for the same guarantee through the full `AgentRuntime.converse` path.

No `OPENAI_API_KEY` in the process at all is handled the same way, not as a separate code path:
`OfflineProvider` (what `routes_agent._default_provider` falls back to instead of an empty-script
`MockProvider`) raises `ProviderUnavailable` on every `chat()` call, which `_chat` catches and routes
straight to the fallback above -- so a demo box with no key at all serves entirely from the
transcript cache and answers clearly when a state isn't cached, instead of a bare `AssertionError`
surfacing as a 500 (docs/briefs/S6-agent-fixes.md #10).

## Offline transcript cache

`sim/data/agent_cache/<scenario_id>.json`: `{state_hash: {"turn": {...}, "model": "..."}}`.
Regenerated 2026-09-15 (after the budget fix round below landed -- generating it earlier would have
baked in the pre-fix cache-key scheme) by `sim/scripts/generate_agent_cache.py` for all four stage
scenarios (docs/PLAN.md section 3: `tallinn_coldsnap`, `lviv_strike`, `valencia_blackout`,
`cyber_scada`) against the real provider (`LUMEN_MODEL_FAST` / Luna throughout) -- one full
watcher-and-proposal pass, one `draft_alert` call covering all five languages (ET/RU/UK/ES/EN) in one
shot, and two grounded citizen answers per scenario (37 cached entries across the 4 scenarios).
**Total real spend: $0.0164** against the $2 cap (printed running total after every call, final total
at the end) -- see the script's docstring to regenerate it. `TranscriptCache.get(scenario_id, key)`
is consulted automatically by the budget fallback above.

Each cache key is now `(scenario, tick, risk_state, intent, step_index, message)` -- every *step* of
a `converse()` call gets its own entry, not one entry per call overwritten on every step
(docs/briefs/S6-agent-fixes.md #4), and `message` folds in the actual text that step is reacting to
(step 0's own user prompt, or a later step's tool-result content) so two different citizen
questions, or two different cells, never collide on one answer (#5). A fallback replay can therefore
hit *any* step of a cached turn, including the tool-calling ones, not only the final plain-text
answer. `generate_agent_cache.py` no longer recomputes this key by hand (it did, in the earlier,
single-key-per-call scheme) -- it snapshots `ResponseCache.items()` before and after each call and
harvests whatever new keys appeared, so the script stays correct regardless of `_chat`'s internal
key shape.

## Tests

`sim/tests/test_agent_llm.py`, `test_agent_autonomy.py`, `test_agent_tools.py`,
`test_agent_cache.py`, `test_agent_runtime.py`, `test_auto_watch.py`, `test_veto_scheduler.py`,
`test_api_agent.py` -- every one of them uses `MockProvider`; none touches the network
(`OpenAIProvider` is only ever constructed in a test that expects it to fail fast with no key, to
prove the guarded-import/no-key path, never to make a real call). Covers: a real
`tallinn_coldsnap` run reaching Warning at tick 16 → watcher raises it with a rationale → a proposal
is produced → approved; an alert drafted in Ukrainian and Estonian lands `pending_veto` (L2); an
already-exhausted budget refusing before the provider is ever called, a reservation alone (before
any spend at all) refusing the same way, `reconcile` booking the real cost and releasing the
reservation on a successful call, and 8 concurrent threads against an exhausted budget all refused
with zero spend beyond what was already recorded; `BudgetTracker.try_reserve`'s own thread-race
atomicity proof; `scenario_state_hash` distinguishing different messages at the same state; an
L3-shaped tool call (`operate_breaker`) refused before ever reaching a handler, a tool above the
runtime's autonomy ceiling refused the same way, and invalid/malformed tool arguments refused as
`tool_refused` rather than raising; a citizen question refused as ungrounded when it isn't about
power/shelter status, and grounded when it is, with `grounded` read off the tool's own structured
result rather than pattern-matched from serialised JSON; the canned no-key playbook's risk-floor
gating (`test_auto_watch.py`, including the regression test that it never triggers
`propose_dispatch`'s companion-run side effect for a non-`lumen_milp` run); and the veto scheduler
auto-applying an expired card through `decide_proposal`, leaving an in-window card alone, and never
overwriting a human decision that lands in the gap (`test_veto_scheduler.py`).

## Fix round (S6, Opus review)

An independent review of this package (`docs/briefs/S6-agent-fixes.md`) found two critical budget
bugs and seven further correctness bugs, all now fixed and tested:

| # | Bug | Fix |
|---|---|---|
| 1 (critical) | `price_usd` returned `0.0` for an unrecognised model id, and the real API returns a resolved snapshot id that never matched `MODEL_PRICING`'s bare aliases -- every real call booked at $0, cap never trips. | Exact-match then longest-prefix-match against `MODEL_PRICING`; anything unmatched charges `UNKNOWN_MODEL_RATE` ($10/$30), never `0.0`. |
| 2 (critical) | Cap checked post hoc; `spent_usd += cost` a non-atomic read-modify-write; FastAPI's threadpool lets concurrent requests all pass the check before any of them records spend. | `BudgetTracker.try_reserve`/`reconcile`, both under one `threading.Lock` -- reserve an estimate before the call, refuse if it wouldn't fit, reconcile to the real cost after. |
| 3 (high) | `grounded` was derived by substring-matching `"false"` in the serialised tool result -- a grounded answer about a *dark* cell serialises `"energised": false` and flipped it. | `AuditEntry.grounded` is set from the tool's own structured `result["grounded"]`; the route reads that field, never the JSON text. |
| 4 (high) | Every step of a multi-step turn overwrote the same cache key; a fallback replay of the first step returned the final text with no tool calls made. | Cache key includes `step_index`, so every step of a turn gets its own entry. |
| 5 (high) | Cache key ignored the user message; two citizens in different cells shared one cached answer. | Cache key folds in the message text the step is reacting to. |
| 6 (high) | Model-supplied tool arguments were splatted into handlers unvalidated; a `KeyError`/`TypeError` escaped `invoke_tool` as an unhandled 500. | A Pydantic `_StrictArgs` model per tool, validated inside `invoke_tool` before the handler runs; a catch-all `except Exception` audits and refuses instead of raising. Applies identically to a tool call replayed from the transcript cache. |
| 7 (high) | `/agent/alerts/draft` returned `list_proposals(run_id)[-1]` for `draft_alert` -- possibly a stale card from an earlier call, or another caller's. | The route snapshots proposal ids (and, for `/agent/citizen`, audit entries) before calling `converse`, and only returns what's new after. |
| 8 (medium) | `LUMEN_AGENT_AUTONOMY_CEILING` passed through unvalidated. | Validated at import; an unrecognised value falls back to `"L1"`, anything above `"L2"` clamps to `"L2"`. |
| 9 (medium) | Pause was only checked in `converse`; `watcher.poll()`'s direct `invoke_tool` call for `get_state` bypassed it. | Pause is checked inside `invoke_tool` itself -- the one choke point every caller goes through. |
| 10 (medium) | No key → an empty-script `MockProvider()` → a bare `AssertionError` surfacing as a 500. | `OfflineProvider` raises `ProviderUnavailable` on every call, routed through the same cache-fallback path as a tripped budget. |
| 11 (medium) | `islands.py`'s district split used `cell_district_id[cell_id]` (raises) for dark cells but `.get(t)` (tolerant) for transit cells. | Both now use `.get(cell_id, cell_id)` -- a cell missing from the map reports as its own singleton district instead of crashing the tick. |
| 12 (medium) | After the district split, a slice with no *local* transit cell could misreport a local genset or "unformed" even when the parent island reaches the live grid through a *neighbouring* district's transit cell. | `DistrictIsland.reach_transit` carries the parent island's full transit set through the split; `_island_rows` falls back to it before ever considering a local source, and `IslandRecord.anchor_district_id` names whichever district the real anchor sits in. See docs/ENGINE.md's anchor rule. |

## Bugs the live curl smoke test caught that MockProvider-only tests could not

- **`draft_alert`'s `texts` argument was a `{lang: text}` dict.** The Responses API's `strict`
  structured-output mode rejects an open-ended (`additionalProperties`-typed) object schema outright
  -- confirmed against the real API (`openai.BadRequestError: Invalid schema for function
  'draft_alert' ...`), not something `MockProvider`, which never validates a schema, could ever
  catch. Fixed to `texts: [{"language": ..., "text": ...}, ...]`, a strict-mode-legal array of
  fixed-shape objects.
- **The alert/citizen prompts never told the model which `run_id` to use.** A real model correctly
  asked for it in plain text instead of calling the tool; `MockProvider`'s scripted tool calls never
  exercised prompt wording at all. Fixed by putting `run_id` in the prompt text in
  `api/routes_agent.py`.

Both are now covered by nothing *except* this manual smoke test -- `MockProvider` structurally
cannot catch either class of bug (it never validates a JSON schema and never reads prompt text to
decide what to do), which is exactly why the DoD calls for a real `make api` + curl pass in addition
to the (still fully green, network-free) pytest suite. The fix-round smoke test (port 8011, real key)
additionally confirmed live: pricing on a resolved snapshot id (bug #1), a paused run refusing a real
`answer_citizen` call outright (bug #9), `grounded` reading correctly off a real dark-cell answer
(bug #3), and two successive `draft_alert` calls each returning their own new card rather than the
first one back (bug #7).

## Automatic per-tick watcher and the veto window (S6 addendum)

Two gaps the web worker found against a real run: nothing ever called the watcher (proposals/audit
stayed empty for a run's whole lifetime unless a caller drove `converse`/`poll` by hand), and an L2
`pending_veto` card sat forever if nobody decided it.

- **`AutoWatcher`** is registered with `RunManager.add_tick_hook` at import time
  (`routes_agent.py`), so every tick any run completes calls `AutoWatcher.on_tick` -- which peeks at
  the run's risk state (a free, local `get_state` call) and only does real work on an actual
  transition, matching "runs on state change only". With a real `OPENAI_API_KEY` configured, it
  drives `watcher.poll` exactly as before, through the runtime's own provider. **With no key**, it
  instead builds a deterministic canned script (`auto_watch._canned_watcher_script`) and passes it
  as `poll`'s new `provider=` override (also threaded through `AgentRuntime.converse`/`_chat`, which
  fall back to `self.provider` when it's `None`) -- so an unattended demo box still gets real
  proposal cards for a real escalation, since the transcript cache only covers the four stage
  scenarios' own hazard timing, not every tick any live demo run might escalate at. The script
  always calls `watch_feeds` then `raise_state`; from Warning upward it adds `propose_dispatch`
  (L1); from Readiness upward it adds the pre-charge/alert playbook, `assign_hubs` then
  `draft_alert` (L2, `pending_veto`). Every tool call this script names still runs for real through
  `invoke_tool` -- only the "which tool, with what arguments" step is canned; the resulting cards
  carry the run's own real MILP plan and dark cells.
- **`VetoScheduler`** is a daemon thread (started/stopped by `app.py`'s `lifespan`) that polls once
  a second for any `pending_veto` card whose `veto_deadline` has passed and re-checks it is still
  undecided (never overwrites a human decision that lands in the gap) before auto-applying it --
  through `AgentRuntime.decide_proposal("approved", ...)`, the exact same method and
  `proposal_approved` audit entry a manual approval produces, not a second "apply" path.
  `LUMEN_VETO_SECONDS` (default `600`) sets the window; `ProposalCard.veto_deadline` (an ISO
  timestamp, set only on an L2 card, by `invoke_tool` at creation time) is what the console reads to
  render a countdown.
- **`ProposalCard.kpi_deltas`** changed shape from an opaque `{metric: value}` map to
  `list[{"label", "before", "after", "unit"}]` so the console can render a KPI-impact table
  directly. Only `propose_dispatch` populates it today (`before` is the previous computed tick's own
  essential-served/-shed totals, `after` the proposed tick's -- a cheap baseline, not a re-solved
  counterfactual); every other tool's card keeps the field's default empty list.
- **Endpoint shapes are unchanged**: `POST /runs/{id}/agent/proposals` still takes `{"proposal_id",
  "decision", "note"}` in the body against the collection URL (an auto-applied card is
  indistinguishable over the wire from a human's `"approved"` decision, by design), and
  `POST /runs/{id}/agent/pause` still takes `?resume=bool`. Only `ProposalCard`'s own body grew
  `kpi_deltas`'s new shape and the additive `veto_deadline` field.

## Known limitations / skipped (see the S6 reply to "Lumen supervisor fable" for the full picture)

- **`propose_dispatch` surfaces the MILP's already-computed plan for the run's latest tick rather
  than re-invoking the solver.** If the run wasn't created with `lumen_milp`, it starts a companion
  run instead of hand-rolling a fresh `SimState`/`ForecastWindow` outside `Stepper` -- see the
  function's docstring in `tools.py`.
- **The veto scheduler polls once a second and only checks proposals already in memory.** Fine for
  this package's "one process, one demo" scope (matches `api.runs.RunManager`'s own documented
  scope limit) -- there is no persistence to recover an expired-but-unapplied deadline across a
  process restart, since there is no persistence for anything else here either.
