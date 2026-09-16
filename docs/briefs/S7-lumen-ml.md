# S7 brief — worker `lumen-s7-ml` (Sonnet) — forecasters + anomaly detector on the TalTech HPC

Read first: docs/PLAN.md §6.3, §6.11, §7; docs/HPC.md; docs/PROGRESS.md (S6 entry); docs/ENGINE.md
(ForecastWindow, `engine/state.py:78`); `sim/lumen_sim/data/elering.py`, `sim/lumen_sim/data/weather.py`
(existing fetchers + snapshot conventions), `sim/lumen_sim/risk/signals.py` (`security_cyber_indicator`),
`sim/lumen_sim/scenarios/assets.py` (EV fleet + availability curves), `sim/lumen_sim/optim/controller.py`
(`_project`, `_pv_forecast_kw`).

Rules: your write scope is `sim/lumen_sim/ml/` (new), `sim/models/` (new, artifacts < 50 MB each), `sim/scripts/ml_*`,
`sim/tests/test_ml_*.py`, `docs/ML.md` (new), `docs/HPC.md`, and the cluster folder `~/Tehnopol` on
`base.hpc.taltech.ee`. Integration hooks (one small edit each) are allowed in `engine/state.py`,
`optim/controller.py`, `risk/signals.py` and `api/routes_misc.py` — keep them additive and behind a loader that
falls back to today's synthetic curves when no artifact exists. A web worker (`lumen-s7-web`) edits `web/` and
`sim/lumen_sim/api/routes_citizen.py` in parallel: do not touch those. No commits. No new laptop Python deps
without asking me (LightGBM inference needs `lightgbm` in the `lumen` conda env — ask before installing; on the
cluster create `~/Tehnopol/env` per docs/HPC.md). Never train on the laptop; never put any key on the cluster;
the cluster has no OpenAI key and does not need one. Use the laptop's `lumen` env
(`/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python`) for tests and inference.

## Deliverables
1. **Data pull (on the cluster)**: `~/Tehnopol/jobs/pull_data.sbatch` (partition `short`) fetching
   ≥ 3 years of Elering hourly system data (consumption, production, price; the dashboard API used in
   `data/elering.py`) and the Open-Meteo archive API (`archive-api.open-meteo.com/v1/archive`) for Tallinn
   (temperature, wind, shortwave radiation, cloud cover, snow) to `~/Tehnopol/data/{elering,open-meteo}/*.parquet`.
   Cache; re-runs are no-ops.
2. **Demand forecaster** (LightGBM, `sim/models/demand_lgbm.pkl`): target Elering consumption MW, 72 h horizon
   (direct multi-output or recursive, your call, documented), features: hour, weekday, holiday flag, temperature,
   heating-degree lag, wind, radiation, lagged load (24 h, 168 h). Time-based split (last 6 months = test).
   Report MAPE and MAE vs a seasonal-naive baseline in docs/ML.md. Scale to district / cell shares with the
   existing synthetic load shares (document the assumption).
3. **PV forecaster** (LightGBM, `sim/models/pv_lgbm.pkl`): target kW per kWp; since no metered PV exists, train
   on a PVLib-style clear-sky × cloud model or Elering solar production normalised by installed capacity (state
   which, with the source). Features: radiation, cloud, temperature, hour, day-of-year.
4. **EV plug-in availability** (LightGBM, `sim/models/ev_availability_lgbm.pkl`): target share of the fleet
   plugged in per hour by fleet type (private / bus / van / taxi), trained on simulator-generated logs
   (`sim/scripts/ml_generate_fleet_logs.py` producing ≥ 1 year of hourly logs from the fleet model with weekday /
   temperature / holiday variation). Say clearly in docs/ML.md that this is synthetic-to-synthetic.
5. **Cyber anomaly detector** (IsolationForest, `sim/models/cyber_iforest.pkl`): features from simulator
   telemetry per tick (per-cell reading deltas, breaker-command rate, telemetry staleness, frequency jitter,
   reading/physics residuals), trained on normal runs, evaluated on runs with injected attacks (false readings,
   command floods, frozen telemetry). Report precision / recall / lead time. Output a 0–1 score that feeds
   `security_cyber_indicator` in the risk engine when the model is present.
6. **Inference module** `sim/lumen_sim/ml/`: `loader.py` (finds `sim/models/*.pkl`, versions, graceful
   absence), `forecast.py` (`demand_band(city, start, horizon) → p10/p50/p90`, `pv_kw_per_kwp(...)`,
   `ev_availability(fleet_type, ...)`), `anomaly.py` (`score(telemetry_features) → float`). Hooks: the MILP
   `ForecastWindow` uses the model bands when loaded; `GET /forecasts/{city}` returns the three bands for the
   console capacity-runway chart and the PWA PV card; the risk engine reads the anomaly score. Everything
   must work identically with `sim/models/` empty (tests for both paths).
7. **Jobs + docs**: all `.sbatch` files also committed under `sim/scripts/hpc/`; `docs/ML.md` (data, features,
   splits, metrics table, artifact list with sizes and hashes, how to retrain, honest limitations);
   docs/HPC.md updated with what actually ran (job ids, wall time).
Skip the RL policy and any LSTM unless everything above is done with time left; if you do an LSTM, it is a
benchmark row in docs/ML.md only.

## DoD
`pytest sim/tests -q` green (including with `sim/models/` temporarily renamed away), `ruff check sim`,
artifacts in `sim/models/` each < 50 MB, `GET /forecasts/tallinn` shown with curl, metrics table pasted,
`sacct` lines for the cluster jobs pasted. Reply to "Lumen supervisor fable" with outputs and remaining gaps.
Interim message only if blocked (e.g. cluster queue, API rate limits, missing package).

## Addendum (2026-09-16, from Tayyab) — performance figures for the team
8. **Figures** in `docs/ml/figures/` (PNG 300 dpi + PDF, matplotlib, Lumen design tokens from
   docs/design/README.md: IBM Plex Sans, tier / status colours, no p.u.; use the `originpro-plots` skill for a
   clean scientific style if it is available, otherwise a boxed-axes style with inward ticks). One figure per
   item, each with a caption in docs/ML.md:
   - demand: 7-day test-window overlay actual vs LightGBM p50 with the p10–p90 band and the seasonal-naive
     baseline; MAPE by horizon hour (1–72 h) as a line; feature importance bar chart.
   - PV: actual vs predicted kW/kWp for a clear and a cloudy week; scatter with R².
   - EV availability: predicted vs simulated plugged-in share per fleet type over one weekday and one weekend.
   - anomaly detector: score timeline of an attack run with the attack window shaded and the four
     `security_cyber_indicator` thresholds drawn; precision–recall curve; lead time distribution.
   - one summary dashboard figure (2×3 panels) that fits a slide at 16:9.
   Generate them from a single script `sim/scripts/ml_make_figures.py` that reads the artifacts + cached test
   data so the team can re-run it; list all figures with one-line captions in docs/ML.md.
