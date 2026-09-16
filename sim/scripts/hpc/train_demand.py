"""S7 deliverable 2: LightGBM demand forecaster, trained on the cluster only (docs/HPC.md).

Target: Elering system consumption (MW), one-step-ahead (features include the *actual* 24h/168h
lagged load from history). Features: hour, weekday, holiday flag, temperature, heating-degree lag,
wind, radiation, lagged load (24h, 168h). Time-based split: last 6 months = test.

Reads `~/Tehnopol/data/{elering,open-meteo}/*.parquet` (S7 deliverable 1). Writes
`~/Tehnopol/models/demand_lgbm.pkl` + `~/Tehnopol/models/demand_lgbm_metrics.json`.

Three quantile boosters (p10/p50/p90, LightGBM `objective="quantile"`) share one feature set so
`ml.forecast.demand_band()` can return a real uncertainty band, not just a point forecast -- the
inference module's contract (S7 deliverable 6) is p10/p50/p90.

**What this script measures vs what `/forecasts` serves (S7 fix round 1, item 7):** the metrics
below are 1-step-ahead with the *real* historical 24h/168h lags -- they show what the trained
response surface can do, not what the product outputs. `ml.forecast.demand_band()` (the code path
`GET /forecasts/{city}` actually calls) predicts all `horizon_h` hours independently from
*climatological* lag/weather proxies, not a recursive rollout of the model's own prior
predictions and not real history -- there is no live weather-forecast or load-history feed wired
in yet (`forecast.py`'s own docstring says so). The measured 72h-horizon MAPE that reflects the
real `/forecasts` output is in `demand_lgbm_horizon_metrics.json`
(`sim/scripts/ml_eval_demand_horizon.py`, run after this script and after artifacts are pulled
back to the laptop) -- **that** number, not this file's 1-step MAPE, is the honest headline.
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

DATA_ROOT = Path.home() / "Tehnopol" / "data"
MODELS_ROOT = Path.home() / "Tehnopol" / "models"
TEST_MONTHS = 6
HOLIDAYS_MD = {(1, 1), (2, 24), (5, 1), (6, 23), (6, 24), (8, 20), (12, 24), (12, 25), (12, 26)}

FEATURE_COLS = [
    "hour", "weekday", "is_holiday", "temperature_2m", "heating_degree", "wind_speed_10m",
    "shortwave_radiation", "load_lag_24h", "load_lag_168h",
]


def _load_frame() -> pd.DataFrame:
    elering = pd.read_parquet(DATA_ROOT / "elering" / "system_price_hourly.parquet")
    weather = pd.read_parquet(DATA_ROOT / "open-meteo" / "tallinn_hourly.parquet")
    df = elering.join(weather, how="inner").dropna(subset=["consumption_mw", "temperature_2m"])
    df = df.sort_index()
    df["hour"] = df.index.hour
    df["weekday"] = df.index.weekday
    df["is_holiday"] = [(t.month, t.day) in HOLIDAYS_MD for t in df.index]
    df["heating_degree"] = np.clip(18.0 - df["temperature_2m"], 0.0, None)
    df["load_lag_24h"] = df["consumption_mw"].shift(24)
    df["load_lag_168h"] = df["consumption_mw"].shift(168)
    return df.dropna(subset=["load_lag_24h", "load_lag_168h"])


def _split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    cutoff = df.index.max() - pd.DateOffset(months=TEST_MONTHS)
    return df[df.index < cutoff], df[df.index >= cutoff]


def _seasonal_naive(test: pd.DataFrame) -> np.ndarray:
    """Baseline: this hour's load = the same hour 168h (one week) ago."""
    return test["load_lag_168h"].to_numpy()


def _mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    mask = y_true != 0
    return float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])) * 100)


def _mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


QUANTILES = {"p10": 0.1, "p50": 0.5, "p90": 0.9}


def main() -> None:
    df = _load_frame()
    train, test = _split(df)
    x_train, y_train = train[FEATURE_COLS], train["consumption_mw"]
    x_test, y_test = test[FEATURE_COLS], test["consumption_mw"]

    models: dict[str, lgb.LGBMRegressor] = {}
    preds: dict[str, np.ndarray] = {}
    for name, alpha in QUANTILES.items():
        model = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha,
            n_estimators=400, learning_rate=0.05, num_leaves=31, min_child_samples=20,
            subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=0,
        )
        model.fit(x_train, y_train)
        models[name] = model
        preds[name] = model.predict(x_test)

    y_naive = _seasonal_naive(test)
    p50 = preds["p50"]

    metrics = {
        "n_train": int(len(train)), "n_test": int(len(test)),
        "test_start": str(test.index.min()), "test_end": str(test.index.max()),
        "model_p50": {"mape_pct": _mape(y_test.to_numpy(), p50), "mae_mw": _mae(y_test.to_numpy(), p50)},
        "seasonal_naive_baseline": {
            "mape_pct": _mape(y_test.to_numpy(), y_naive), "mae_mw": _mae(y_test.to_numpy(), y_naive),
        },
        "pinball_loss": {
            name: float(np.mean(np.maximum(alpha * (y_test.to_numpy() - preds[name]),
                                            (alpha - 1) * (y_test.to_numpy() - preds[name]))))
            for name, alpha in QUANTILES.items()
        },
        "coverage_p10_p90_pct": float(
            np.mean((y_test.to_numpy() >= preds["p10"]) & (y_test.to_numpy() <= preds["p90"])) * 100
        ),
        "feature_importance": dict(
            zip(FEATURE_COLS, [int(v) for v in models["p50"].feature_importances_], strict=True)
        ),
    }

    MODELS_ROOT.mkdir(parents=True, exist_ok=True)
    versions = {"lightgbm": lgb.__version__}
    with open(MODELS_ROOT / "demand_lgbm.pkl", "wb") as f:
        pickle.dump({"models": models, "feature_cols": FEATURE_COLS, "versions": versions}, f)
    with open(MODELS_ROOT / "demand_lgbm_metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)

    # cache a slice of test predictions for docs/ML.md figures (S7 addendum item 8).
    cache = test[["consumption_mw"]].copy()
    cache["p10_mw"] = preds["p10"]
    cache["p50_mw"] = preds["p50"]
    cache["p90_mw"] = preds["p90"]
    cache["naive_mw"] = y_naive
    cache.to_parquet(MODELS_ROOT / "demand_lgbm_test_cache.parquet")

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
