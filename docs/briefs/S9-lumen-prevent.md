# S9 brief — worker `lumen-s9-prevent` (Opus) — grid-connected deficit shaving (the "prevent" pillar), TIMEBOXED

Problem (docs/ENGINE.md "Known simplifications", S8 finding): DER dispatch is wired to islands. When the city is
short of import capacity but no cell is dark (`estlink_import_cap`, generic `interconnector_loss`, any
reserve-margin squeeze), neither controller can use V2G, batteries, gensets or charging deferral against the
deficit, so Lumen and current practice are byte-identical and the preset is `demo: false`. Plan §6.8 promises
exactly this lever: shave the deficit so rotation is never triggered, or is smaller.

Read first: docs/MODEL.md, docs/ENGINE.md, `optim/problem.py`, `optim/model.py`, `optim/controller.py`,
`engine/tick_dispatch.py`, `engine/dispatch.py`, `engine/import_cap.py`, `engine/islands.py`,
`engine/baselines.py` (what current practice does under an import cap), `scenarios/library.py`
(`estlink_import_cap`), `kpi/metrics.py`, the S8 entry in docs/PROGRESS.md.
Write scope: `sim/lumen_sim/optim/`, `engine/tick_dispatch.py`, `engine/dispatch.py`, `engine/import_cap.py`,
new tests, docs/MODEL.md + docs/ENGINE.md. `lumen-s9-demo` works elsewhere in parallel. No commits, no new deps.

## Deliverable
Grid-connected DER dispatch under a binding import cap, behind `MilpController.grid_connected_der: bool = False`
(opt-in, exactly like `use_ml_forecast`), enabled for the interconnector presets only:
- MILP: for energised cells, the city balance `Σ demand_served − Σ DER_discharge + Σ EV_charging ≤ import_cap`
  with EV charging deferral (non-crisis charging is T4 load already — make it shiftable within owner
  departure / min-SoC constraints as far as the cluster model allows), V2G / battery discharge into the
  grid-connected system bounded by charger kW, reserve SoC and feeder caps, gensets only at their host sites
  (no export), same tier weights. No change to islanded behaviour.
- Engine: apply those setpoints for energised cells (today `tick_dispatch` ignores DER outside islands), energy
  accounting and SoC evolution identical to the islanded path, `TickRecord` fields populated so the console's
  flows / fleet strip show it.
- Invariants (tests first): with the flag OFF every existing test and all 8 cached replays are bit-identical
  (run `generate_replays.py --only estlink_import_cap` only with the flag ON, never touch the others);
  energy balance; reserve SoC never violated; no DER export beyond the cap math; solve time per horizon
  reported (target < 2 s on Tallinn).
- Result: `estlink_import_cap` replay with the flag on: unserved essential / comfort MWh and rotation hours
  avoided vs `tallinn_line_rotation`, honestly reported, including if the effect is small (V2G flexibility on
  the Tallinn twin is ≈ 13 MW against a deficit of hundreds of MW — say so; the honest headline may be "covers
  all T0 / T0-D / T1 demand in rotated-off groups" or "cuts rotation by X %", whatever the numbers show).
  If it works, set `demo: true` for that preset with the measured narrative; if not, leave it false.

## Timebox and stop rule
This is the only risky item before the freeze. Checkpoint message to me after the formulation + toy-case test
(hand-computed optimum) — before touching the engine. If the full DoD is not green by the end of this session,
stop, leave the flag off, document what is done, and I ship without it. Do NOT weaken any existing test.

## DoD
`pytest sim/tests -q` (env python, repo root) green, `ruff check sim`, flag-off parity proof, the
`estlink_import_cap` numbers table, docs updated. Reply to "Lumen supervisor fable".
