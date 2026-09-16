"""S7 fix round 1, item 7: the *honest* headline demand-forecaster metric -- MAPE at each hour of
a real 72 h horizon, produced by the exact code path `GET /forecasts/{city}` calls
(`ml.forecast.demand_band`, climatological lag/weather proxies), evaluated against real held-out
actuals. This is different from `train_demand.py`'s own metrics table, which is 1-step-ahead with
the *real* historical 24h/168h lags -- that number shows what the trained response surface can do,
not what the product outputs; do not headline it as the product's accuracy.

Reads `sim/data/ml/test_cache/demand_lgbm_test_cache.parquet` (the real held-out actuals,
national-scale MW, already on the laptop from `docs/ML.md`'s "how to retrain" step 3). Runs
`ml.forecast.demand_band` (inference only -- loads the pickled model, never trains) at anchor
points spaced through the test period, rolls each one 72h forward, and compares against the actual
values already in the cache. Writes `sim/models/demand_lgbm_horizon_metrics.json` and
`sim/data/ml/test_cache/demand_lgbm_horizon_cache.parquet` (one row per anchor x horizon-hour, for
`ml_make_figures.py`'s new MAPE-by-horizon panel).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from lumen_sim.ml import forecast as ml_forecast

REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = REPO_ROOT / "sim" / "data" / "ml" / "test_cache"
MODELS_DIR = REPO_ROOT / "sim" / "models"
HORIZON_H = 72
# one anchor per day of the test period, not every hour -- 24x cheaper, still ~180 anchors
ANCHOR_STRIDE_H = 24


def _mape(actual: np.ndarray, pred: np.ndarray) -> float:
    mask = actual != 0
    return float(np.mean(np.abs((actual[mask] - pred[mask]) / actual[mask])) * 100)


def main() -> None:
    cache = pd.read_parquet(CACHE_DIR / "demand_lgbm_test_cache.parquet").sort_index()
    actual_national = cache["consumption_mw"]

    anchors = actual_national.index[: -HORIZON_H : ANCHOR_STRIDE_H]
    rows = []
    for anchor in anchors:
        band = ml_forecast.demand_band(anchor.to_pydatetime(), horizon_h=HORIZON_H)
        pred_national = [p50 / ml_forecast.TALLINN_SHARE_OF_NATIONAL_LOAD for p50 in band.p50_mw]
        for h, (hour, pred) in enumerate(zip(band.hours, pred_national, strict=True), start=1):
            if hour not in actual_national.index:
                continue
            rows.append(
                {"anchor": anchor, "horizon_h": h, "hour": hour,
                 "actual_mw": actual_national.loc[hour], "pred_mw": pred}
            )

    result = pd.DataFrame(rows)
    result.to_parquet(CACHE_DIR / "demand_lgbm_horizon_cache.parquet")

    mape_by_horizon = result.groupby("horizon_h").apply(
        lambda g: _mape(g["actual_mw"].to_numpy(), g["pred_mw"].to_numpy()), include_groups=False
    )
    metrics = {
        "n_anchors": int(len(anchors)),
        "horizon_h": HORIZON_H,
        "anchor_stride_h": ANCHOR_STRIDE_H,
        "overall_mape_pct": _mape(result["actual_mw"].to_numpy(), result["pred_mw"].to_numpy()),
        "mape_pct_by_horizon_hour": {int(h): float(v) for h, v in mape_by_horizon.items()},
        "note": (
            "This is what GET /forecasts/{city} actually achieves (climatological lag/weather "
            "proxies, real held-out actuals), not the 1-step-ahead-with-real-lags number in "
            "demand_lgbm_metrics.json."
        ),
    }
    with open(MODELS_DIR / "demand_lgbm_horizon_metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)

    print(json.dumps({k: v for k, v in metrics.items() if k != "mape_pct_by_horizon_hour"}, indent=2))
    print(f"MAPE at h=1: {mape_by_horizon.iloc[0]:.1f}%, h=24: {mape_by_horizon.get(24, float('nan')):.1f}%, "
          f"h=72: {mape_by_horizon.get(72, float('nan')):.1f}%")


if __name__ == "__main__":
    main()
