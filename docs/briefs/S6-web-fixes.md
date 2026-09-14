# S6 web fix round — worker `lumen-s6-web`

Supervisor verification: lint, tsc, 141 tests, build, 5 e2e green; 21 screenshots reviewed. Review (Sonnet) found
2 HIGH + 2 MEDIUM; the supervisor's screenshot pass adds 5 parity/number items. Fix all; tests for 1–4.

## High
1. `components/console/Inspector.tsx:70-77` — shed/restore writes "Operator shed X" to the operator log before the
   POST succeeds and has no onError. Log only in onSuccess; show the error inline in the Actions tab.
2. `components/console/agent/ProposalStack.tsx:32-39` — a proposal is dismissed client-side regardless of whether
   the decision POST succeeds; a failed call hides a live proposal. Dismiss only in onSuccess; onError keeps the
   card and shows the error.

## Medium
3. `components/console/alerts/AlertsPublisher.tsx:143-158` — publish has no onError; add `publishError` state.
4. `components/map/MapPanel.tsx:130-151` — the weather IDW raster (96×96) is rebuilt every tick because it lives
   in the tick-keyed layers memo. Memoise it on `[city, weather, weatherHourIndex]` only.

## Parity and numbers (from the screenshots)
5. Proposal card (agent-proposal-card.png): the "Agent · L1" chip overlaps the title; raw field keys are shown
   ("unserved essential kwh", "cost delta eur"). Lay the card out per docs/design/png/proposal-card.png (why-now,
   three KPI tiles, setpoint table, evidence, autonomy note, buttons) as a right-hand sheet 480 px wide inside the
   map panel, not a floating box. The agent worker is changing `kpi_deltas` to a list of {label, before, after,
   unit} and adding `veto_deadline` (ISO); render the countdown from that field and drop the decorative 45 s.
6. Cell telemetry (drawer-telemetry.png): "0.4 kV (0.988 p.u.)" and "19556 A" are wrong for a cell. A cell hangs
   off the 20 kV MV feeder: voltage = 20 kV × p.u. shown as "19.8 kV (−1.2 %)", current = P / (√3 × 20 kV × PF)
   (≈ 90 A for 3 MW). Use 0.4 kV only for a site drawer. No "p.u." anywhere in the UI (design rule).
7. Dispatch tab (bottom-dispatch.png): "-0 kW"/"+0 kW" rows come first. Format zero as "0 kW", sort by |applied|
   descending, group by island with a per-island total row (planned, applied, Δ).
8. Weather: capture bottom-weather.png with the Weather layer on so the raster and legend are visible.
9. Islands chip and table already show 9; keep. Replay page: add the two KPI columns (strict survival per tier,
   unserved MWh) side by side with the delta, per PLAN §8 "replay compare"; charts can stay simple.

## After the agent worker's round lands (I will message you)
10. Regenerate types (`npm run gen:api`), swap the remaining mocks; the watcher will produce real proposals on
    risk-state change, so re-record the "approve a proposal" e2e against the live API and re-shoot
    agent-proposal-card.png and bottom-agent-audit.png without route mocks.

## DoD
As before; screenshots re-captured for 5–8. Reply to "Lumen supervisor fable".
