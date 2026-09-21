# S8 brief — worker `lumen-s8-live` (Opus) — plant port: swap the simulator for a real system

Why (Tayyab, 20 Sep): "it should be easy to replace the simulator with a real system / SCADA and this model
should work." Supervisor's finding: the **controller seam is already clean** — every controller is
`decide(SimState, ForecastWindow) -> Actions` on frozen dataclasses (`engine/state.py`, `engine/baselines.py:19`)
and knows nothing about the simulator; chargers are OCPP-shaped (`data/chargers.py`); degraded mode already
handles stale SCADA cells (`engine/degraded.py`). **What is missing is the other side of the seam**: `Stepper.run`
(`engine/stepper.py:215-300`) is a closed batch loop that builds the state from its own physics and applies the
actions to its own physics. There is no state source / action sink abstraction, no wall-clock runner, no
telemetry ingestion, no point mapping, no command acknowledgement. Build that, without touching the physics.

Read first: docs/PILOT.md, docs/ENGINE.md, docs/API.md, `engine/state.py`, `engine/stepper.py`,
`engine/records.py` (`build_tick_record`, `TickRecord`), `engine/degraded.py`, `data/chargers.py`,
`engine/charger_fleet.py`, `api/runs.py` (RunManager, tick hooks, WS stream), `optim/controller.py`.
Three other workers are live (`lumen-s8-sim` edits existing sim modules + routers, `lumen-s8-web` web/,
`lumen-s8-pilot` citypack/imports/report/deploy). **Your write scope is new files only**: `sim/lumen_sim/plant/`,
`sim/lumen_sim/api/routes_plant.py` (registered by ONE line in `api/app.py`), `sim/scripts/scada_emulator.py`,
`sim/data/templates/point_map.example.yaml`, `sim/tests/test_plant_*.py`, `docs/LIVE.md`. Do not edit
`stepper.py`, `runs.py` or any existing module; if something cannot be reused without an edit, list the exact
lines for me. No commits. No new deps without asking (installed: websockets, pyyaml, httpx, fastapi; NOT
installed: paho-mqtt, asyncua, pymodbus, c104 — design the driver interface, ship HTTP/WebSocket + file
drivers, document the others). Tests first. Port ≠ 8000/3000 for your test server.

## Deliverables
1. **`PlantPort` protocol** (`plant/port.py`): `read_state(now) -> PlantSnapshot` (a `SimState` + per-field
   `quality` {good, stale, missing, substituted} + timestamps), `forecast(now, horizon) -> ForecastWindow`,
   `apply(actions) -> ApplyReport` (per command: sent / acknowledged / rejected / advisory-only, with reason),
   `capabilities()` (which command classes this plant accepts). Command classes: `advisory` (work order /
   operator message — the ONLY class enabled by default), `der_setpoint` (OCPP SetChargingProfile / battery /
   genset dispatch), `switching` (breakers — declared in the type so the refusal is explicit, never implemented:
   PlantPort implementations must reject it; test that).
2. **Point mapping** (`plant/point_map.py` + `point_map.example.yaml`): maps external tags to model fields —
   `{tag, source, target: cell.<id>.energised | cell.<id>.tier.<T>.demand_kw | feeder.<a>-<b>.status |
   ev_cluster.<id>.soc | charger.<id>.status | genset.<id>.fuel_kwh | grid.import_cap_kw | weather.temp_c,
   scale, offset, unit, max_age_s, substitute: last_good | model | fail}`; validated with pydantic, unit
   conversion to SI kW/kWh/°C, clear errors (unknown cell, duplicate target, unit mismatch). CIM / IEC 61850
   naming noted as optional `aliases`.
3. **State estimator** (`plant/estimator.py`): assembles a complete `SimState` from partial telemetry: missing
   demand → the synthetic load model for that cell/tier/hour (the twin is the prior), stale beyond `max_age_s`
   → quality stale and the cell id is added to the degraded controller's `scada_lost_cell_ids`; islands
   recomputed from energised cells + feeder status with the existing `engine/islands.py` functions.
4. **Plants**: `SimulatedPlant` (adapter — if `Stepper` cannot be stepped one tick at a time without an edit,
   implement it by running the stepper in a thread with `on_tick` hand-off and say so; list the refactor I should
   schedule), `ReplayPlant` (a recorded telemetry file CSV/JSONL at native timestamps → zero-integration test
   with a city's historical SCADA export), `GatewayPlant` (live: telemetry pushed to `POST /plant/telemetry`
   or a WebSocket, commands out through sinks: `AdvisorySink` (operator queue, default), `OcppSink` (builds
   SetChargingProfile messages via `data/chargers.py`, posts to a configured CSMS URL; dry-run default),
   `WebhookSink`). Driver interface `TelemetryDriver` with HTTP-push, WebSocket and file implementations;
   stubs + docs for IEC 60870-5-104, OPC UA, Modbus TCP, MQTT (what library, what config, est. effort).
5. **Live runner** (`plant/runner.py`): wall-clock loop (tick = 15 min in production, accelerated factor for
   the demo) — read → estimate → risk engine → `controller.decide` → safety gate → `apply` →
   `build_tick_record` so a live session emits the SAME `TickRecord` stream the console already consumes.
   Modes: `shadow` (compute + log, nothing sent; records "Lumen would have …" vs what the plant did),
   `advisory` (default pilot mode: proposals to the operator queue), `closed_loop_der` (DER setpoints only,
   behind an explicit flag + allow-list of asset ids). Safety gate: rate-of-change limits, per-asset kW bounds
   from the asset rating, reserve SoC floor re-checked against telemetry, watchdog (no fresh telemetry →
   hold last safe / release to local control), every command and ack in the audit log.
6. **API** `routes_plant.py`: `POST /plant/sessions {city, mode, point_map, controller}` → session id that
   behaves like a run id for `GET /runs/{id}` consumers if feasible (otherwise `GET /plant/sessions/{id}` +
   `/ticks` + WS with the same payloads — tell me which and what the web worker must change);
   `POST /plant/telemetry` (batch of `{tag, value, ts, quality?}`, auth by a static token from env
   `LUMEN_PLANT_TOKEN`, size-capped, rate-limited), `GET /plant/sessions/{id}/quality` (per-point freshness),
   `GET /plant/sessions/{id}/commands` (sent / acked / rejected).
7. **SCADA emulator** `sim/scripts/scada_emulator.py`: a separate process that runs the existing simulator and
   streams its state as raw tagged telemetry (with noise, dropouts, a frozen-feed fault) to the gateway over
   HTTP, and accepts OCPP-shaped setpoints back. This is the stage proof: the same console, fed by an external
   "real system" process, Lumen never touching the simulator's internals.
8. **docs/LIVE.md**: architecture diagram (mermaid), the swap procedure for a city engineer (write point map →
   run ReplayPlant on an export → shadow → advisory → DER closed loop), protocol adapter table with effort,
   safety case (no switching path, human approval, watchdog), what is NOT done.

## DoD
`pytest sim/tests -q` green, `ruff check sim`; an end-to-end test: emulator process → gateway → LiveRunner in
advisory mode with `lumen_milp` on `tallinn_coldsnap` for ≥ 8 ticks producing valid `TickRecord`s, with a
telemetry dropout triggering degraded mode for the affected cells; switching commands rejected; KPI parity
check: SimulatedPlant path == batch Stepper path for the same scenario (or the documented reason why not yet).
Reply to "Lumen supervisor fable" with outputs and the list of edits needed in other workers' files.
