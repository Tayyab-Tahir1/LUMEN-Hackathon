"""Pulls >= 3 years of Elering system/price data and the Open-Meteo archive for Tallinn to
~/Tehnopol/data/{elering,open-meteo}/*.parquet. Cached: a run with existing files is a no-op
unless --force is passed. Runs on the TalTech HPC only (docs/HPC.md) -- never on the laptop.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd

DATA_ROOT = Path.home() / "Tehnopol" / "data"
TALLINN_LAT, TALLINN_LON = 59.437, 24.7536
YEARS_BACK = 3
REQUEST_TIMEOUT_S = 60.0

SYSTEM_URL = "https://dashboard.elering.ee/api/system/with-plan"
PRICE_URL = "https://dashboard.elering.ee/api/nps/price"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_FIELDS = "temperature_2m,wind_speed_10m,shortwave_radiation,cloud_cover,snowfall"


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _year_windows(end: datetime, years_back: int) -> list[tuple[datetime, datetime]]:
    """Non-overlapping <=1-year windows (the Elering API's own limit) covering the last
    `years_back` years up to `end`."""
    windows = []
    cursor = end
    for _ in range(years_back):
        start = cursor - timedelta(days=365)
        windows.append((start, cursor))
        cursor = start
    return list(reversed(windows))


def pull_elering(force: bool) -> Path:
    out_dir = DATA_ROOT / "elering"
    out_path = out_dir / "system_price_hourly.parquet"
    if out_path.exists() and not force:
        print(f"[elering] cached: {out_path}")
        return out_path
    out_dir.mkdir(parents=True, exist_ok=True)

    end = datetime.now(UTC)
    rows: list[dict] = []
    for start, stop in _year_windows(end, YEARS_BACK):
        params = f"start={_fmt(start)}&end={_fmt(stop)}"
        system_raw = httpx.get(f"{SYSTEM_URL}?{params}", timeout=REQUEST_TIMEOUT_S).raise_for_status().json()
        price_raw = httpx.get(f"{PRICE_URL}?{params}", timeout=REQUEST_TIMEOUT_S).raise_for_status().json()
        price_by_ts = {row["timestamp"]: row["price"] for row in price_raw["data"].get("ee", [])}
        for row in system_raw["data"]["real"]:
            rows.append(
                {
                    "timestamp": row["timestamp"],
                    "production_mw": row["production"],
                    "consumption_mw": row["consumption"],
                    "balance_mw": row["system_balance"],
                    "frequency_hz": row["frequency"],
                    "nps_price_eur_per_mwh": price_by_ts.get(row["timestamp"]),
                }
            )
        print(f"[elering] {start.date()}..{stop.date()}: {len(system_raw['data']['real'])} rows")

    df = pd.DataFrame(rows).drop_duplicates(subset="timestamp").sort_values("timestamp")
    df["time"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
    df = df.set_index("time").drop(columns="timestamp")
    # source is 15-min resolution; the brief asks for hourly -- mean-resample.
    hourly = df.resample("1h").mean()
    hourly.to_parquet(out_path)
    print(f"[elering] wrote {len(hourly)} hourly rows -> {out_path}")
    return out_path


def pull_open_meteo(force: bool) -> Path:
    out_dir = DATA_ROOT / "open-meteo"
    out_path = out_dir / "tallinn_hourly.parquet"
    if out_path.exists() and not force:
        print(f"[open-meteo] cached: {out_path}")
        return out_path
    out_dir.mkdir(parents=True, exist_ok=True)

    end = datetime.now(UTC).date() - timedelta(days=2)  # archive API lags ~2 days
    start = end - timedelta(days=365 * YEARS_BACK)
    url = (
        f"{ARCHIVE_URL}?latitude={TALLINN_LAT}&longitude={TALLINN_LON}"
        f"&start_date={start.isoformat()}&end_date={end.isoformat()}"
        f"&hourly={HOURLY_FIELDS}&timezone=UTC"
    )
    resp = httpx.get(url, timeout=REQUEST_TIMEOUT_S)
    resp.raise_for_status()
    hourly = resp.json()["hourly"]
    df = pd.DataFrame(hourly)
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df = df.set_index("time")
    df.to_parquet(out_path)
    print(f"[open-meteo] wrote {len(df)} hourly rows -> {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="refetch even if a cached parquet exists")
    args = parser.parse_args()
    pull_elering(args.force)
    pull_open_meteo(args.force)


if __name__ == "__main__":
    main()
