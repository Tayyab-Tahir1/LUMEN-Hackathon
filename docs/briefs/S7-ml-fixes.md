# S7 ML fix round 1 — worker `lumen-s7-ml` (Opus review + supervisor figure check, 2026-09-16)

Verified on the supervisor's machine unless stated. Fix all; tests first for each behavioural change.

## CRITICAL
1. **The MILP hook silently changes every dispatch result.** `optim/controller.py:165-196`: with
   `sim/models/demand_lgbm.pkl` present, the same 16-tick blackout gives T0 served 2077.6 vs 1335.6 kWh,
   survival 2.75 vs 2.25 h; 10 of 17 KPI keys differ, no test asserts either side. Add
   `use_ml_forecast: bool = False` to `MilpController`, opt-in explicitly (`scenarios/assets.py:132` stays
   off by default; the API may enable it via a query/env flag `LUMEN_ML_FORECAST=1`). Add a test that
   asserts KPIs are identical with and without artifacts when the flag is off, and a second one that the flag
   on changes the projection only.
2. **Unbounded growth ratio** `controller.py:191-193`: clamp `ratio` to [0.5, 1.5] and bail out (no scaling)
   if `min(band.p50_mw) <= 0`. Test with a fake band containing a negative value.
3. **Corrupt / incompatible artifact raises** `ml/loader.py:59-63`: wrap the unpickle in
   `try/except Exception` → `logger.warning` + `None`; also catch `ModuleNotFoundError`. Test with a truncated
   pickle: `demand_band` must return the fallback, `/forecasts` must return 200 with `demand_source="fallback"`.
4. **Pickle integrity**: write `sim/models/manifest.json` with sha256 per artifact (from `_artifact_info`);
   `_load_pickle` refuses (warning + None) any file whose digest is missing or mismatched. Test both.

## HIGH
5. `GET /forecasts/{city}` `routes_misc.py:137-139`: `horizon_h: int = Query(72, ge=1, le=168)`; add
   `dependencies=[Depends(rate_limit)]`; coerce `start` to UTC. Verified today: `horizon_h=0` → 500,
   `horizon_h=100000` → 21 MB body. Add a TestClient test including the 422 cases.
6. Versions: `docs/ML.md:50-51` claims pandas 3.0.3; the env has 2.3.3. Fix the doc. Declare
   `lightgbm==4.7.0`, `scikit-learn==1.9.1` in `sim/pyproject.toml`. Store `{"lightgbm", "sklearn"}` versions in
   each bundle and warn on mismatch at load.
7. Honesty: the "recursive 72-step rollout" in `docs/ML.md:55-58` and `train_demand.py:14-20` is not
   implemented (`forecast.py:101-123` predicts 72 independent hours with climatological lags). Delete the
   claim; label the MAPE table "1-step-ahead with actual lags, not the 72 h product served by /forecasts", and
   add a measured 72 h-horizon MAPE (roll the real test set forward the way inference does) so the headline is a
   number the product actually achieves. Then regenerate the figures.
8. Figure titles/labels (`ml_make_figures.py`): panel (b) is MAPE by **hour of day**, not horizon — retitle,
   and add a real MAPE-by-horizon panel (1–72 h) from item 7. Summary dashboard: every panel needs axis labels
   with units (MW, kW/kWp, share 0–1, anomaly score, hour); EV panel x-label "hour of day"; keep the 16:9 size.
9. `cyber_signal_from_telemetry` `risk/signals.py:164-175` is dead code: wire it into the tick loop (feature
   vector from the telemetry the stepper already has, behind the same graceful-absence loader) with a test that
   an injected-attack run raises `security_cyber_indicator`, or delete it and soften `docs/ML.md:135`.
   Preferred: wire it — the cyber precursor is a pitch point.
10. `controller.py:189-190` scales `essential_kw` of CRITICAL tiers, moving the life-safety floor. Apply the
    ratio to `comfort_kw` only (or skip `CRITICAL_TIERS`).

## MEDIUM
11. `ml/anomaly.py:45`: reindex to `bundle["feature_cols"]` and assert set equality, as forecast.py does.
12. `subsample=0.8` without `subsample_freq` is a no-op in LightGBM (three train scripts): add
    `subsample_freq=1` or drop it.
13. `loader.py:30-31` docstring vs reality: either add `artifacts: {name: sha}` to `ForecastResponse` or fix
    the docstring (prefer adding it — provenance in the API is useful on stage).
14. Tests for `/forecasts`, `_apply_ml_demand_growth`, the cyber signal and the corrupt-artifact path
    (covered by items 1, 3, 5, 9 if done as told).
15. `docs/ML.md` §3: state plainly that the EV model reconstructs the same curve the fallback uses, so it
    cannot beat the fallback; it is a pipeline demonstration until real plug-in data exists.
16. `train_cyber_iforest.py:43-47`: rename to `mean_detection_latency_ticks`, drop the "negative = early"
    comment.
17. `sim/scripts/hpc/*.sbatch`: use `$HOME/Tehnopol/...`, `mkdir -p` the log dir.
18. `train_cyber_iforest.py:61` `contamination=0.05`: remove or comment that it is inert.
LOW: `train_demand.py:121` top-level import; `controller.py:288` comment that `capacity_kw` is treated as kWp;
`docs/ML.md:199` reviewer instruction must say the KPIs are identical only with the flag off.

## DoD for this round
`pytest sim/tests -q` green with and without `sim/models/`, `ruff check sim`, regenerated figures in
`docs/ml/figures/`, updated `docs/ML.md` metrics (incl. the new 72 h MAPE), `curl` of `/forecasts/tallinn`
and of `?horizon_h=0` (422). Reply with outputs and the new metrics table.
