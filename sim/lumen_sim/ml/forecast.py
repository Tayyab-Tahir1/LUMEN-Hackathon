"""S7 deliverable 6: `demand_band`, `pv_kw_per_kwp`, `ev_availability` -- the three forecast
functions `GET /forecasts/{city}` (docs/API.md) and the MILP's `ForecastWindow` hook read from.
Every function returns a synthetic fallback curve, not an error, when its artifact is missing from
`sim/models/` (`loader.py`) -- the demo runs identically either way, per the S7 brief's DoD.

Inference-time feature proxy (documented limitation, see docs/ML.md): the trained models expect
weather features (temperature, wind, radiation) that a live 72h forecast would supply per-hour: no
such forecast API is wired into this hook yet, so this module derives those features from the same
smooth seasonal/diurnal climatology used to *generate* the EV fleet-log training data
(`sim/scripts/ml_generate_fleet_logs.py`'s `_synthetic_tallinn_temperature_c`, reproduced here in
closed form) rather than a real forecast. `demand_band`'s 24h/168h load-lag features are seeded
from `base_load_mw` times a diurnal/weekly shape for the same reason, not from live history -- this
keeps every prediction self-contained and side-effect-free, at the cost of not reacting to today's
actual weather. Swapping in `data.weather.fetch()`'s real grid forecast is the natural next step
once a live/hourly feed is wired up; the model and its feature contract do not change.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from lumen_sim.data.synth_fleet import (
    BUS_AVAILABILITY_BY_HOUR,
    PRIVATE_AVAILABILITY_BY_HOUR,
    TAXI_AVAILABILITY_BY_HOUR,
    VAN_AVAILABILITY_BY_HOUR,
)
from lumen_sim.domain import FleetType
from lumen_sim.ml import loader

# Tallinn's share of Elering's national consumption series the demand model was trained on (~
# population + economic-activity share) -- a documented assumption (docs/ML.md), not measured; no
# per-city breakdown exists in the Elering API. The model itself predicts *national* MW (its
# training target); `demand_band` converts to this share both ways -- national scale to seed the
# model's lag features (it was trained on national-scale lags), and back down to Tallinn scale on
# the way out.
TALLINN_SHARE_OF_NATIONAL_LOAD = 0.30
NATIONAL_MEAN_LOAD_MW = 750.0  # Elering's multi-year mean national consumption, S7 data pull
DEFAULT_BASE_LOAD_MW = NATIONAL_MEAN_LOAD_MW * TALLINN_SHARE_OF_NATIONAL_LOAD  # Tallinn-scale default

HOLIDAYS_MD = {(1, 1), (2, 24), (5, 1), (6, 23), (6, 24), (8, 20), (12, 24), (12, 25), (12, 26)}

_FLEET_CURVES: dict[FleetType, tuple[float, ...]] = {
    FleetType.private: PRIVATE_AVAILABILITY_BY_HOUR,
    FleetType.bus: BUS_AVAILABILITY_BY_HOUR,
    FleetType.van: VAN_AVAILABILITY_BY_HOUR,
    FleetType.taxi: TAXI_AVAILABILITY_BY_HOUR,
}


@dataclass(frozen=True)
class DemandBand:
    hours: tuple[datetime, ...]
    p10_mw: tuple[float, ...]
    p50_mw: tuple[float, ...]
    p90_mw: tuple[float, ...]
    source: str  # "model" or "fallback_climatology"


def _seasonal_temperature_c(ts: datetime) -> float:
    """Closed-form twin of `ml_generate_fleet_logs._synthetic_tallinn_temperature_c` without the
    AR(1) noise term (this call site needs one deterministic point, not a simulated series)."""
    day_of_year = ts.timetuple().tm_yday
    seasonal = 8.5 - 17.0 * math.cos(2 * math.pi * (day_of_year - 15) / 365.25)
    daily = 2.5 * math.sin(2 * math.pi * (ts.hour - 15) / 24)
    return seasonal + daily


def _diurnal_weekly_shape(ts: datetime) -> float:
    """A generic load-shape multiplier (peaks weekday mornings/evenings, dips weekend nights)
    used only to seed the demand model's lag features and the no-model fallback -- illustrative,
    not fit to data."""
    hour_factor = 0.75 + 0.35 * math.sin(2 * math.pi * (ts.hour - 7) / 24) ** 2
    weekend_factor = 0.9 if ts.weekday() >= 5 else 1.0
    return hour_factor * weekend_factor


def _is_holiday(ts: datetime) -> bool:
    return (ts.month, ts.day) in HOLIDAYS_MD


def demand_band(start: datetime, horizon_h: int = 72, *, base_load_mw: float | None = None) -> DemandBand:
    """Tallinn system-demand forecast, p10/p50/p90 in MW, one point per hour of `horizon_h`.
    `base_load_mw` is Tallinn-scale (defaults to `DEFAULT_BASE_LOAD_MW`)."""
    tallinn_base = DEFAULT_BASE_LOAD_MW if base_load_mw is None else base_load_mw
    hours = tuple(start + timedelta(hours=i) for i in range(horizon_h))
    bundle = loader.load_demand()

    if bundle is None:
        shape = np.array([_diurnal_weekly_shape(t) for t in hours])
        p50 = tallinn_base * shape
        return DemandBand(
            hours, tuple(p50 * 0.92), tuple(p50), tuple(p50 * 1.08), source="fallback_climatology"
        )

    national_base = tallinn_base / TALLINN_SHARE_OF_NATIONAL_LOAD
    rows = []
    for t in hours:
        temp = _seasonal_temperature_c(t)
        lag_24h = national_base * _diurnal_weekly_shape(t - timedelta(hours=24))
        lag_168h = national_base * _diurnal_weekly_shape(t - timedelta(hours=168))
        radiation_proxy = max(0.0, 200.0 * math.sin(math.pi * t.hour / 24))
        rows.append(
            {
                "hour": t.hour, "weekday": t.weekday(), "is_holiday": _is_holiday(t),
                "temperature_2m": temp, "heating_degree": max(0.0, 18.0 - temp),
                "wind_speed_10m": 12.0, "shortwave_radiation": radiation_proxy,
                "load_lag_24h": lag_24h, "load_lag_168h": lag_168h,
            }
        )
    x = pd.DataFrame(rows)[bundle["feature_cols"]]
    preds = {
        name: model.predict(x) * TALLINN_SHARE_OF_NATIONAL_LOAD for name, model in bundle["models"].items()
    }
    p10, p50, p90 = preds["p10"], preds["p50"], preds["p90"]
    # a quantile model trained independently per level can invert on rare inputs; enforce order.
    p10, p90 = np.minimum(p10, p50), np.maximum(p90, p50)
    return DemandBand(hours, tuple(p10), tuple(p50), tuple(p90), source="model")


def pv_kw_per_kwp(start: datetime, horizon_h: int = 72) -> tuple[float, ...]:
    """kW produced per kWp installed, one point per hour -- feeds the PWA PV card and (once a PV
    asset exists, S8) `optim.controller.MilpController._pv_forecast_kw`."""
    hours = [start + timedelta(hours=i) for i in range(horizon_h)]
    bundle = loader.load_pv()

    if bundle is None:
        clear_sky = [
            max(0.0, math.sin(math.pi * (t.hour - 4) / 16)) if 4 < t.hour < 20 else 0.0 for t in hours
        ]
        return tuple(0.75 * c for c in clear_sky)

    rows = []
    for t in hours:
        temp = _seasonal_temperature_c(t)
        radiation = max(0.0, 700.0 * math.sin(math.pi * (t.hour - 4) / 16)) if 4 < t.hour < 20 else 0.0
        cloud_cover = 45.0
        rows.append(
            {"shortwave_radiation": radiation, "cloud_cover": cloud_cover, "temperature_2m": temp,
             "hour": t.hour, "day_of_year": t.timetuple().tm_yday}
        )
    x = pd.DataFrame(rows)[bundle["feature_cols"]]
    return tuple(np.clip(bundle["model"].predict(x), 0.0, None))


def ev_availability(fleet_type: FleetType, start: datetime, horizon_h: int = 72) -> tuple[float, ...]:
    """Plug-in-and-controllable share of `fleet_type`'s fleet, one point per hour."""
    hours = [start + timedelta(hours=i) for i in range(horizon_h)]
    bundle = loader.load_ev_availability()
    curve = _FLEET_CURVES[fleet_type]

    if bundle is None or fleet_type.value not in bundle["models"]:
        return tuple(curve[t.hour] for t in hours)

    model = bundle["models"][fleet_type.value]
    rows = [
        {"hour": t.hour, "weekday": t.weekday(), "is_weekend": t.weekday() >= 5,
         "is_holiday": _is_holiday(t), "temperature_c": _seasonal_temperature_c(t)}
        for t in hours
    ]
    x = pd.DataFrame(rows)[bundle["feature_cols"]]
    return tuple(np.clip(model.predict(x), 0.0, 1.0))
