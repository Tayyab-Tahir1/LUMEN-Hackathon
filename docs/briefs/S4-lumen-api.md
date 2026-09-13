# S4 brief — worker `lumen-s4-api` (Sonnet) — risk engine, KPIs, case library, pandapower validation, FastAPI

Read first: docs/PLAN.md §5, §6.3, §6.4, §6.8, §6.9, §7; docs/ENGINE.md; docs/MODEL.md; docs/PROGRESS.md (S3 entry).
Rules: PY = /Volumes/PortableSSD/miniconda3/envs/lumen/bin/python; fastapi, uvicorn, websockets, httpx,
pandapower, pandas, pyarrow are installed; no installs; sim/ + docs/API.md only; tests first; no network in tests
(Elering/Open-Meteo fetchers are exercised once manually to build snapshots); modules < 400 lines; do not commit.

## Deliverables
1. `lumen_sim/risk/` — precursor signals + state machine + readiness actions.
   - `signals.py`: dataclasses for each signal family in PLAN §6.3 (grid: frequency, balance, reserve margin, import
     capacity; weather: cold snap, storm/ice, heatwave, low wind+solar; security: cyber indicators, air-raid/drone;
     supply: fuel/gas; asset: ageing-cable failure probability; space weather Kp). Each has value, threshold(s),
     lead time, source, and `severity()`.
   - `state_machine.py`: Normal → Watch → Warning → Readiness → Emergency → Restoration with explicit transition
     rules (which signals, thresholds, hysteresis) and a transition log (tick, from, to, triggering signals).
   - `actions.py`: readiness actions per state (pre-charge EV fleet to 90 %, confirm genset fuel, pre-assign
     shelters, pre-warn segments, pre-position gensets/EVs at T0-D nodes, pre-compute shedding schedule, active
     prevention: defer EV charging / pre-heat when reserve margin tightens). Actions are data (id, label, target,
     autonomy level L0–L3 per PLAN §6.10) so the agent/UI can present them; the engine applies approved ones.
   - Integrate into the scenario timeline: hazard events carry precursor signals with lead time so the state machine
     escalates before the blackout; degraded mode triggers on the cyber signal.
2. `lumen_sim/kpi/` — survival hours per tier (essential), unserved kWh essential/comfort, people-hours sheltered
   (from shelter activation × capacity), resilience score per district (0–100, documented formula), EV-owner
   earnings (crisis tariff × kWh discharged), € vs diesel-only baseline (fuel cost + unserved value of lost load per
   tier, documented VoLL values), CO₂ avoided. Computed from a run's tick log.
3. `lumen_sim/scenarios/library.py` — historical case library (PLAN §6.4): presets with numbers for Valencia
   2025, Estlink 2 2024, Ukraine 2015/2016 cyber, Lviv strike campaign, Texas Uri 2021, Baltic desync 2025, Estonia
   storms 2006/2023, Tallinn 1966-cable failure; each = scenario params + "as happened" narrative fields + which
   current-practice baseline applies. Presets cyber_scada, estlink_import_cap, storm_multiday, aging_cable,
   chp_loss, valencia_blackout added to scenarios (Tallinn twin for now; city presets for Lviv/Valencia geography
   come in S8).
4. `lumen_sim/powerflow/` — pandapower synthetic MV/LV feeder per district (one MV ring per district, LV buses per
   cell, line lengths from centroid distances, standard line types), `validate_dispatch(run, tick)` runs a power
   flow with the dispatched injections and returns bus voltages (p.u.) and line loadings (%); flags violations
   (< 0.9 / > 1.1 p.u., > 100 %). Cached results per tick for the API. Tests on a 3-bus toy.
5. `lumen_sim/data/{elering,weather}.py` — Elering dashboard API client (frequency, production, consumption,
   balance, NPS price) and Open-Meteo multi-point client (12×12 grid over the city bbox, 72 h hourly: temp, wind,
   irradiance, precip, snow); both write snapshots under `sim/data/live/` and load from snapshot by default; a
   `live=True` flag refetches. Run each once manually to create the committed snapshots.
6. `lumen_sim/api/` — FastAPI app:
   - REST: GET /cities, /cities/{id} (twin GeoJSON: districts, cells, sites, edges), /scenarios (list + library),
     POST /runs (scenario + controller → run id, runs in a background task with the Stepper), GET /runs/{id}
     (status + KPIs), GET /runs/{id}/ticks/{t} (state: cell energisation, islands, served/shed by tier, DER states,
     setpoints, risk state, actions proposed/approved), GET /runs/{id}/powerflow/{t}, GET /weather/{city},
     GET /grid/live, POST /runs/{id}/actions (approve/reject/override an action), POST /runs/{id}/cells/{cell}/shed|restore,
     POST /alerts (segment, text, channel), GET /consumers/{persona}/... (synthetic persona data for the PWA:
     consumption peak/off-peak vs price, EV sessions, export earnings, PV, CO₂, outage group, share ring).
   - WebSocket /runs/{id}/stream: tick stream with playback control (play/pause/speed/seek).
   - Pydantic schemas in `api/schemas.py`; OpenAPI served at /openapi.json (web generates TS types from it in S5).
   - CORS for localhost:3000 and the Vercel origin (env var). Rate limit on POST endpoints (simple in-memory).
   - `make api` target in the root Makefile (`uvicorn lumen_sim.api.app:app --reload`).
7. `docs/API.md` — endpoint table, schemas summary, playback protocol, how snapshots vs live work.

## Tests first
- State machine: transitions with hysteresis; cyber signal → degraded mode; readiness actions emitted at the
  right states with correct autonomy levels.
- KPIs: hand-computed on a 2-tick toy run; resilience score bounds.
- Library presets load and run 4 ticks each under a baseline and the MILP controller without error.
- Powerflow toy: 3-bus feeder, known voltages within tolerance; violation flagged when line overloaded.
- API: TestClient — every endpoint returns 200 with schema-valid bodies on the Tallinn twin; run lifecycle
  (create → poll → ticks → KPIs); websocket delivers ticks and honours pause/seek; consumer persona endpoints.
- Clients: parse recorded fixture responses (no network).

## DoD
`cd sim && PY -m pytest -q` · `cd sim && PY -m ruff check .` · `make api` then `curl` the run lifecycle for
tallinn_coldsnap with MilpController and paste the KPI JSON; websocket smoke via a small script.

## Addendum after S3 (read before starting)
- Per-tick data comes from `Stepper.run(on_tick=...)` / `collect_ticks` → `engine/records.py::TickRecord` (pydantic);
  run totals from `ScenarioResult.to_dict()`; MILP plan rows from `OptimSolution.to_records()`. Do not re-derive.
- `Actions.islanding_mode` (site_local | coordinated) and `planned_vs_applied` must be exposed per tick.
- Survival KPIs: report BOTH strict and tolerant rules (already in stepper); API returns both.
- Capacity-gap line (essential T0D+T0+T1 vs DER kW at worst hour, with lever breakdown from MODEL.md §10a) is a
  first-class KPI endpoint — it is a pitch slide.
- `run_compare` is the reference for the comparison endpoint: POST /compare (scenario → all controllers).
