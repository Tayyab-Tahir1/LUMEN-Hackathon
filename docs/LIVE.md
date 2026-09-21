# Lumen live — swapping the simulator for a real system

> Status: S8 (`lumen-s8-live`). This document is both the design note and the runbook a city
> engineer follows. Companion: docs/PILOT.md §2b (why), docs/ENGINE.md (the tick contract),
> docs/API.md (the run/tick payloads the console already consumes).

## 1. The seam, in one page

Lumen's controllers were already portable. Every controller — the three current-practice
baselines and the MILP — is

```python
decide(state: SimState, forecast: ForecastWindow) -> Actions
```

on frozen dataclasses (`engine/state.py`). Nothing in a controller knows where `SimState` came
from or what happens to `Actions` afterwards. What was missing was the **other side of the seam**:
`Stepper.run` produced the state from its own physics and applied the actions to its own physics,
in one closed batch loop. There was no state source, no action sink, no wall clock.

`lumen_sim/plant/` is that other side. One protocol:

```python
class PlantPort(Protocol):
    def capabilities(self) -> PlantCapabilities: ...          # which command classes this plant takes
    def read_state(self, now) -> PlantSnapshot: ...           # SimState + per-field quality + timestamps
    def forecast(self, now, horizon_ticks) -> ForecastWindow: ...
    def apply(self, actions, *, mode) -> ApplyReport: ...     # per-command sent / acked / rejected / advisory
```

Three implementations ship, and they are the three rungs of the adoption ladder:

| Plant | Integration needed | What it is for |
|---|---|---|
| `SimulatedPlant` | none | The simulator behind the port. Same physics, same `TickRecord`s — the parity anchor. |
| `ReplayPlant` | a file | A city's historical SCADA / CSMS export (CSV or JSONL) replayed at its native timestamps. Zero connection. |
| `GatewayPlant` | a feed | Live telemetry pushed to `POST /plant/telemetry` or a driver; commands out through sinks. |

Between the port and the controller sit three more pieces:

- **Point map** (`plant/point_map.py`) — YAML, validated: external tag → model field, with scale,
  offset, unit, `max_age_s` and a substitution policy. This is the *only* file a city has to write.
- **State estimator** (`plant/estimator.py`) — assembles a complete `SimState` from partial
  telemetry. The twin is the prior: a missing demand point falls back to the synthetic load model
  for that cell/tier/hour, a point older than `max_age_s` is marked `stale` and its cell is handed
  to the existing `DegradedController` as a `scada_lost_cell_id`.
- **Safety gate** (`plant/safety.py`) — mode, allow-list, per-asset kW bounds, rate-of-change
  limit, reserve-SoC floor re-checked against telemetry, watchdog. Every command and every
  acknowledgement is logged.

`LiveRunner` (`plant/runner.py`) is the wall-clock loop that ties them together and emits the
**same `TickRecord` stream** the console already reads, so the whole web console works against a
live session with no change beyond the session id.

```mermaid
flowchart LR
  subgraph plant["The real system (or a stand-in)"]
    SCADA[SCADA / DMS]
    CSMS[OCPP CSMS]
    FILE[(historical export)]
  end
  SCADA -- tagged points --> DRV[TelemetryDriver<br/>http-push · websocket · file]
  FILE --> DRV
  DRV --> BUF[TelemetryBuffer<br/>last value per tag]
  PM[point_map.yaml] --> EST
  BUF --> EST[StateEstimator]
  TWIN[(city twin<br/>synthetic prior)] --> EST
  EST -- PlantSnapshot<br/>SimState + quality --> RUN
  RUN[LiveRunner] --> DEG[DegradedController<br/>stale cells frozen]
  DEG --> CTRL[Controller.decide<br/>lumen_milp / baseline]
  CTRL -- Actions --> GATE[SafetyGate<br/>mode · allow-list · bounds · watchdog]
  GATE -- approved --> PORT[PlantPort.apply]
  GATE -- switching --> REJ>rejected by construction]
  PORT --> ADV[AdvisorySink<br/>operator queue]
  PORT --> OCPP[OcppSink<br/>SetChargingProfile]
  OCPP --> CSMS
  RUN --> REC[build_tick_record] --> WEB[console · WS stream]
```

