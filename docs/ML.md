# S7 — ML track: forecasters + cyber anomaly detector

Worker `lumen-s7-ml`. Trained on the TalTech HPC (`docs/HPC.md`), never on the laptop. Inference
lives in `sim/lumen_sim/ml/` (`loader.py`, `forecast.py`, `anomaly.py`) and degrades gracefully to
a documented synthetic fallback whenever `sim/models/` is empty — the demo runs identically either
way (tested by `sim/tests/test_ml_*.py` with the artifacts present and with `sim/models/`
temporarily renamed away).

**Fix round 1 (2026-09-16, Opus review + supervisor figure check, `docs/briefs/S7-ml-fixes.md`):**
4 CRITICAL + 6 HIGH + 8 MEDIUM findings, all fixed this round. The two structural ones, in case
you take nothing else from this doc:
1. **The MILP demand-growth hook is opt-in, off by default.** `MilpController.use_ml_forecast`
   (default `False`) gates both the demand-growth and PV hooks below; every KPI this project has
   quoted is unaffected by `sim/models/`'s mere presence unless a caller explicitly opts in.
   `scenarios/assets.py.build_milp_controller` does not opt in, so every existing run/replay/KPI
   number in this repo is unchanged by this entire ML track.
2. **Every `sim/models/*.pkl` must have a matching entry in `sim/models/manifest.json`
   (`{filename: sha256}`) or it is refused, not loaded.** `ml.loader.write_manifest()` regenerates
   it; run it after any retrain (step 3 of "how to retrain" below does this).

**Fix round 2 (2026-09-16, supervisor follow-up):** fix round 1 added the opt-in flag and the
`inject_cyber_signals` wiring function, but neither was actually reachable from a real API run --
the flag was read nowhere, and the wiring function was referenced only in its own docstring. Both
are now live, in `sim/lumen_sim/api/runs.py` (outside this worker's originally-declared write scope,
extended explicitly for this round):

- **`LUMEN_ML_FORECAST=1`** (process env var, checked at call time by `api.runs._ml_forecast_enabled()`)
  makes `RunManager._execute` set `use_ml_forecast=True` on a run's `MilpController` right after it's
  built, for `controller_name="lumen_milp"` runs only -- still opt-in, still off by default, still
  provably not touching any existing scenario's default KPI numbers (only a run started with this
  env var set is affected). Unset (the default), every run behaves exactly as before.
- **`cyber_scada` runs now feed the real anomaly detector**, not just the scripted demo ramp:
  `api.runs._risk_signals_for` builds a deterministic, ramped synthetic telemetry feed (nominal at
  tick 0 to a "SCADA compromised" feature vector at the scenario's own hazard trigger tick, held
  there after -- the same lead-time-ramp shape the old scripted signal used) and runs it through
  `risk.signals.inject_cyber_signals` whenever `sim/models/cyber_iforest.pkl` is present, for
  `cyber_scada` only. `security_cyber_indicator` in a real run's `TickRecord.risk` is therefore a
  genuine `ml.anomaly.score()` output, not a hand-authored curve, whenever the artifact exists.
  **Graceful no-op without the artifact**: `_risk_signals_for` returns the untouched scripted ramp
  when `ml_loader.load_cyber()` is `None`, so a `cyber_scada` run behaves exactly as before S7 on an
  environment with no trained model. `engine/stepper.py` was not touched (outside this worker's
  write scope either way) -- both items are pure call-site wiring in `api/runs.py`.

## Data pulled (S7 deliverable 1)

`sim/scripts/hpc/pull_data.py`, run via `sim/scripts/hpc/pull_data.sbatch` (partition `short`,
job 966221, 11 s wall time) on `base.hpc.taltech.ee`:

