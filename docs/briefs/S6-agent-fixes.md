# S6 agent fix round — worker `lumen-s6-agent`

Supervisor verification: 545 tests + ruff green. Opus review of the agent found two CRITICAL budget bugs and five
HIGH correctness bugs. Fix in order; tests for each; keep the endpoint shapes unchanged.

## Critical (budget must fail closed)
1. `llm.py:47-52, 152` — pricing returns 0.0 for an unrecognised model id, and `ProviderResult.model` carries the
   resolved snapshot id (e.g. `gpt-5.6-luna-2026-07-30`), so every real call is booked at $0 and the cap never
   trips. Price on the *requested* model id, match by prefix against `MODEL_PRICING`, and for anything unknown
   charge a configured `UNKNOWN_MODEL_RATE` (set it high) — never 0.0. Test: a snapshot id is priced like its alias.
2. `runtime.py:131,150` + `cache.py:55-56` + `routes_agent.py` — the cap is checked post hoc, the spend counter is a
   non-atomic read-modify-write, and the sync route handlers run in a threadpool so concurrent requests all pass.
   Estimate input tokens before the call (len(json)/4 is fine), reserve `estimate × (input + max_output) price`
   under a `threading.Lock`, refuse when `spent + reserved > usable cap`, reconcile with actual usage after. Replace
   the test that currently accepts $5.00 spent against a $4.00 cap with one that proves the pre-call refusal, and
   add a concurrency test (threads) showing no overspend.

## High
3. `routes_agent.py:148` — `grounded` is derived by substring-matching "false" in the serialised tool result, so
   every answer about a dark cell reports grounded=false. Parse the structured result; store it on `AuditEntry`.
4. `runtime.py:157` — every step of a turn overwrites the same cache key; on fallback the first step returns the
   final text and tools never run. Key on `(state_hash, step_index)` or cache the whole transcript per turn.
5. `cache.py:35-39` — cache key ignores the user message; two citizens in different cells share an answer. Include a
   hash of the message (and persona/cell).
6. `runtime.py:185`, `tools.py:283` — model-supplied arguments are splatted into handlers unvalidated; a
   `KeyError` escapes `invoke_tool` unaudited as a 500. Pydantic model per tool validated inside `invoke_tool`,
   plus a catch-all that audits and refuses. Transcript-cache JSON goes through the same validation.
7. `routes_agent.py:127,132` — `/agent/alerts/draft` returns `drafts[-1]` for the run, i.e. possibly someone else's
   or a stale card. Return the proposal ids created during *this* converse.

## Medium
8. Validate `LUMEN_AGENT_AUTONOMY_CEILING` at import, clamp to L2.
9. Enforce pause at the `invoke_tool` choke point, not only in `converse` (watcher.py:30 bypasses it).
10. No key → `MockProvider()` with an empty script → `AssertionError` 500. Without a key the runtime must serve
    from `TranscriptCache` (the documented offline demo path) and answer clearly when nothing is cached.
11. `islands.py:139` uses `cell_district_id[cell_id]` while `:145` uses `.get()`; make both tolerant.
12. Anchor selection after the district split: a slice grid-tied only through a neighbouring district may now
    report a local genset or "unformed" although it is electrically grid-formed. Decide the rule (report the real
    anchor even if it sits in another district, with `anchor_district_id`), document it, and add a test beyond the
    split count.

## DoD
`cd sim && PY -m pytest -q` · `PY -m ruff check .` · re-run the curl lifecycle on port 8011 and paste; spend total
(cap 2 USD incl. the transcript cache). Reply to "Lumen supervisor fable".
