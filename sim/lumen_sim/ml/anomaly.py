"""S7 deliverable 6: `score()` -- the cyber anomaly detector's inference entry point. Feeds
`risk.signals.security_cyber_indicator` (`thresholds` there already assume a 0-1 "above is worse"
score, matching this function's contract exactly, docs/ML.md).

No telemetry-feature pipeline exists in the engine yet (`engine/degraded.py` tracks which cells
lost SCADA, not a feature vector) -- callers build the five-feature dict themselves (from real
telemetry once it exists, or from `sim/scripts/ml_generate_telemetry.py`'s synthetic generator for
now, see that script's docstring). `score()` itself only needs the feature dict and the artifact.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from lumen_sim.ml import loader

# Same 5 keys `train_cyber_iforest.py.FEATURE_COLS` was trained on.
FEATURE_KEYS = ("reading_delta", "command_rate", "staleness_s", "freq_jitter_hz", "residual")

# A quiet, "everything nominal" reading -- the fallback's baseline when no artifact is present.
_NOMINAL_FEATURES = {
    "reading_delta": 0.8, "command_rate": 1.2, "staleness_s": 12.0, "freq_jitter_hz": 0.02, "residual": 0.15,
}


def score(features: dict[str, float]) -> float:
    """0-1 anomaly score for one tick's telemetry feature dict; higher = more anomalous, matching
    `security_cyber_indicator`'s "above" direction. Missing keys fall back to `_NOMINAL_FEATURES`.

    Fallback (no `cyber_iforest.pkl`): a fixed-weight z-score-style heuristic against
    `_NOMINAL_FEATURES`, clipped to 0-1 -- crude but keeps `security_cyber_indicator` reactive to
    an obviously-wrong feed (e.g. a command-flood test) even before any HPC training job has run.
    """
    bundle = loader.load_cyber()
    row = {key: features.get(key, _NOMINAL_FEATURES[key]) for key in FEATURE_KEYS}

    if bundle is None:
        deviations = [
            abs(value - _NOMINAL_FEATURES[key]) / max(_NOMINAL_FEATURES[key], 1e-6)
            for key, value in row.items()
        ]
        return float(np.clip(max(deviations) / 5.0, 0.0, 1.0))

    # S7 fix round 1 item 11: reindex to the artifact's own `feature_cols` (as `forecast.py` does),
    # not the local `FEATURE_KEYS` tuple's order -- guards against the two ever drifting apart.
    feature_cols = bundle["feature_cols"]
    assert set(feature_cols) == set(FEATURE_KEYS), (
        f"cyber_iforest.pkl feature_cols {feature_cols} != anomaly.FEATURE_KEYS {FEATURE_KEYS}"
    )
    x = pd.DataFrame([row])[feature_cols]
    raw = bundle["model"].score_samples(x)[0]
    anomaly = -raw
    lo, hi = bundle["score_lo"], bundle["score_hi"]
    return float(np.clip((anomaly - lo) / max(hi - lo, 1e-9), 0.0, 1.0))