- **Elering** `dashboard.elering.ee/api/system/with-plan` + `/api/nps/price`: 3 years (2023-09-16 →
  2026-09-16), fetched in three ≤1-year windows (the API's own limit), 15-min native resolution,
  mean-resampled to hourly → **26,279 hourly rows**, `~/Tehnopol/data/elering/system_price_hourly.parquet`.
- **Open-Meteo archive** `archive-api.open-meteo.com/v1/archive`, single point at Tallinn centre
  (59.437, 24.7536; not the 12×12 grid `data/weather.py` uses for the live snapshot — a forecaster
  needs one representative point's history, not a raster), 3 years hourly temperature, wind,
  shortwave radiation, cloud cover, snowfall → **26,304 hourly rows**,
  `~/Tehnopol/data/open-meteo/tallinn_hourly.parquet`.
- Cached: a re-run with existing parquet files is a no-op unless `--force`.

Two more synthetic datasets, generated on the **laptop** (no training, just calling the existing
simulator's domain code) and scp'd up to `~/Tehnopol/data/sim/`:

- `sim/scripts/ml_generate_fleet_logs.py` → `fleet_logs.parquet`, 38,400 rows (4 fleet types ×
  400 days hourly), built from `data/synth_fleet.py`'s own `*_AVAILABILITY_BY_HOUR` curves plus
  weekday/holiday/temperature variation (documented assumptions in the script's docstring).
  **Synthetic-to-synthetic**: there is no metered EV fleet, only the simulator's own commute model.
- `sim/scripts/ml_generate_telemetry.py` → `telemetry_runs.parquet`, 57,600 rows (240 runs × 240
  ticks), synthetic SCADA/telemetry features (reading-delta, command-rate, staleness, frequency
  jitter, reading/physics residual) with injected attacks (false readings / command flood / frozen
  telemetry) on 40% of runs. **Fully synthetic**: the engine has no telemetry-feature pipeline yet
  (`engine/degraded.py` only tracks which cells lost SCADA, not a feature vector) — this script
  stands in for that missing instrumentation, documented as such in its docstring.

## Models (S7 deliverables 2-5)

All four trained on the cluster (`sim/scripts/hpc/train_*.py`, `partition=short`, all completed in
6-9 s wall time), artifacts scp'd back to `sim/models/` (all well under the 50 MB cap):

| Artifact | Size | sha256 (12) | Job | Elapsed |
|---|---|---|---|---|
| `demand_lgbm.pkl` | 3.23 MB | `95ec15cc729b` | 966242 | 7 s |
| `pv_lgbm.pkl` | 0.87 MB | `b90032961e52` | 966243 | 5 s |
| `ev_availability_lgbm.pkl` | 1.47 MB | `db0f17f4186a` | 966244 | 5 s |
| `cyber_iforest.pkl` | 2.15 MB | `10f432a0a9e7` | 966245 | 6 s |

Full sha256 for every artifact lives in `sim/models/manifest.json` (`ml.loader.write_manifest()`,
S7 fix round 1 item 4) -- `ml.loader._load_pickle` refuses to load a `.pkl` with no manifest entry
or a mismatched digest, and `GET /forecasts/{city}`'s `artifacts` field exposes the same 12-char
hashes for a reviewer to cross-check against this table (item 13).

Package versions matched exactly between the cluster env (`~/Tehnopol/env`) and the laptop `lumen`
env when pickling/unpickling was verified: LightGBM 4.7.0, scikit-learn 1.9.1, pandas 2.3.3 (this
table previously said pandas 3.0.3, which was simply wrong -- item 6; `sim/pyproject.toml` now
pins `lightgbm==4.7.0` and `scikit-learn==1.9.1` exactly, and each bundle carries its own
`"versions"` dict that `ml.loader` warns about on any mismatch at load time).

### 1. Demand forecaster (`demand_lgbm.pkl`)

Three independent LightGBM quantile regressors (p10/p50/p90, `objective="quantile"`), one-step
design: predict the next hour's national consumption from lagged-load + weather features (the
*real* historical 24h/168h lags at training time). Target: Elering **national** consumption MW (no
per-city breakdown exists in the Elering API) — `ml.forecast.demand_band()` scales national →
Tallinn by a documented `TALLINN_SHARE_OF_NATIONAL_LOAD = 0.30` constant (population +
economic-activity share estimate, not measured), and the MILP hook (`use_ml_forecast=True` only,
see above — reachable from a real demo run via `LUMEN_ML_FORECAST=1` as of fix round 2) scales the
per-cell/-tier demand tail by the forecast's growth *ratio*
(`optim/controller.py._apply_ml_demand_growth`), clamped to **[0.5x, 1.5x]** and skipped entirely
if the band contains a non-positive value (S7 fix round 1 item 2 — an earlier version applied the
raw, unclamped ratio and could double or halve the projection off one bad prediction) — a *ratio*
on the existing bottom-up per-building demand, never an absolute override, and `CRITICAL_TIERS`'
`essential_kw` (T0/T0-D/T1's life-safety floor) is **never** scaled, only `comfort_kw` (item 10).

Features: `hour`, `weekday`, `is_holiday`, `temperature_2m`, `heating_degree` (`max(0, 18-T)`),
`wind_speed_10m`, `shortwave_radiation`, `load_lag_24h`, `load_lag_168h`. Split: last 6 months
(2026-03-14 → 2026-09-14) held out as test, everything before is train.

**Two different numbers, two different questions (S7 fix round 1, item 7 — the earlier version of
this doc and `train_demand.py`'s docstring both wrongly called this a "recursive 72-step rollout";
it was never that, see Limitations for what actually happens):**

| | MAPE | MAE | What it measures |
|---|---|---|---|
| **1-step, real lags (training metric)** | **9.84 %** | **73.98 MW** | what the trained response surface can do, given the *actual* load 24h/168h ago |
| Seasonal-naive baseline (load 168h ago) | 14.08 % | 108.25 MW | same 1-step setting |
| **72h-horizon, climatological lags (`ml_eval_demand_horizon.py`)** | **15.1 %** | — | what `GET /forecasts/{city}` actually serves — the honest headline |

The 1-step model beats the seasonal-naive baseline on both metrics — that's a real result about
the trained response surface. But `ml.forecast.demand_band()`, the function the API and MILP hook
actually call, does **not** get real lags at inference time (no live load-history feed is wired in
yet) — it predicts all `horizon_h` hours independently from *climatological* lag/weather proxies.
`sim/scripts/ml_eval_demand_horizon.py` measures that real path: 181 anchor points spaced daily
through the same held-out 6 months, each rolled 72h forward exactly as `/forecasts` would, compared
against real actuals. Result: **15.1 % overall MAPE**, starting at 8.0 % at h=1 (still has some
signal from the climatological hour-of-day/weekday match) and settling to ~11-12% by h=24 with a
repeating daily wobble out to h=72 (`docs/ml/figures/demand_forecaster.png` panel (d)) — worse than
the 1-step number, better than a naive flat line, and the number that should be quoted for what the
product does today.

Pinball loss (1-step): p10 = 21.16, p50 = 36.99, p90 = 18.46. **p10-p90 empirical coverage is
51.3 %**, well short of the nominal 80 % — the three quantile boosters were fit independently
rather than jointly/conformally calibrated, so the band is too narrow (honest limitation, see
below). Top features by split count: `load_lag_24h` (1890), `temperature_2m` (1806),
`load_lag_168h` (1657), `hour` (1638).

### 2. PV forecaster (`pv_lgbm.pkl`)

No metered PV exists for Tallinn (no PV fixture in `domain/ders.py`'s scenario data yet, S8's
job). Target is a **documented synthetic clear-sky × cloud proxy**, not measured PV output:
`kw_per_kwp = clip(radiation/1000, 0, 1.2) × 0.8 (performance ratio) × temp_derate(T)`, using
Open-Meteo's own `shortwave_radiation` and `temperature_2m` (source: same archive pull as the
demand model). This makes the forecaster's actual job "predict the proxy from forecast-available
weather features" — meaningful because `shortwave_radiation`/`temperature_2m`/`hour`/`day_of_year`
are all present in Open-Meteo's *forecast* API too, not just the archive, so the same feature
contract would work unchanged against a live forecast.

Features: `shortwave_radiation`, `cloud_cover`, `temperature_2m`, `hour`, `day_of_year`.

| Metric | Value |
|---|---|
| MAPE (daylight only, target > 0.02) | 3.05 % |
| MAE | 0.0030 kW/kWp |
| R² | 0.9992 |

The very high R² is expected and not a meaningful "skill" claim — the target is close to a
deterministic function of one of the input features (radiation); it demonstrates the pipeline
plumbing (artifact → inference → API) works, not real-world PV forecast skill. Top feature:
`shortwave_radiation` (2308 splits), then `hour` (2047).

### 3. EV plug-in availability (`ev_availability_lgbm.pkl`)

One LightGBM regressor per `FleetType` (private/bus/van/taxi), trained on
`ml_generate_fleet_logs.py`'s synthetic logs — **synthetic-to-synthetic**, stated plainly: there is
no metered EV fleet, this predicts the simulator's own commute-pattern model back from
hour/weekday/holiday/temperature, which mainly demonstrates the model learns the documented
weekday/weekend and cold-weather effects baked into the generator, not real fleet behaviour.

**It cannot beat, and is not trying to beat, `ml.forecast.ev_availability`'s no-artifact fallback**
(S7 fix round 1 item 15): that fallback already returns the exact same deterministic
`*_AVAILABILITY_BY_HOUR` curve this model's training target is built from (plus the documented
perturbations it then has to learn back). This artifact is a pipeline demonstration — data → HPC
training → artifact → inference → graceful fallback, all wired and tested — not a more-accurate
predictor, and won't become one until real plug-in telemetry exists to train on.

Features: `hour`, `weekday`, `is_weekend`, `is_holiday`, `temperature_c`. Split: last 20 % of each
fleet type's synthetic timeline.

| Fleet | MAE | MAE (weekday) | MAE (weekend) |
|---|---|---|---|
| private | 0.0219 | 0.0230 | 0.0190 |
| bus | 0.0230 | 0.0224 | 0.0244 |
| van | 0.0209 | 0.0193 | 0.0249 |
| taxi | 0.0244 | 0.0245 | 0.0241 |

All MAE well under 3 percentage points of plug-in share — expected given the target is generated
from a smooth deterministic curve plus small noise.

### 4. Cyber anomaly detector (`cyber_iforest.pkl`)

`sklearn.ensemble.IsolationForest` (200 trees; `contamination=0.05` is set but inert for us — see
the constant's comment in `train_cyber_iforest.py`, item 18 — we call `.score_samples()` directly
and do our own thresholding, not `.predict()`, which is the only place `contamination` acts),
trained **unsupervised on normal-run ticks only** (39,127 ticks from 168 training runs), evaluated
on 72 held-out runs (mix of normal and injected-attack). Features: `reading_delta`, `command_rate`,
`staleness_s`, `freq_jitter_hz`, `residual` (all from `ml_generate_telemetry.py`, synthetic — see
above; `anomaly.score()` reindexes to the artifact's own `feature_cols`, item 11). `anomaly.score()`
negates and min-max-normalises `score_samples` into 0-1 using the *training* raw score range as the
normalisation anchor, so the contract matches
`risk.signals.SIGNAL_SPECS["security_cyber_indicator"]`'s 0-1 "above is worse" scale exactly.

**Actually wired into a tick loop, not dead code** (S7 fix round 1 item 9 — the anomaly detector
was tested in isolation but nothing called `risk.signals.cyber_signal_from_telemetry()` from a real
run before this fix): `risk.signals.inject_cyber_signals(risk_signals_by_tick, telemetry_by_tick)`
takes `engine.stepper.Stepper`'s own `risk_signals_by_tick` field (a plain
`dict[int, tuple[PrecursorSignal, ...]]` the scenario-building code assigns before `Stepper.run()`)
and returns a new dict with each tick's `security_cyber_indicator` entry replaced by the detector's
live score — every other scripted signal (weather, grid, ...) passes through untouched, and
`scenarios/risk_timeline.py`'s scripted demo ramp for the coldsnap/strike presets is unaffected
unless a caller opts in by actually supplying `telemetry_by_tick`. `sim/tests/test_ml_cyber_wiring.py`
proves the full path end to end: an injected command-flood window raises `security_cyber_indicator`
through a real `RiskStateMachine.step`, not just `anomaly.score()` in isolation. `engine/stepper.py`
itself was not edited (outside this worker's write scope) — the wiring is a pure data
transformation any caller applies before `Stepper.run()`. **Fix round 1 wrote this function but no
real caller used it** (it was referenced only in its own docstring) — fix round 2 (see the top of
this doc) wires it into `api.runs._risk_signals_for`, the actual demo run path, for `cyber_scada`
specifically; `sim/tests/test_ml_cyber_run_wiring.py` proves that over the real FastAPI app.

Detection threshold 0.7 (matches that signal's own READINESS threshold):

| Metric | Value |
|---|---|
| Precision (tick-level) | 0.865 |
| Recall (tick-level) | 0.510 |
| F1 | 0.642 |
| Attack **runs** detected | 30 / 30 (100 %) |
| Mean detection latency after attack onset | 1.67 ticks (≈ 25 min, 15-min ticks) |
| Median detection latency | 1 tick (≈ 15 min) |

Every injected-attack run was flagged at least once (100 % run-level recall); tick-level recall is
lower (0.51) because the detector doesn't fire on every tick *within* an attack window, only enough
of them to cross threshold — acceptable for an alerting use case (one crossing raises the
precursor state) but means a naive "% of attack ticks caught" number understates real detection
performance. This is **detection latency, not lead time** (S7 fix round 1 item 18 renamed
`_lead_time_ticks()` → `_detection_latency_ticks()` and the metrics keys to
`mean_detection_latency_ticks`/`median_detection_latency_ticks` for exactly this reason): the value
is always measured in ticks *after* attack onset (≥0), never before — this detector reacts to an
attack already in progress rather than predicting one, which is the correct framing for a
telemetry-anomaly detector (contrast with the weather/grid precursor signals' hours-*ahead* lead
times, where "lead time" correctly implies early warning).

## Figures

`sim/scripts/ml_make_figures.py` renders `docs/ml/figures/*.png` (300 dpi) + `*.pdf` from the
artifacts and each training script's cached test-set parquet (`sim/data/ml/test_cache/`), styled
with `sim/scripts/lumen_plot_style.py` (IBM Plex Sans, Lumen's tier/status/source colour tokens
from `web/styles/tokens.css`, OriginPro-style boxed axes/ticks from the `originpro-plots` skill).
Per-model figures (demand: 7-day actual vs 1-step p50 with p10-p90 band + seasonal-naive overlay,
1-step MAPE by hour of day, feature importance, plus the honest real-72h-horizon MAPE curve added
in the fix round, item 7; PV: predicted vs proxy target over a week with cloud cover overlaid +
scatter with R²; EV: predicted vs simulated per fleet type, weekday vs weekend; cyber: score
timeline with shaded attack window + thresholds, precision-recall curve, detection-latency
histogram) plus one 2×3, 16:9 summary dashboard for a slide. Run
`python sim/scripts/ml_make_figures.py` after any retrain to refresh them.

**Captions:**

- `docs/ml/figures/demand_forecaster.png` — now a 2×2 grid (S7 fix round 1 item 8: the original
  1×3 layout mislabelled panel (b) and had no real-horizon number at all). (a) last 7 test days,
  actual national consumption vs the 1-step model's p50 with p10-p90 band, overlaid with the
  seasonal-naive baseline; (b) **1-step** MAPE by hour of day across the full test set (this is
  hour-of-day, *not* forecast-horizon hour — do not read it as a horizon-accuracy curve); (c)
  LightGBM split-count feature importance (p50 model); (d) **new** — real 72h-horizon MAPE by
  hours-ahead, from `ml_eval_demand_horizon.py`'s climatological-proxy evaluation against real
  held-out actuals (overall 15.1 %) — this is the panel that answers "how accurate is
  `GET /forecasts/{city}` actually," not (a)-(c).
- `docs/ml/figures/pv_forecaster.png` — (a) last test week, predicted vs the synthetic clear-sky ×
  cloud proxy target, with cloud cover (%) on the right axis; (b) scatter of predicted vs target
  over a 3,000-point test sample, R² = 0.999 (near-determinism from the radiation input feature,
  not forecast skill — see Limitations).
- `docs/ml/figures/ev_availability_forecaster.png` — mean predicted vs simulated plug-in share by
  hour of day, one line pair per fleet type, split into (a) weekday and (b) weekend panels.
- `docs/ml/figures/cyber_anomaly_detector.png` — (a) anomaly-score timeline for one held-out attack
  run (command-flood/false-readings/frozen-telemetry, whichever was injected), attack window
  shaded, the four `security_cyber_indicator` thresholds drawn; (b) tick-level precision-recall
  curve with the operating threshold (0.7) marked; (c) histogram of detection latency (ticks
  after attack onset, never before) across all 30 detected attack runs.
- `docs/ml/figures/summary_dashboard.png` — one-slide, 16:9 rollup, 2×3 grid: demand (headline now
  shows both the 72h and 1-step MAPE), PV, EV availability, cyber score timeline, and a text panel
  of the same headline numbers with their units and honesty caveats (item 8); the sixth cell is
  intentionally blank (five models, six-panel grid). Every panel carries an axis label with its
  unit — a slide with no separate legend key must still be readable on its own (item 8).

## How to retrain

1. On the laptop (`lumen` env): `python sim/scripts/ml_generate_fleet_logs.py` and
   `python sim/scripts/ml_generate_telemetry.py`, then
   `scp sim/data/ml/{fleet_logs,telemetry_runs}.parquet base.hpc.taltech.ee:~/Tehnopol/data/sim/`.
2. On the cluster: `mkdir -p ~/Tehnopol/logs && cd ~/Tehnopol/logs && sbatch ~/Tehnopol/jobs/pull_data.sbatch`
   (no-op if cached; `--force` to refetch), then, from the same `~/Tehnopol/logs` directory,
   `sbatch ~/Tehnopol/jobs/train_{demand,pv,ev_availability,cyber_iforest}.sbatch` (S7 fix round 1
   discovery: `#SBATCH` directives do **not** expand `$HOME` — none of the `.sbatch` files use
   `--chdir` any more; `cd` there yourself before `sbatch`, or job output/logs land wherever the
   shell happened to be).
3. `scp "base.hpc.taltech.ee:~/Tehnopol/models/*.pkl" "base.hpc.taltech.ee:~/Tehnopol/models/*.json" sim/models/`
   and `scp "base.hpc.taltech.ee:~/Tehnopol/models/*_test_cache.parquet" sim/data/ml/test_cache/`, then
   **`python -c "from lumen_sim.ml import loader; loader.write_manifest()"`** — required, not
   optional: `ml.loader` refuses to load any `.pkl` with no manifest entry or a mismatched sha256
   (item 4), so a retrain without this step leaves every model silently falling back to heuristics.
4. `python sim/scripts/ml_eval_demand_horizon.py` — the honest 72h-horizon demand metric (item 7);
   writes `sim/models/demand_lgbm_horizon_metrics.json` and
   `sim/data/ml/test_cache/demand_lgbm_horizon_cache.parquet`, both consumed by step 5.
5. `python sim/scripts/ml_make_figures.py` to refresh `docs/ml/figures/`.
6. `pytest sim/tests -q` (both with `sim/models/` present and temporarily renamed away).

## Honest limitations

- **Demand quantile coverage is miscalibrated** (51 % actual vs 80 % nominal p10-p90 band) — the
  three quantile boosters were fit independently, not jointly or conformally calibrated; the band
  is too narrow. Fine for a demo visual, not for anything safety-critical.
- **Demand forecaster's inference-time weather/lag features are climatological, not live** — no
  forecast weather feed or load-history store is wired into `ml.forecast` yet
  (`forecast.py`'s module docstring documents this precisely); the model's *response surface*
  (learned from real 3-year history) is real, but the features fed to it at inference time for the
  demo are a smooth seasonal proxy, not today's actual forecast/history. Swapping in
  `data.weather.fetch()`'s real grid forecast is the natural next step; the feature contract does
  not change.
- **National→Tallinn scaling (0.30) is an assumption, not measured** — Elering's API has no
  per-city breakdown.
- **PV target is a synthetic physics proxy, not metered production** — R² = 0.999 reflects the
  target's near-determinism from one input feature, not forecast skill against reality.
- **EV availability is synthetic-to-synthetic** — trained on the simulator's own generated logs,
  so it mainly validates the pipeline, not real fleet behaviour.
- **Cyber anomaly detector is trained and evaluated entirely on synthetic telemetry** — the engine
  has no real telemetry-feature pipeline to source features from yet; tick-level recall (0.51) is
  materially lower than run-level recall (100 %), so a single-tick score should not be trusted in
  isolation — the precursor state machine's own hysteresis (`state_machine.py`) is what should
  actually gate an escalation, not a bare threshold crossing.
- **RL fallback dispatch policy and LSTM benchmark were skipped** (brief: "skip if time-constrained
  and everything above is done") — not attempted this session.
- **The MILP demand-growth hook and PV forecast hook only activate when a caller explicitly sets
  `use_ml_forecast=True`** — off by default, and nothing in this repo's scenario-building code
  (`scenarios/assets.py.build_milp_controller`) opts in, so every existing quoted KPI is unaffected.
  Turning it on is a deliberate choice for a future worker, not automatic just because
  `sim/models/` is populated.
- **`GET /forecasts/{city_id}` is rate-limited and bounds-checked** (`horizon_h` `Query(ge=1, le=168)`,
  `Depends(rate_limit)`, item 5) — `horizon_h=0` or `horizon_h=169` now returns 422, not a 500 from
  an unguarded list index.
- **Artifact loading is manifest-gated** (item 4, see the top of this doc) — a `.pkl` copied in
  without a matching `sim/models/manifest.json` entry, or one that's been modified since, is
  treated as absent, not loaded and trusted blindly.

## Cluster jobs (docs/HPC.md addendum)

`~/Tehnopol/env`: conda env, python 3.12, lightgbm 4.7.0, scikit-learn 1.9.1, pandas 2.3.3 (see the
pandas-version correction above), pyarrow, httpx, numpy — created once, reused by every job.

Initial run:

```
$ sacct --format=JobID,JobName,Partition,Elapsed,State -X
JobID       JobName                    Partition  Elapsed   State
966221      lumen-pull-data            short      00:00:11  COMPLETED
966226      lumen-train-demand         short      00:00:09  COMPLETED
966227      lumen-train-pv             short      00:00:07  COMPLETED
966228      lumen-train-ev-availability short     00:00:06  COMPLETED
966229      lumen-train-cyber-iforest  short      00:00:08  COMPLETED
```

**S7 fix round 1 retrain** (items 6, 15, 18 needed new artifacts — corrected `subsample_freq`,
honest docstrings, `versions` dict embedded in each pickle):

```
$ sacct --format=JobID,JobName,Partition,Elapsed,State -X
JobID       JobName                    Partition  Elapsed   State
966242      lumen-train-demand         short      00:00:07  COMPLETED
966243      lumen-train-pv             short      00:00:05  COMPLETED
966244      lumen-train-ev-availability short     00:00:05  COMPLETED
966245      lumen-train-cyber-iforest  short      00:00:06  COMPLETED
```

**`$HOME` does not expand inside `#SBATCH` directives** — discovered empirically during this fix
round: an earlier `.sbatch` used `#SBATCH --chdir=$HOME/Tehnopol/logs`, and SLURM created a job
whose working directory was a literal directory named `$HOME` (verified, then removed:
`rm -rf "/gpfs/mariana/home/tayyab/\$HOME"`). `$HOME` and other shell variables only expand in the
*bash script body* of an `.sbatch` file, never in its `#SBATCH ...` header lines. All five
`.sbatch` files now drop `--chdir` entirely and rely on the caller having already `cd`'d into
`~/Tehnopol/logs` (see "How to retrain" step 2's submission convention above).

All nine jobs across both runs completed in under a minute and a half of cluster wall time total
(LightGBM/IsolationForest on this data volume is fast; no GPU was needed).
