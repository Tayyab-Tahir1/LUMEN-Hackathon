"""S7 deliverable 5 input: synthetic per-tick SCADA/telemetry feature logs for the cyber anomaly
detector, with injected attacks. The simulator (`lumen_sim.engine`) has no telemetry-feature
pipeline yet (`engine/degraded.py` only tracks which cells lost SCADA, not a feature vector), so
this script stands in for that missing instrumentation: a documented, synthetic-to-synthetic
telemetry model over five features named in docs/briefs/S7-lumen-ml.md --

- `reading_delta`: city-mean magnitude of tick-over-tick change in reported cell readings
- `command_rate`: breaker/setpoint commands issued per tick
- `staleness_s`: max seconds since a cell's telemetry last changed
- `freq_jitter_hz`: short-window std-dev of reported grid frequency
- `residual`: mismatch between a reported reading and its physics-consistent expectation

Runs on the laptop (synthetic generation only, no training). Writes
`sim/data/ml/telemetry_runs.parquet`: one row per (run_id, tick), label columns `is_attack` and
`attack_type` for evaluation only (IsolationForest itself trains unsupervised on normal runs).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

OUT_PATH = Path(__file__).resolve().parents[1] / "data" / "ml" / "telemetry_runs.parquet"
N_TICKS = 240  # 15-min ticks -> 60 h per run, matching the engine's TICK_MINUTES
N_RUNS = 240
ATTACK_FRACTION = 0.4
SEED = 4242

ATTACK_TYPES = ("false_readings", "command_flood", "frozen_telemetry")

BASELINE = {
    "reading_delta": (0.8, 0.25),  # (mean, std) of normal per-tick variation
    "command_rate": (1.2, 0.5),
    "staleness_s": (12.0, 5.0),
    "freq_jitter_hz": (0.02, 0.008),
    "residual": (0.15, 0.06),
}


def _clip_positive(x: np.ndarray) -> np.ndarray:
    return np.clip(x, 0.0, None)


def _simulate_run(rng: np.random.Generator, run_id: int, inject_attack: bool) -> pd.DataFrame:
    ticks = np.arange(N_TICKS)
    features = {
        name: _clip_positive(rng.normal(mean, std, size=N_TICKS)) for name, (mean, std) in BASELINE.items()
    }
    # mild autocorrelation so "normal" is a noisy-but-smooth process, not white noise.
    for name in features:
        features[name] = pd.Series(features[name]).ewm(alpha=0.35).mean().to_numpy()

    is_attack = np.zeros(N_TICKS, dtype=bool)
    attack_type = np.array([""] * N_TICKS, dtype=object)
    attack_start = -1
    chosen_type = ""
    if inject_attack:
        chosen_type = ATTACK_TYPES[rng.integers(0, len(ATTACK_TYPES))]
        duration = int(rng.integers(8, 30))
        attack_start = int(rng.integers(20, N_TICKS - duration - 5))
        window = slice(attack_start, attack_start + duration)
        is_attack[window] = True
        attack_type[window] = chosen_type

        if chosen_type == "false_readings":
            features["reading_delta"][window] *= rng.uniform(4.0, 8.0)
            features["residual"][window] *= rng.uniform(5.0, 10.0)
        elif chosen_type == "command_flood":
            features["command_rate"][window] *= rng.uniform(6.0, 12.0)
            features["freq_jitter_hz"][window] *= rng.uniform(2.0, 4.0)
        elif chosen_type == "frozen_telemetry":
            features["reading_delta"][window] *= rng.uniform(0.02, 0.1)
            ramp = np.linspace(1.0, rng.uniform(15.0, 30.0), duration)
            features["staleness_s"][window] *= ramp

    df = pd.DataFrame(features)
    df.insert(0, "tick", ticks)
    df.insert(0, "run_id", run_id)
    df["is_attack"] = is_attack
    df["attack_type"] = attack_type
    df["attack_onset_tick"] = attack_start
    return df


def generate_telemetry(n_runs: int = N_RUNS, seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n_attack_runs = int(round(n_runs * ATTACK_FRACTION))
    inject_flags = [True] * n_attack_runs + [False] * (n_runs - n_attack_runs)
    rng.shuffle(inject_flags)
    runs = [_simulate_run(rng, run_id, inject) for run_id, inject in enumerate(inject_flags)]
    return pd.concat(runs, ignore_index=True)


def main() -> None:
    df = generate_telemetry()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT_PATH)
    n_attack_runs = df.loc[df["is_attack"], "run_id"].nunique()
    n_runs = df["run_id"].nunique()
    print(f"wrote {len(df)} rows, {n_runs} runs ({n_attack_runs} with an injected attack) -> {OUT_PATH}")


if __name__ == "__main__":
    main()