### The one rule the type system enforces

`CommandClass` has exactly three members: `advisory`, `der_setpoint`, `switching`. `switching`
exists **so the refusal can be explicit**. `PlantCapabilities` rejects it in its constructor, so no
plant can be built that claims to accept it; `Actions.forced_off_cells` — the only field that means
"open a breaker" — is translated to an advisory work order by every plant, on every path, in every
mode. Lumen never operates a breaker. Tests: `sim/tests/test_plant_port.py`.

## Demo on stage

Three commands. The second and third each need the token, so export it in both shells.

```bash
# once, in both terminals
export LUMEN_PLANT_TOKEN=$(openssl rand -hex 24)

# terminal 1 — the Lumen API (the console at :3000 already points here)
uvicorn lumen_sim.api.app:app --port 8000

# terminal 2 — an external "control room" process feeding it over HTTP
python sim/scripts/scada_emulator.py --api http://127.0.0.1:8000 \
    --controller lumen_milp --ticks 24 --accel 900 \
    --freeze-from 8 --freeze-cells 3 --ocpp-port 0
```

The emulator prints one JSON line with the `session_id` it created. **That id is a run id** — paste
it into the console exactly as you would a normal run, or open `/runs/<id>` directly.

What the audience sees, in order:

1. **A live map filling in from an outside process.** The emulator is a separate OS process talking
   HTTP; nothing in it is imported by the API. `GET /plant/sessions/<id>/quality` shows the point
   map filling with `good` readings.
2. **Around tick 8, three cells go amber.** Their feed freezes — packets keep arriving, the
   timestamps stop moving. Those cells enter degraded mode and hold the last command that reached
   them; every other cell keeps being decided normally. `quality` shows them as `stale`, and
   `degraded_cell_ids` names them.
3. **Proposals, not actions.** `GET /plant/sessions/<id>/commands` is the audit log. Every cell-shed
   decision appears as `advisory` / `advisory_only` — Lumen asked an operator. Search it for
   `switching` and there is nothing, because the class cannot be constructed.
4. **The counterfactual.** `/plant/sessions/<id>/shadow/<tick>` is the same tick had the operator
   done what Lumen said, on its own cumulative ledger — the "we would have kept T0 alive N hours
   longer" number, beside what actually happened.

`--accel 900` runs a 15-minute tick every second, so 24 ticks is six simulated hours in about
25 seconds. A real deployment runs at `--accel 1`.

If the emulator logs `push failed: 503`, the **API** process does not have `LUMEN_PLANT_TOKEN` —
the emulator checks its own shell but cannot check the server's. Export it before starting uvicorn,
not after. `401` means the two shells have different tokens. And check uvicorn actually bound: if
port 8000 was already taken it exits with `address already in use` and the emulator will happily
talk to whatever else is there.

**The one sentence we are allowed to say about control:** *"EV chargers have a closed-loop path;
batteries and gensets are advisory only."* Anything stronger is not true yet — the safety gate
refuses a battery or genset setpoint with `plant_has_no_command_path_to_this_asset`, by design
(§8). And Lumen never operates a breaker in any mode, which is a feature to say out loud (§6).

Afterwards: `Ctrl-C` the emulator, `Ctrl-C` uvicorn. A session left running stops itself at
`--ticks` and releases its threads; `DELETE /plant/sessions/<id>` (with the token) stops one early.

## 2. Swap procedure for a city engineer

Four steps, in this order, each one useful on its own. Nothing in step *n* has to be re-done at
step *n+1*.

### Step 1 — write the point map (half a day)

Copy `sim/data/templates/point_map.example.yaml`, replace the tags on the left with your own, and
leave the targets on the right alone. Validate it against your city pack:

```bash
python -m lumen_sim.plant.point_map my_city.yaml --city tallinn
```

Unknown cells, unknown assets, duplicate targets, ambiguous feeder pairs and unit/target
mismatches are all rejected here, naming *your* tag. A map submitted over the API is parsed as
text and never as a path, is capped at 256 KiB and 20 000 rows, and may not use YAML aliases. You do not have to map everything: whatever
you leave out is filled by the twin's synthetic model for that cell, tier and hour. A city that
maps only its T0 metering points and its feeder breaker positions already gets a complete state.

