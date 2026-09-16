"""S7 deliverable 3 input: >=1 year of hourly synthetic plug-in-share logs per `FleetType`, built
from the simulator's own availability-by-hour curves (`lumen_sim.data.synth_fleet`) plus weekday,
temperature and holiday variation. This is synthetic-to-synthetic data (docs/ML.md says so plainly)
-- there is no metered EV fleet to log from, only the simulator's own commute-pattern model.

Runs on the laptop (it only calls the existing simulator's domain code, no training). Writes
`sim/data/ml/fleet_logs.parquet`, which S7's training step (on the HPC) copies up and trains on.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from lumen_sim.data.synth_fleet import (
    BUS_AVAILABILITY_BY_HOUR,
    PRIVATE_AVAILABILITY_BY_HOUR,
    TAXI_AVAILABILITY_BY_HOUR,
    VAN_AVAILABILITY_BY_HOUR,
)
from lumen_sim.domain import FleetType

OUT_PATH = Path(__file__).resolve().parents[1] / "data" / "ml" / "fleet_logs.parquet"
N_DAYS = 400  # > 1 year
SEED = 1729
START = datetime(2025, 1, 1, tzinfo=UTC)

FLEET_CURVES: dict[FleetType, tuple[float, ...]] = {
    FleetType.private: PRIVATE_AVAILABILITY_BY_HOUR,
    FleetType.bus: BUS_AVAILABILITY_BY_HOUR,
    FleetType.van: VAN_AVAILABILITY_BY_HOUR,
    FleetType.taxi: TAXI_AVAILABILITY_BY_HOUR,
}

# Weekend/holiday multiplier per fleet type: private cars stay plugged in more (fewer commutes),
# taxis and buses/vans (service fleets) work less so also plug in more -- documented assumption,
# not measured, same spirit as `scenarios/assets.py`'s other documented ratios.
WEEKEND_MULTIPLIER: dict[FleetType, float] = {
    FleetType.private: 1.12,
    FleetType.bus: 0.7,
    FleetType.van: 0.75,
    FleetType.taxi: 1.05,
}

# Fixed illustrative Estonian-ish public holidays (month, day), reused every year -- good enough to
# give the model a holiday-flag feature to learn from; not a maintained calendar.
HOLIDAYS_MD = {(1, 1), (2, 24), (5, 1), (6, 23), (6, 24), (8, 20), (12, 24), (12, 25), (12, 26)}


def _synthetic_tallinn_temperature_c(timestamps: pd.DatetimeIndex, rng: np.random.Generator) -> np.ndarray:
    """A seasonal sinusoid (mean -1 degC in Jan, +18 degC in Jul, matching Tallinn's climate
    normals) plus AR(1) day-to-day noise -- enough structure for the availability model to learn a
    temperature effect without depending on the network-fetched weather archive."""
    day_of_year = timestamps.dayofyear.to_numpy()
    seasonal = 8.5 - 17.0 * np.cos(2 * math.pi * (day_of_year - 15) / 365.25)
    daily = 2.5 * np.sin(2 * math.pi * (timestamps.hour.to_numpy() - 15) / 24)
    noise = rng.normal(0, 2.0, size=len(timestamps))
    ar_noise = pd.Series(noise).ewm(alpha=0.3).mean().to_numpy()
    return seasonal + daily + ar_noise


def generate_fleet_logs(n_days: int = N_DAYS, seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    timestamps = pd.date_range(START, periods=n_days * 24, freq="1h", tz=UTC)
    temperature_c = _synthetic_tallinn_temperature_c(timestamps, rng)
    is_weekend = timestamps.weekday.to_numpy() >= 5
    is_holiday = np.array([(t.month, t.day) in HOLIDAYS_MD for t in timestamps])
    day_off = is_weekend | is_holiday

    rows = []
    for fleet_type, curve in FLEET_CURVES.items():
        base = np.array([curve[h] for h in timestamps.hour])
        multiplier = np.where(day_off, WEEKEND_MULTIPLIER[fleet_type], 1.0)
        # cold weather nudges more of the fleet to stay plugged in (range anxiety / preconditioning);
        # a mild, bounded, documented-assumption effect, not a measured one.
        cold_boost = np.clip((-temperature_c) / 40.0, -0.05, 0.15)
        noise = rng.normal(0, 0.03, size=len(timestamps))
        share = np.clip(base * multiplier + cold_boost + noise, 0.0, 1.0)
        rows.append(
            pd.DataFrame(
                {
                    "time": timestamps,
                    "fleet_type": fleet_type.value,
                    "plugged_in_share": share,
                    "temperature_c": temperature_c,
                    "hour": timestamps.hour,
                    "weekday": timestamps.weekday,
                    "is_weekend": is_weekend,
                    "is_holiday": is_holiday,
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


def main() -> None:
    df = generate_fleet_logs()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT_PATH)
    print(f"wrote {len(df)} rows ({df['fleet_type'].nunique()} fleet types x {N_DAYS} days) -> {OUT_PATH}")


if __name__ == "__main__":
    main()
