"""S7 deliverable 5: IsolationForest cyber anomaly detector, trained on the cluster only
(docs/HPC.md). Trained on **normal-run ticks only** (unsupervised, matching the brief); evaluated
on the held-out mix of normal and injected-attack runs for precision/recall/lead time.

Reads `~/Tehnopol/data/sim/telemetry_runs.parquet` (scp'd up from the laptop's
`sim/data/ml/telemetry_runs.parquet`, produced by `sim/scripts/ml_generate_telemetry.py` --
synthetic SCADA/telemetry features, documented in that script's docstring and in docs/ML.md).
Writes `~/Tehnopol/models/cyber_iforest.pkl` + `..._metrics.json`.

Score contract: `IsolationForest.score_samples` is negated and min-max-normalised per this
training run's own score distribution into a 0-1 "how anomalous" score (`anomaly.py`'s contract),
0 = most normal, 1 = most anomalous in the fitted distribution -- higher is worse, matching
`security_cyber_indicator`'s "above" direction in `risk/signals.py`.
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest

DATA_ROOT = Path.home() / "Tehnopol" / "data"
MODELS_ROOT = Path.home() / "Tehnopol" / "models"
FEATURE_COLS = ["reading_delta", "command_rate", "staleness_s", "freq_jitter_hz", "residual"]
TEST_RUN_FRACTION = 0.3
DETECTION_THRESHOLD = 0.7  # matches SIGNAL_SPECS["security_cyber_indicator"]'s READINESS threshold
# Inert for us (S7 fix round 1, item 18): `contamination` only shifts `IsolationForest`'s own
# `offset_`, used by `.predict()`/`.decision_function()` -- we call `.score_samples()` directly and
# do our own min-max normalisation + thresholding, so this value has no effect on any metric below.
# Left at scikit-learn's own "expect ~5% anomalies" documentation default rather than removed, so a
# future switch to `.predict()` doesn't silently pick up an unconsidered value.
CONTAMINATION = 0.05


def _raw_to_unit_score(raw_scores: np.ndarray, lo: float, hi: float) -> np.ndarray:
    anomaly = -raw_scores  # IsolationForest: lower score_samples = more anomalous
    return np.clip((anomaly - lo) / max(hi - lo, 1e-9), 0.0, 1.0)


def _detection_latency_ticks(run: pd.DataFrame, scores: np.ndarray, threshold: float) -> float | None:
    """Ticks after `attack_onset_tick` before the score first crosses `threshold`; `None` if it
    never does within this run. Always >= 0 by construction (`above` is filtered to `>= onset`) --
    this detector reacts to an attack already in progress, it does not predict one in advance."""
    onset = int(run["attack_onset_tick"].iloc[0])
    if onset < 0:
        return None
    above = np.where(scores >= threshold)[0]
    above = above[above >= onset]
    if len(above) == 0:
        return None
    return float(above[0] - onset)


def main() -> None:
    df = pd.read_parquet(DATA_ROOT / "sim" / "telemetry_runs.parquet")
    run_ids = sorted(df["run_id"].unique())
    rng = np.random.default_rng(0)
    rng.shuffle(run_ids)
    n_test = int(len(run_ids) * TEST_RUN_FRACTION)
    test_ids, train_ids = set(run_ids[:n_test]), set(run_ids[n_test:])

    # train on normal ticks from the training runs only (unsupervised, per the brief).
    train_df = df[df["run_id"].isin(train_ids) & ~df["is_attack"]]
    model = IsolationForest(
        n_estimators=200, contamination=CONTAMINATION, random_state=0, n_jobs=-1
    )
    model.fit(train_df[FEATURE_COLS])

    train_raw = model.score_samples(train_df[FEATURE_COLS])
    lo, hi = float((-train_raw).min()), float((-train_raw).max())

    test_df = df[df["run_id"].isin(test_ids)].copy()
    test_raw = model.score_samples(test_df[FEATURE_COLS])
    test_df["score"] = _raw_to_unit_score(test_raw, lo, hi)

    predicted_attack = test_df["score"] >= DETECTION_THRESHOLD
    actual_attack = test_df["is_attack"]
    tp = int((predicted_attack & actual_attack).sum())
    fp = int((predicted_attack & ~actual_attack).sum())
    fn = int((~predicted_attack & actual_attack).sum())
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0

    latencies = []
    for _run_id, run in test_df.groupby("run_id"):
        if int(run["attack_onset_tick"].iloc[0]) < 0:
            continue
        latency = _detection_latency_ticks(run, run["score"].to_numpy(), DETECTION_THRESHOLD)
        if latency is not None:
            latencies.append(latency)

    metrics = {
        "n_train_runs": len(train_ids), "n_test_runs": len(test_ids),
        "n_train_ticks_normal": int(len(train_df)),
        "detection_threshold": DETECTION_THRESHOLD,
        "precision": precision, "recall": recall,
        "f1": (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0,
        "tp": tp, "fp": fp, "fn": fn,
        "tn": int((~predicted_attack & ~actual_attack).sum()),
        "attack_runs_detected": int(len(latencies)),
        "attack_runs_total": int(test_df.loc[test_df["is_attack"], "run_id"].nunique()),
        "mean_detection_latency_ticks": float(np.mean(latencies)) if latencies else None,
        "median_detection_latency_ticks": float(np.median(latencies)) if latencies else None,
        "score_normalisation": {"raw_score_lo": lo, "raw_score_hi": hi},
    }

    MODELS_ROOT.mkdir(parents=True, exist_ok=True)
    versions = {"sklearn": sklearn.__version__}
    with open(MODELS_ROOT / "cyber_iforest.pkl", "wb") as f:
        pickle.dump(
            {"model": model, "feature_cols": FEATURE_COLS, "score_lo": lo, "score_hi": hi,
             "versions": versions},
            f,
        )
    with open(MODELS_ROOT / "cyber_iforest_metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)
    test_df.to_parquet(MODELS_ROOT / "cyber_iforest_test_cache.parquet")

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