Each row says how fresh the point has to be (`max_age_s`) and what to do when it is not
(`substitute: model | last_good | fail`). Those two fields are the whole degraded-mode contract.

### Step 2 — replay an export (an afternoon, no connection to anything)

Export a period you remember — a storm, a planned outage, last winter's peak — as CSV
(`tag,value,ts,quality`) or JSONL, and run it:

```bash
curl -X POST localhost:8000/plant/sessions -H 'content-type: application/json' -d '{
  "plant_kind": "replay", "replay_path": "/data/jan-2025-storm.jsonl",
  "scenario_id": "tallinn_coldsnap", "controller_name": "lumen_milp", "mode": "advisory",
  "point_map": "<your yaml>"
}'
```

The recording is re-stamped onto the session's clock, so a two-year-old export plays as if it were
now. The session id it returns **is a run id**: open the console on it and everything works.
`ReplayPlant` is read-only by construction — it declares `advisory` alone and
`PlantCapabilities` refuses anything else.

This step is where a city finds out what its data is actually like. Expect to go back to step 1.

### Step 3 — shadow, then advisory, on the live feed (a week)

Point your historian at `POST /plant/telemetry` with a token (below) and start a `gateway`
session in `shadow`. Lumen computes every tick and sends nothing at all; each tick carries both a
plant record (what happened) and a shadow record (what would have happened had the plant done what
Lumen said), served from `/plant/sessions/{id}/ticks/{n}` and `/plant/sessions/{id}/shadow/{n}`.

Run it long enough to answer one question: *would we have wanted to do what it proposed?* When the
answer is yes often enough, move the session to `advisory`. Nothing changes except that the
proposals now land in an operator queue instead of a log.

**Every route that changes plant state needs `LUMEN_PLANT_TOKEN`** — creating a session, deleting
one, and pushing telemetry — and all three **fail closed**: with no token configured they return
503, so a forgotten configuration is a refusal, never an open door. The read-only routes
(`/ticks`, `/quality`, `/commands`) inherit the rest of the demo API's open posture; a deployment
belongs behind the city's own network boundary either way (§8).

```bash
export LUMEN_PLANT_TOKEN=$(openssl rand -hex 24)
curl -X POST localhost:8000/plant/telemetry \
  -H "X-Lumen-Plant-Token: $LUMEN_PLANT_TOKEN" -H 'content-type: application/json' \
  -d '{"session_id": "...", "points": [{"tag":"ELV.HAAB.F01.CB.Pos","value":1,"ts":"2026-01-15T06:00:00Z"}]}'
```

### Step 4 — DER setpoints for an allow-listed set (stage 2 of docs/PILOT.md)

Only once steps 1–3 have run for a while. Switch the session to `closed_loop_der` and give it an
explicit `allow_list` of asset ids. Everything outside that list is rejected by id; everything
inside is still bounded by its own rating, a rate-of-change limit, the reserve-SoC floor read back
from telemetry, and the watchdog. Commands go out as OCPP `SetChargingProfile` via `OcppSink`,
which is **dry-run by default** — it builds and returns the exact payload without opening a socket,
so a city can inspect a week of real commands before anything is live.

Breakers are not on this ladder and never will be. There is no step 5.

## 3. Protocol adapters

Three drivers ship; four more are designed, costed and stubbed. The stubs are not missing design —
the mapping from each protocol to `TelemetryPoint` is decided below — they are a missing dependency
and a day of testing against a real device, which is what a pilot is for. `GET /plant/adapters`
serves this table from a running system.

| Protocol | Library | Ships | Mapping | Effort |
|---|---|---|---|---|
| HTTP push | none | ✅ | `POST /plant/telemetry`, `{tag, value, ts, quality}` | — |
| WebSocket | `websockets` | ✅ | one JSON frame per batch | — |
| File / historian export | none | ✅ | `.csv` `tag,value,ts,quality` or `.jsonl` | — |
| MQTT (Sparkplug B) | `paho-mqtt` | ✖ | topic + metric → tag; NBIRTH/DBIRTH can pre-fill the point map | ~1.5 d |
| Modbus TCP | `pymodbus` | ✖ | register + type → tag; `scale`/`offset` cover fixed-point | ~2 d |
| OCPP 2.0.1 / 2.1 | `ocpp` | ✖ | StatusNotification → charger status, MeterValues → cluster SoC | ~2.5 d |
| OPC UA | `asyncua` | ✖ | NodeId → tag; SourceTimestamp → `ts`, StatusCode → `quality` | ~3 d |
| IEC 60870-5-104 | `c104` | ✖ | (CA, IOA) → tag; M_SP_NA → breaker/tie, M_ME_NC → measurements | ~4 d |

