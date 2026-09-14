# S6 brief — worker `lumen-s6-agent` (Sonnet) — Lumen Agent + island formation review

Read first: docs/PLAN.md §6.10 (agent), §6.3, §6.5; docs/API.md; docs/PROGRESS.md (S4, S5 entries incl. the
island finding); sim/lumen_sim/api/, engine/islands.py, risk/, optim/. Rules: PY =
/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python; `openai` is installed? — check `PY -c "import openai"`;
if not, STOP and tell the supervisor (no installs without approval). sim/ + docs/API.md + docs/AGENT.md only;
tests first; pytest never touches the network (mock provider); no commits; the OpenAI key comes only from
`OPENAI_API_KEY` in the environment / a git-ignored `.env` — never written to any file in the repo, never printed.

## 0. Island formation review (first, small)
At tick 32 of tallinn_coldsnap under lumen_milp the run reports 2 islands, one spanning 116/119 cells through
transit cells. Determine whether that is the intended semantics of `transit_cell_ids` (grid-connected pass-through)
or a bug in island formation/reporting, and make islands mean what the console shows: a set of cells energised by a
grid-forming asset. If the whole city is one electrical island because feeders are undamaged, report islands per
grid-forming asset (anchor) with the cells it actually serves, so the console shows ~5–10 compact islands like the
design. Document the rule in docs/ENGINE.md; keep the 502 tests green (update the ones that encode the old rule).

## 1. Lumen Agent (`sim/lumen_sim/agent/`)
- `llm.py`: provider adapter with one tool-calling chat interface; `OpenAIProvider` (Responses API, function
  calling, strict structured outputs) and `MockProvider` (deterministic, used by tests and when no key). Model ids
  from env with defaults `LUMEN_MODEL_FAST` / `LUMEN_MODEL_STRONG` — verify the current ids against the official
  model list at build time and record them in docs/AGENT.md; never hardcode prices.
- Guardrails in the adapter: hard spend cap (env `LUMEN_AGENT_BUDGET_USD`, default 6.0; demo reserve 2.0) →
  falls back to the response cache; per-call token + € logging into the audit log; cache keyed by
  scenario-state hash; watcher runs on state change only.
- Tools (safe, read-mostly): get_state, watch_feeds, raise_state(with rationale), run_scenario, compare_runs,
  propose_dispatch (calls the MILP), propose_shedding, assign_hubs, draft_alert(segment, languages ET/RU/UK/ES/EN),
  explain_decision, incident_report, answer_citizen (grounded only in Lumen state).
- Autonomy: L0 observe · L1 recommend (default) · L2 act within pre-approved playbooks with veto window (pre-charge
  fleet, prepared alerts, hub assignment) · L3 never (breakers, T0/T0-D changes). Hard constraints stay in the MILP
  and rule engine; the agent cannot call breaker operations at all.
- Proposal cards: {proposal_id, tick, autonomy, title, why_now, kpi_deltas, setpoints[], evidence[], status}.
- Audit log of every proposal / approval / rejection / tool call with tokens and cost.
- Endpoints (see the web brief's interface list): GET/POST /runs/{id}/agent/proposals, GET /runs/{id}/agent/audit,
  POST /runs/{id}/agent/pause, POST /agent/alerts/draft, POST /agent/citizen.
- Offline fallback: cached transcripts for the four stage scenarios under sim/data/agent_cache/ generated once
  with the real provider (≤ $2 total; print the running total), replayed when offline.

## Tests
Mock provider end-to-end: cold-snap run → watcher raises Warning with rationale → proposal produced → approve →
alert drafted in UK and ET; budget cap trips → cache used; L3 tool call refused; citizen answer grounded (refuses
off-state questions).

## DoD
`cd sim && PY -m pytest -q` (all green) · `PY -m ruff check .` · `make api` and curl the agent lifecycle on a
tallinn_coldsnap run; paste outputs and the spend total. docs/AGENT.md written. Reply to "Lumen supervisor fable".
