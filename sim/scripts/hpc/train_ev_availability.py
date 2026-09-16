"""S7 deliverable 4: LightGBM EV plug-in-availability forecaster per fleet type, trained on the
cluster only (docs/HPC.md). Target and features are entirely synthetic-to-synthetic (docs/ML.md
says so plainly): trained on `sim/scripts/ml_generate_fleet_logs.py`'s simulator-derived logs, not
any metered fleet telemetry (none exists).

Reads `~/Tehnopol/data/sim/fleet_logs.parquet` (scp'd up from the laptop's
`sim/data/ml/fleet_logs.parquet`, see docs/ML.md "how to retrain"). One LightGBM regressor per
fleet type sharing a feature set: hour, weekday, is_weekend, is_holiday, temperature.
Writes `~/Tehnopol/models/ev_availability_lgbm.pkl` + `..._metrics.json`.

**Honesty note (S7 fix round 1, item 15):** the training target *is* the same deterministic
`*_AVAILABILITY_BY_HOUR` curve `ml.forecast.ev_availability`'s no-artifact fallback already
returns, plus documented weekday/holiday/temperature perturbations this model then has to learn
back. It cannot beat that fallback in any way that matters -- there is no real fleet to be more
accurate about. This is a pipeline demonstration (data -> HPC training -> artifact -> inference ->
graceful fallback, all wired and tested) until real plug-in telemetry exists to train on.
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
TEST_FRACTION = 0.2  # last 20% of the (synthetic) timeline per fleet type
FEATURE_COLS = ["hour", "weekday", "is_weekend", "is_holiday", "temperature_c"]


def _mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


def main() -> None:
    df = pd.read_parquet(DATA_ROOT / "sim" / "fleet_logs.parquet")
    models: dict[str, lgb.LGBMRegressor] = {}
    metrics: dict[str, dict] = {}
    caches = []

    for fleet_type, group in df.groupby("fleet_type"):
        group = group.sort_values("time")
        cutoff = int(len(group) * (1 - TEST_FRACTION))
        train, test = group.iloc[:cutoff], group.iloc[cutoff:]

        model = lgb.LGBMRegressor(
            n_estimators=250, learning_rate=0.05, num_leaves=15, min_child_samples=20,
            subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=0,
        )
        model.fit(train[FEATURE_COLS], train["plugged_in_share"])
        y_pred = np.clip(model.predict(test[FEATURE_COLS]), 0.0, 1.0)
        y_true = test["plugged_in_share"].to_numpy()

        models[fleet_type] = model
        metrics[fleet_type] = {
            "n_train": int(len(train)), "n_test": int(len(test)),
            "mae": _mae(y_true, y_pred),
            "mae_weekday": _mae(
                y_true[~test["is_weekend"].to_numpy()], y_pred[~test["is_weekend"].to_numpy()]
            ),
            "mae_weekend": _mae(
                y_true[test["is_weekend"].to_numpy()], y_pred[test["is_weekend"].to_numpy()]
            ),
        }
        cache = test[["time", "plugged_in_share", "is_weekend"]].copy()
        cache["fleet_type"] = fleet_type
        cache["pred_share"] = y_pred
        caches.append(cache)

    MODELS_ROOT.mkdir(parents=True, exist_ok=True)
    with open(MODELS_ROOT / "ev_availability_lgbm.pkl", "wb") as f:
        pickle.dump(
            {"models": models, "feature_cols": FEATURE_COLS, "versions": {"lightgbm": lgb.__version__}}, f
        )
    with open(MODELS_ROOT / "ev_availability_lgbm_metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)
    pd.concat(caches, ignore_index=True).to_parquet(MODELS_ROOT / "ev_availability_lgbm_test_cache.parquet")

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