Two notes a DSO's security review will ask about:

- **IEC 104 monitor direction only.** Lumen implements no control-direction ASDUs and never will.
  That is the cleanest possible statement of the no-switching guarantee: it is not a policy in a
  configuration file, it is an absent capability.
- **Modbus has no timestamps and no quality.** The poller stamps arrival time, so `max_age_s` is
  the only staleness signal there is — set it to about three times the poll interval.

Asking for an unimplemented protocol fails loudly and usefully rather than silently doing nothing:

```python
>>> driver_for("OPC UA").start(sink)
NotImplementedError: OPC UA support needs `asyncua`, which is not installed. Config keys it would
take: endpoint, security_policy, certificate, private_key, node_ids. Estimated integration effort:
3.0 days. ...
```

## 4. The three plants, and the SCADA emulator

| Plant | State from | Commands | Use |
|---|---|---|---|
| `SimulatedPlant` | the bundled `Stepper`, one tick at a time | advisory (DER opt-in) | parity anchor, demos, tests |
| `ReplayPlant` | a recorded export, at native timestamps | advisory only, by construction | stage 0 — zero integration |
| `GatewayPlant` | a live buffer fed by push / WS / file | advisory, DER behind the ladder | the pilot |

`SimulatedPlant` deserves a note. `Stepper.run` is a closed loop, so the adapter runs the real
Stepper on a background thread and uses **its controller callback as the seam**: a rendezvous
controller publishes each tick's `(SimState, ForecastWindow)` and blocks until the runner hands
back what the plant accepted. A live session driven this way therefore *is* a `Stepper.run` —
same physics, same tick order, same records. `sim/tests/test_plant_parity.py` asserts it record
for record for all three baselines and for `lumen_milp`.

### The stage proof: `sim/scripts/scada_emulator.py`

A **separate process** that runs the simulator, turns each tick into raw tagged telemetry the way a
historian would — noise, dropped points, and a frozen feed where the packets keep arriving with a
dead timestamp — and pushes it to a running Lumen over HTTP. It also listens for OCPP
`SetChargingProfile` messages coming back. Lumen's side sees tags and numbers: no `SimState`, no
`Stepper`, no shared memory.

```bash
# terminal 1
export LUMEN_PLANT_TOKEN=dev-token
uvicorn lumen_sim.api.app:app --port 8123

# terminal 2
export LUMEN_PLANT_TOKEN=dev-token
python sim/scripts/scada_emulator.py --api http://127.0.0.1:8123 \
    --controller lumen_milp --ticks 12 --accel 600 --freeze-from 4 --freeze-cells 3
```

The emulator generates its own point map from the same tag functions it pushes with, so the two
sides cannot drift apart. `sim/tests/test_plant_e2e.py` runs exactly this, as two real processes on
port 8123, and asserts eight valid `TickRecord`s, degraded mode on the frozen cells, and no
switching command anywhere in the log.

## 5. Records, KPIs and the console

A live session emits the same `TickRecord` stream a batch run does, and its **session id is a run
id**: `GET /runs/{id}`, `GET /runs/{id}/ticks/{n}` and `WS /runs/{id}/stream` all work against it
unchanged. That is the whole point — the console does not know, and does not need to know, that
the simulator is gone.

KPIs come from `plant/kpis.py`, which rebuilds a `ScenarioResult` from the records using
`engine/kpi.RunTotals` — the same accumulator, the same "material shortfall" rule, the same two
survival clocks. `sim/tests/test_plant_kpis.py` pins the reconstruction against a real batch run's
own `ScenarioResult`, field for field, so a live session's headline numbers are the batch path's
numbers rather than a parallel definition of them.

