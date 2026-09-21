# S8 sim fix round — worker `lumen-s8-sim` (Opus review, 2026-09-20). Tests first. Regenerate replays LAST.

## CRITICAL
1. **A test overwrote a real cached replay with fake KPIs.** `tests/test_api_replays.py:43-50` monkeypatches
   `REPLAY_CACHE_DIR` / `run_replay_controller` but never joins the job threads; after teardown the thread
   resolves the real globals, runs the real MILP and writes into the real `sim/data/replays/`.
   `aging_cable.json` is corrupt now (as_happened arm is the test fake: `series: []`, `cost_eur: 1000.0`), so
   its €10.5M delta is meaningless. Fix the test (join threads / hold the patch until completed|failed, and make
   the manager take the cache dir + compute fn by injection so a leaked thread can never reach the real dir),
   then regenerate.
2. **`GET /citizen/segments/vulnerable` returns `profile_ids`**, and `GET/DELETE /citizen/profiles/{id}` are
   unauthenticated → name + address + medical flag of every vulnerable resident in two requests. Return
   `count` + per-cell counts only. Gate `GET/DELETE /citizen/profiles/{id}` behind knowledge of a per-profile
   secret: issue `profile_token` at creation (returned once), require it as `X-Profile-Token` for GET / DELETE /
   everyday and for check-ins that carry the profile id; tell `lumen-s8-web` the shape. Operator views get
   aggregates only.

## HIGH
3. Replay cache versioning (`replays.py:44-57`): write `schema_version` + `inputs_hash` (preset id, scenario
   fields, VoLL/price/carbon constants, code version constant); `load_cached` treats mismatch or invalid JSON as
   a miss. Atomic writes (`.tmp` + `os.replace`) here and in `data/elering.py:99`, `data/weather.py:129`;
   `_feed_status` catches `ValueError`. `POST /live/refresh` must NOT overwrite the committed snapshots: write
   live fetches to `sim/data/live/runtime/` (git-ignored) and read runtime-then-committed.
4. **Valencia −€605k is a metric bug**: `kpi/metrics.py:150-162` prices comfort shed at the essential VoLL.
   Lumen sheds 41.3 MWh more T0 comfort to save 25.5 MWh T0-D + 14.9 MWh T0/T1 essential — the correct priority
   decision reads as a loss. Split `unserved_value_eur` into essential and comfort with a separate, documented,
   much lower comfort VoLL table (source it or mark it an assumption in `assumptions`), report both in kpis and
   deltas, and add `unserved_essential_kwh` / `unserved_comfort_kwh` deltas; symmetric `narrative` caveat when
   any headline delta is negative. Pin with the toy-case test.
5. **Shelters**: `replay_compute.py:82` and `hub_assignment.py:34` filter `kind == "shelter"`, which matches no
   real site. One shared constant `SHELTER_KINDS = {"school","community_centre","sports_hall"}` (as
   docs/design/README.md says and as `stepper._dynamic_shelter_activation` should use) → people-hours sheltered
   becomes a real number and T1 hubs exist (today: 8 hubs, 1 V2G-capable). Fix the unit test that passes only
   because its fixture filters `school`.
6. `GET /runs/{id}/schedule` (`rotation_schedule.py:30-35`) is wrong for `lumen_milp` (never sets
   `forced_off_cells` → always "on") and for `LvivGroupsDiesel` (`tier_exempt` → "off" while T0/T0-D stay
   served). Derive the group state from what was actually applied per tick (cell energised / tiers served):
   states `on | reduced | off`. Add `lumen_milp` and Lviv cases to the test. Tell the web worker about
   `reduced`.
7. Replay jobs vs live runs (`replays.py:91`, `MAX_CONCURRENT_RUNS=2`): give replays a dedicated 1-permit
   semaphore inside the total cap so they can never hold both slots; expose `status: "queued"` + queue position
   on `GET /runs/{id}`. `replays.py:99-101`: a failed job must be retryable by `POST`.

## MEDIUM
8. Transport hubs are now 92.5 % of T0-D essential demand; 11 `ferry_terminal` hits incl. unnamed piers are
   each modelled as a 5 000 m² terminal at essential_fraction 1.0. Require a `name` (or area threshold) for T0-D
   port status, demote unnamed piers to T2, give terminals a realistic essential fraction; re-check the airport
   kW against a documented figure. Report T0-D essential kW before/after.
9. Live mode is one-way: add a way to turn it off (`POST /live/refresh {"enable": false}` or `DELETE /live`);
   `LiveFeedStatus.stale` with a threshold.
10. `chp_loss` is byte-identical to `tallinn_coldsnap`: either give it its real compound effect (heat-network
    loss → electric heating demand up in affected districts, documented) or mark it `proxy: true` in the list so
    the UI can hide it from the demo picker. Prefer making it real if it is < 1 h.
11. Snapshot `ticks = list(run.ticks)` once in `routes_runs.py:164-168` and `routes_citizen.py:232-236`.
LOW: `_cache_path` asserts `preset_id in PRESETS`; `co2_intensity` returns None when nothing served; hub `queue`
distinguishes waiting vs skipped-for-SoC; road factor 1.3 on haversine; strengthen the idempotency / progress
tests; add the promised KPI-invariance test for `use_hub_volunteers=False`.

## Still open from my previous message
Zero-delta presets (`cyber_scada`, `estlink_import_cap`, `lviv_strike`): does either arm shed anything? Make
them non-trivial from the documented anchors, without tuning to flatter Lumen. T0 / T1 survival columns.
`RunManager.register(run)`.

## DoD
Targeted tests + `ruff`; then, on a quiet machine, `generate_replays.py` for all 8 and the corrected table
(T0-D / T0 / T1 survival, unserved essential + comfort MWh, essential + comfort value €, fuel €, EV €, CO₂,
people-hours). Tell `lumen-s8-web` every shape change and when to bounce the API. Reply with outputs.
