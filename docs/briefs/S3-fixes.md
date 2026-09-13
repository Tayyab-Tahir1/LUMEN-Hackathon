# S3 fix list — worker `lumen-s3-opt` (Opus review 2026-09-13; do after the follow-up message items 1–5)

Rules unchanged. Order H → M → S4 prerequisites → tests. Each item: failing test first.

## HIGH
H1. Infeasibility when the storage ceiling falls faster than discharge can follow (model.py:152-170): reproduced with
    usable_kwh=(100,90,80,70), p_dis=1 kW → "Infeasible", which silently drops the whole tick to the heuristic.
    Fix: upBound = max(reserve, usable[t], energy_kwh_0) or a penalised overflow slack on the ceiling. Test it.
H2. Grid import can never fund charging (model.py:210-221): per-cell import bound = min(cap, load) excludes
    p_charge, so pre-charging is structurally impossible (zero demand + 50 kW charger → import 0). Fix: bound by
    cap (or load + Σ p_charge when cap is None). Add toy test: cheap grid + coming blackout → fleet pre-charges.
H3. Cold derate convention mismatch: model extractable = e − cap·reserve (no cold), engine available =
    (e − cap·reserve)·cold → MILP over-states EV energy by 1/cold (1800 vs 1476 kWh at −15 °C). Pick ONE
    convention (apply cold to usable ceiling AND to extractable identically in der_dynamics and aggregation),
    document in MODEL.md, and add a test comparing model extractable vs engine available on the same cluster.
H4. Critical-load override drifts from the plan (controller.py:268-332): storage floor uses only the power bound,
    not energy above reserve → cap by energy_kwh_0 − reserve; stop mutating `floors` in place (return residuals);
    record `planned_vs_applied` per asset in the actions so S4 can show it.
H5. Warm start keyed by positional index (model.py:148,186,202,231) → if an asset drops out, values map onto the
    wrong asset. Key variable names by sanitised asset id. Document the lag-1 (unshifted) warm start or shift it
    by one tick; add a rolling test where the asset set changes between ticks.

## MEDIUM
M1. Balance-constraint build is O(cells×ticks×edges) (model.py:236-255) — pre-group edges by endpoint once; target
    build time < 0.15 s at H=24 h. Report before/after.
M2. warm_start dict materialised even when disabled (model.py:353) → gate on the flag.
M3. departure_min_kwh never populated (aggregation.py:121-133) → derive from the availability curve's rising edge
    (min SoC 0.5 at the hour availability rises by > 0.2), or mark as hook-only in MODEL.md §10.
M4. V2G share applied to power but not energy (aggregation.py:110,125-126) → exportable energy must be the V2G
    subset's: capacity × v2g_share; test both power and energy sides.
M5. Fuel rationed only inside the horizon (model.py:195) → add a terminal fuel-value term (small positive value per
    kWh left) or a per-window fuel budget = remaining × H/remaining_outage_hours when a restoration forecast
    exists; note in MODEL.md §10.
M6. Island min-cost flow: give supply arcs tiny costs (diesel > storage > local-before-transit) so the choice of
    producing asset is stable across ticks (islands.py:163-181).
M7. Log when opening SoC is clamped up to reserve (model.py:160-164).

## S4 prerequisites (do these; the API session depends on them)
P1. Stepper tick sink: `Stepper.run(..., on_tick: Callable[[TickRecord], None] | None)` where TickRecord carries
    tick, energised cells, damaged edges, islands, served/shed essential+comfort by cell×tier, DER states (SoC,
    fuel, availability), applied setpoints per asset, genset on/level, risk placeholders, planned_vs_applied.
    Provide `collect_ticks(run) -> list[TickRecord]` and make TickRecord a pydantic model (JSON-serialisable).
P2. `OptimSolution.to_records()` → flat rows {cell_id, tier, tick, kw}; no tuple keys in anything that reaches the API.
P3. Per-asset totals retained in ScenarioResult: kWh produced/discharged and fuel used per asset id (from
    produced_by_asset), plus per-fleet aggregates as today.
P4. Wire ChargerFleet: cluster setpoints → per-charger setpoints each tick (FAULTED skipped), retained in the
    TickRecord so S4 can expose per-charger commands.

## Tests
- ruff is currently NOT clean (I001 in test_import_cap.py, test_kpi.py, test_stepper_der.py; E501 in
  test_stepper_der.py:236) — fix.
- Benchmark: assert Optimal, print timings; timing asserts only behind LUMEN_BENCH_STRICT=1.
- Toy cases: zero demand + charger under cheap grid (pre-charge), falling ceiling (H1), no DER, all energised,
  capacity-1 edge choosing between small T0 and large T1 (lexicographic check).
- Tighten controller SoC reconciliation tolerance to rel=0.02.
- One end-to-end fallback test with a tiny positive time limit on the full-city problem (exercises
  primal_solution_status).

## DoD
pytest + ruff clean; run_compare with the new survival table, capacity-gap line, and build/solve timings; reply
with outputs and anything not done.
