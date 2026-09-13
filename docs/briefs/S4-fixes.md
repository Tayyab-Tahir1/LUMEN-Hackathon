# S4 fix list — worker `lumen-s4-api` (supervisor probe + Sonnet review, 2026-09-13)

Same rules as the brief. Order: powerflow (already sent) → H → M → tests. Failing test first for each.

## HIGH
H1. Power flow never converges on lviv_strike (every tick, even fully energised) — see the message already sent:
    root cause, robust slack/ext_grid per district, isolated buses out of service, line ratings scaled to district
    peak, test on all 8 presets × 2 controllers at an energised tick and the first dark tick.
H2. Risk engine is never connected to real runs (api/runs.py build_stepper never passes risk_signals_by_tick; no
    scenario builds precursor signals). Fix: every scenario preset (base + library) declares its precursor
    signals with lead times via ramp_precursor (cold snap: weather cold-snap 24 h ahead + grid reserve margin;
    lviv_strike: air-raid/drone 1 h ahead; cyber_scada: cyber indicators 2 h ahead → degraded mode;
    estlink: import-capacity drop; storm: storm/ice forecast; aging_cable: asset failure probability; chp_loss:
    fuel/gas supply; valencia: grid oscillation/voltage signals). build_stepper wires them; TickRecord.risk is
    populated in real runs; readiness actions are emitted at the right states and exposed on the tick and via
    GET /runs/{id}/actions; degraded mode switches the controller for cyber_scada. Test through the API: a
    coldsnap run reaches Warning before the blackout tick and Emergency at it; cyber_scada shows
    degraded_mode=true and site_local islanding for the affected ticks.
H3. Shared pandapower network mutated across request threads (api/powerflow_glue.py, powerflow/validate.py):
    lock per network around clear/build/runpp, and make PowerflowCache.get_or_compute atomic per (run_id, tick).
    Test: 8 concurrent requests for different ticks return identical results to sequential.

## MEDIUM
M1. Run registry: cap concurrent background runs (semaphore, e.g. 2), keep at most N=20 runs (LRU eviction of
    completed runs), and a DELETE /runs/{id}; document limits in API.md.
M2. GET /cities typed (CitySummary response_model) so openapi-typescript generates proper types; audit all
    routes for operationId + typed responses (S5 generates from this).
M3. Persona→cell assignment uses salted hash() → use sha256 (stable across restarts). Test determinism.
M4. Shelter activation policy: when the risk state reaches Readiness (or Emergency), the run activates the
    shelters in dark cells (resilience-centre flagged sites), so people_hours_sheltered is non-zero; expose
    activated shelters on the tick.
M5. KPI naming: add `diesel_burned_kwh` and `diesel_co2_kg` next to `co2_avoided_kg`; rename the latter's
    semantics in API.md (net vs gross) so the pitch can show both honestly.
M6. Standalone GET /runs/{id}/capacity-gap and GET /scenarios/{id}/capacity-gap (computed from fleet +
    scenario without a full run) — the pitch slide should not wait 3 minutes for a run.
M7. Line-loading lookup O(n²) in validate.py → index by name once.

## Tests
- API integration: risk states over a coldsnap run; degraded mode on cyber_scada; concurrent powerflow;
  DELETE run; capacity-gap endpoints; personas stable across two app instances.
- Negative: powerflow for a tick before the run has computed it → 409/425, not 500.

## Done when
pytest + ruff clean; `make api` and paste: (a) coldsnap run KPIs with risk transitions list, (b) powerflow
converged summary for all 8 presets, (c) cyber_scada tick showing degraded_mode. Update docs/API.md. Do not commit.
