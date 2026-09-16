"""S7 deliverable 3: LightGBM PV forecaster, trained on the cluster only (docs/HPC.md).

No metered PV exists for Tallinn (`scenarios/assets.py`/`domain/ders.py` has no PV fixture yet,
and Elering's `solar_energy_production` is a national aggregate, not a per-kWp yield). Target is
therefore a **documented synthetic clear-sky x cloud proxy**, not a measured series: a simplified
single-diode-free PV performance-ratio model over Open-Meteo's own `shortwave_radiation`
(W/m^2, plane-of-array proxy) and `temperature_2m` (source: Open-Meteo archive, same file S7
deliverable 1 already pulled) --

    kw_per_kwp = clip(radiation / 1000, 0, 1.2) * PERFORMANCE_RATIO * temp_derate(temperature_c)

This makes the forecaster's job "predict the PV proxy from forecast-available weather features"
(radiation, hour, day-of-year, temperature -- all present in Open-Meteo's *forecast* API too, so
the same feature set works at inference against forecast, not just archive, data); the target
itself is a physics-flavoured stand-in, not ground truth, and docs/ML.md says so plainly.

Reads `~/Tehnopol/data/open-meteo/tallinn_hourly.parquet`. Writes
`~/Tehnopol/models/pv_lgbm.pkl` + `~/Tehnopol/models/pv_lgbm_metrics.json`.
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

PERFORMANCE_RATIO = 0.8  # typical crystalline-silicon system PR, documented assumption
STC_IRRADIANCE_W_M2 = 1000.0
TEMP_COEFF_PCT_PER_C = -0.4  # % power loss per degC above 25C, typical c-Si datasheet value
REFERENCE_CELL_TEMP_C = 25.0
FEATURE_COLS = ["shortwave_radiation", "cloud_cover", "temperature_2m", "hour", "day_of_year"]


def _temp_derate(temperature_c: pd.Series) -> pd.Series:
    cell_temp_c = temperature_c + 25.0  # crude NOCT-style cell-temp offset over ambient
    return 1.0 + TEMP_COEFF_PCT_PER_C / 100.0 * (cell_temp_c - REFERENCE_CELL_TEMP_C)


def _load_frame() -> pd.DataFrame:
    df = pd.read_parquet(DATA_ROOT / "open-meteo" / "tallinn_hourly.parquet").dropna(
        subset=["shortwave_radiation", "temperature_2m"]
    )
    df = df.sort_index()
    df["hour"] = df.index.hour
    df["day_of_year"] = df.index.dayofyear
    clear_sky_fraction = np.clip(df["shortwave_radiation"] / STC_IRRADIANCE_W_M2, 0.0, 1.2)
    df["pv_kw_per_kwp"] = np.clip(
        clear_sky_fraction * PERFORMANCE_RATIO * _temp_derate(df["temperature_2m"]), 0.0, None
    )
    return df


def _split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    cutoff = df.index.max() - pd.DateOffset(months=TEST_MONTHS)
    return df[df.index < cutoff], df[df.index >= cutoff]


def _mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    mask = y_true > 0.02  # exclude near-zero night-time targets, standard PV-MAPE convention
    return float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])) * 100)


def _mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


def main() -> None:
    df = _load_frame()
    train, test = _split(df)
    x_train, y_train = train[FEATURE_COLS], train["pv_kw_per_kwp"]
    x_test, y_test = test[FEATURE_COLS], test["pv_kw_per_kwp"]

    model = lgb.LGBMRegressor(
        n_estimators=300, learning_rate=0.05, num_leaves=31, min_child_samples=20,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=0,
    )
    model.fit(x_train, y_train)
    y_pred = np.clip(model.predict(x_test), 0.0, None)
    r2 = 1.0 - np.sum((y_test.to_numpy() - y_pred) ** 2) / np.sum(
        (y_test.to_numpy() - y_test.to_numpy().mean()) ** 2
    )

    metrics = {
        "n_train": int(len(train)), "n_test": int(len(test)),
        "mape_pct_daylight": _mape(y_test.to_numpy(), y_pred),
        "mae_kw_per_kwp": _mae(y_test.to_numpy(), y_pred),
        "r2": float(r2),
        "performance_ratio": PERFORMANCE_RATIO,
        "feature_importance": dict(
            zip(FEATURE_COLS, [int(v) for v in model.feature_importances_], strict=True)
        ),
    }

    MODELS_ROOT.mkdir(parents=True, exist_ok=True)
    with open(MODELS_ROOT / "pv_lgbm.pkl", "wb") as f:
        pickle.dump(
            {"model": model, "feature_cols": FEATURE_COLS, "versions": {"lightgbm": lgb.__version__}}, f
        )
    with open(MODELS_ROOT / "pv_lgbm_metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)

    cache = test[["pv_kw_per_kwp", "cloud_cover"]].copy()
    cache["pred_kw_per_kwp"] = y_pred
    cache.to_parquet(MODELS_ROOT / "pv_lgbm_test_cache.parquet")

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