Outside `closed_loop_der`, every tick carries two records:

- **`record`** — what the plant did. Grid state, demand and DER come from telemetry; the actions
  applied are the ones that actually left the building (in shadow and advisory: none of Lumen's).
- **`shadow_record`** — the counterfactual on its own cumulative ledger: the same measured state
  under Lumen's full decision. This is where "Lumen would have kept T0 alive for N more hours"
  becomes a number.

Every record carries a `live_mode` alert so no reader can mistake one for the other, and a
`watchdog` alert whenever the feed is stale. `TickRecord.risk` gains telemetry health —
`telemetry_points_degraded`, `telemetry_cells_degraded`, `telemetry_age_s` — beside the usual
precursor scores.

## 6. Safety case

What a city's safety reviewer should check, and where to look.

| Claim | Mechanism | Test |
|---|---|---|
| Lumen cannot operate a breaker | `CommandClass.switching` is excluded from `COMMANDABLE_CLASSES`; `PlantCapabilities` raises if a plant declares it; `PlantCommand` raises if one is constructed; `Actions.forced_off_cells` is demoted to an advisory work order in one function, on every path, in every mode | `test_plant_port.py`, `test_plant_safety.py::test_forced_off_cells_never_become_a_switching_command` (all three modes) |
| Nothing is sent without a human, until explicitly enabled | `shadow` sends nothing at all; `advisory` sends only to an operator queue; `closed_loop_der` requires an explicit mode change *and* an allow-list of asset ids | `test_plant_safety.py`, `test_plant_runner.py` |
| An asset outside the allow-list is never commanded | rejection by id, before any sink | `test_closed_loop_rejects_an_asset_outside_the_allow_list` |
| A setpoint cannot exceed the asset's real capability | clamped to `available_kw_charge` / `available_kw_discharge` from **this tick's telemetry**, not from the plan | `test_a_setpoint_beyond_the_rating_is_clamped_not_rejected` |
| A pack is never discharged below its owner's reserve | reserve-SoC floor re-checked against telemetry; charging is still allowed at the floor | `test_closed_loop_rejects_discharge_below_the_reserve_floor` |
| A command cannot step an asset abruptly | rate-of-change limit, half of rating per tick by default, applied to storage setpoints and genset dispatch levels alike | `test_rate_of_change_is_limited_between_ticks`, `test_a_genset_dispatch_level_is_clamped_to_its_rating` |
| An asset the plant cannot actually reach is refused, not silently dropped | each sink declares the assets it can address; the plant publishes the union as `commandable_asset_ids` and the gate refuses anything outside it with `plant_has_no_command_path_to_this_asset` | `test_an_asset_the_plant_cannot_reach_is_refused_with_a_reason` |
| Reported state matches what was actually delivered | `apply()` derives `accepted` from the per-command **sink results**, not from what the gate approved, so a command the CSMS rejected never reaches the DER ledger, the tick record or the next tick's rate-limit baseline | `test_only_commands_a_sink_actually_took_count_as_accepted` |
| A dead feed stops control | watchdog: no telemetry fresher than 30 min → every DER command refused and the plant told to hold last safe; past 90 min → release to local control. A plant that has *never* sent telemetry is treated as released | `test_the_watchdog_stops_der_commands_when_the_whole_feed_dies`, `test_a_plant_with_no_telemetry_at_all_is_never_commanded` |
| Partial loss degrades gracefully | stale/missing/bad-quality points put their cells into `DegradedController.scada_lost_cell_ids`; those cells hold the last command that reached them and every other cell is decided normally | `test_a_dropout_puts_the_affected_cells_into_degraded_mode`, `test_degraded_cells_freeze_their_commands` |
| Advisories still flow when control stops | the watchdog refuses DER commands but not operator messages — a dead feed is when an operator most needs one | `test_advisories_still_go_out_while_the_watchdog_is_tripped` |
| Ingestion cannot be left open by accident | `LUMEN_PLANT_TOKEN` unset ⇒ 503, not "no auth"; batch size capped; per-IP rate limit | `test_ingestion_fails_closed_when_no_token_is_configured` |
| Everything is auditable | every command and acknowledgement, including every rejection and its reason, at `GET /plant/sessions/{id}/commands` | `test_commands_log_every_advisory_with_its_outcome` |

This is the EU AI Act Annex III(2) posture docs/PILOT.md §1 claims, made concrete: human oversight
(the mode ladder), logging (the command log), interruptibility (`DELETE /plant/sessions/{id}`,
and the watchdog's release-to-local-control).

## 7. Edits this package wants in other modules

None of these are required — everything above works today — but each removes a documented
workaround. Listed for whoever owns those files.

1. **`engine/stepper.py`: `Stepper.dispatch_once(...)`.** Extract the post-decision block of
   `run()` (dispatch_gensets → `build_tick_record`) into a method taking `(state, actions, ledger)`.
   `plant/tick_builder.py` exists only because that block cannot be called from outside; its body
   would delete. Also removes `TwinPrior.host_loads`, which duplicates `Stepper._host_loads`.
2. **`engine/stepper.py`: `Stepper.step_once(...)`.** A true one-tick step would let
   `SimulatedPlant` drop its background thread and rendezvous queues entirely. Bigger than (1) and
   only worth it if something else needs it too.
3. **`api/runs.py`: `RunManager.register(run)`.** Four lines — take `_lock`, evict if full, insert.
   `plant/session.py` currently inserts under the manager's own lock because there is no public
   way to adopt a `Run` it did not create. It already prefers `register()` if it appears, so
   adding the method is the whole change.

## 8. What is *not* done

Stated plainly, because a pilot conversation goes better without surprises.

- **No industrial protocol client ships.** MQTT, OPC UA, Modbus and IEC 104 are designed, costed
  and stubbed (§3), not implemented. HTTP push, WebSocket and file replay are real and are enough
  for stages 0–1.
- **The forecast is the twin's, not the plant's.** `ForecastWindow` comes from the synthetic load
  model and the scenario's weather series. A DSO day-ahead profile or a TSO capacity schedule
  would be mapped the same way demand is, but no target grammar for a forecast series exists yet.
- **The counterfactual does not re-anchor.** `shadow_record`'s ledger runs free from session start;
  it is not periodically corrected back to measured SoC. Over a long session the two drift.
- **No state-estimation beyond substitution.** There is no bad-data detection, no residual test, no
  topology processor. A point that is wrong but fresh and flagged good is believed. That is
  acceptable for stages 0–2 (nothing is being controlled on it) and is not acceptable for anything
  further.
- **One process, in memory.** Sessions, buffers and command logs live in the process, exactly as
  `RunManager` does. A restart loses them. Persistence is a deployment question (S9).
- **Only EV clusters have a closed-loop delivery path.** A gateway session wires an `OcppSink`,
  which addresses charge points. Batteries and gensets can be *proposed* (advisory mode reaches
  them like anything else) but not commanded: the gate refuses them with
  `plant_has_no_command_path_to_this_asset` rather than pretending. A city with a battery EMS or a
  genset controller API wires a `WebhookSink` for them; nothing in the session builder does that
  yet. This matches docs/PILOT.md stage 2, which is chargers and a fleet depot, not plant control.
- **`charger.<id>.status` is mapped but not yet used.** `OcppSink` synthesises one aggregate charge
  point per cluster (`aggregate_charger_fleets`) rather than reading the CSMS's real charge-point
  list. The payload is correctly shaped and correctly sized; it is not per-EVSE accurate.
- **Replay exports are read from the server's disk**, confined to `LUMEN_REPLAY_DIR` (default
  `sim/data/`). A city that wants to upload an export through the browser needs a file-upload
  endpoint, which does not exist yet.
- **No authentication beyond a shared token,** and no per-city tenancy. The token gates the three
  state-changing routes; the read-only session routes are open, like the rest of the demo API, so
  anyone who can reach the port can read a session's telemetry and command log. Fine for a
  single-city pilot on the city's own network; not fine for a hosted multi-city service. Per-city
  tenancy and read authorisation are the first thing to add if this is ever hosted.
- **Accelerated demos scale staleness with the clock.** The emulator's generated point map divides
  every `max_age_s` by `--accel`, because "20 minutes old" has to mean 1.3 seconds when a tick
  takes one second. A real deployment runs at `accel=1` and uses real seconds.
