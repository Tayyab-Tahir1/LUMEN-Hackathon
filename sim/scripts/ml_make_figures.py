"""S7 addendum item 8: performance figures for docs/ML.md, generated from the trained artifacts'
metrics JSON + cached test-set parquets (`sim/data/ml/test_cache/`, scp'd back from the cluster
alongside the model pickles). Uses `lumen_plot_style` (Lumen design tokens + OriginPro-style
mechanics, see that module's docstring). Run after any retrain: `python sim/scripts/ml_make_figures.py`.

Writes `docs/ml/figures/*.png` (300 dpi) + `*.pdf`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_curve

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lumen_plot_style import SOURCE, STATUS, TIER, W_DOUBLE, apply_style, save  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = REPO_ROOT / "sim" / "models"
CACHE_DIR = REPO_ROOT / "sim" / "data" / "ml" / "test_cache"
OUT_DIR = REPO_ROOT / "docs" / "ml" / "figures"

FLEET_COLOR = {
    "private": SOURCE["private_ev"], "bus": SOURCE["buses"],
    "van": SOURCE["gensets"], "taxi": SOURCE["taxi"],
}


def _metrics(name: str) -> dict:
    return json.loads((MODELS_DIR / f"{name}_metrics.json").read_text())


def fig_demand() -> None:
    """(a)-(c) are the 1-step-ahead-with-real-lags training metrics (`demand_lgbm_test_cache.parquet`,
    what the trained response surface can do); (d) is the honest headline for what `GET
    /forecasts/{city}` actually serves -- MAPE at each hour of a real 72h horizon using
    `ml.forecast.demand_band`'s climatological proxies (`ml_eval_demand_horizon.py`'s output,
    S7 fix round 1 item 7). Do not caption (b) as horizon accuracy -- it is hour-of-day, a
    different axis entirely."""
    df = pd.read_parquet(CACHE_DIR / "demand_lgbm_test_cache.parquet").sort_index()
    week = df.iloc[-24 * 7 :]

    fig, axes = plt.subplots(2, 2, figsize=(W_DOUBLE, 5.2))

    ax = axes[0, 0]
    ax.fill_between(week.index, week["p10_mw"], week["p90_mw"], color=TIER["t0"], alpha=0.2, label="p10-p90")
    ax.plot(week.index, week["consumption_mw"], color="#1d1a17", lw=1.0, label="actual")
    ax.plot(week.index, week["p50_mw"], color=TIER["t0"], lw=1.2, label="p50")
    ax.plot(week.index, week["naive_mw"], color=STATUS["warn"], lw=0.9, ls="--", label="seasonal-naive")
    ax.set_title("(a) 7-day actual vs 1-step p50 (real lags)", loc="left")
    ax.set_ylabel("national consumption (MW)")
    ax.tick_params(axis="x", labelrotation=30)
    ax.legend(loc="upper right", fontsize=6)

    ax = axes[0, 1]
    df["hour"] = df.index.hour
    mape_by_hour = df.groupby("hour").apply(
        lambda g: float(np.mean(np.abs((g["consumption_mw"] - g["p50_mw"]) / g["consumption_mw"])) * 100),
        include_groups=False,
    )
    ax.bar(
        mape_by_hour.index, mape_by_hour.values,
        color=TIER["t0"], edgecolor="#0b0b0b", linewidth=0.4, width=0.7,
    )
    ax.set_title("(b) 1-step MAPE by hour of day", loc="left")
    ax.set_xlabel("hour of day (0-23)")
    ax.set_ylabel("MAPE (%)")

    ax = axes[1, 0]
    importance = _metrics("demand_lgbm")["feature_importance"]
    names, values = zip(*sorted(importance.items(), key=lambda kv: kv[1]), strict=True)
    ax.barh(names, values, color=TIER["t2"], edgecolor="#0b0b0b", linewidth=0.4, height=0.6)
    ax.set_title("(c) feature importance (1-step model)", loc="left")
    ax.set_xlabel("LightGBM split count")

    ax = axes[1, 1]
    horizon_metrics = json.loads((MODELS_DIR / "demand_lgbm_horizon_metrics.json").read_text())
    by_horizon = horizon_metrics["mape_pct_by_horizon_hour"]
    hours = sorted(int(h) for h in by_horizon)
    ax.plot(hours, [by_horizon[str(h)] for h in hours], color=STATUS["crit"], lw=1.3)
    ax.set_title(
        f"(d) real 72h-horizon MAPE (overall {horizon_metrics['overall_mape_pct']:.1f}%)", loc="left"
    )
    ax.set_xlabel("forecast horizon (hours ahead)")
    ax.set_ylabel("MAPE (%)")

    fig.tight_layout()
    save(fig, OUT_DIR, "demand_forecaster")
    plt.close(fig)


def fig_pv() -> None:
    df = pd.read_parquet(CACHE_DIR / "pv_lgbm_test_cache.parquet").sort_index()
    metrics = _metrics("pv_lgbm")

    week = df.iloc[-24 * 7 :]

    fig, axes = plt.subplots(1, 2, figsize=(W_DOUBLE, 2.6))
    ax = axes[0]
    ax.plot(week.index, week["pv_kw_per_kwp"], color="#1d1a17", lw=1.0, label="proxy target")
    ax.plot(week.index, week["pred_kw_per_kwp"], color=SOURCE["pv"], lw=1.2, label="predicted")
    ax2b = ax.twinx()
    ax2b.plot(week.index, week["cloud_cover"], color="#9aa6b6", lw=0.7, ls=":", label="cloud cover (%)")
    ax2b.set_ylabel("cloud cover (%)")
    ax.set_title("(a) predicted vs proxy target, 1 week", loc="left")
    ax.set_ylabel("kW / kWp")
    ax.tick_params(axis="x", labelrotation=30)
    ax.legend(loc="upper right", fontsize=6)

    ax = axes[1]
    sample = df.sample(min(3000, len(df)), random_state=0)
    ax.scatter(
        sample["pv_kw_per_kwp"], sample["pred_kw_per_kwp"],
        s=4, color=SOURCE["pv"], alpha=0.4, edgecolors="none",
    )
    lims = [0, max(df["pv_kw_per_kwp"].max(), df["pred_kw_per_kwp"].max())]
    ax.plot(lims, lims, color="#0b0b0b", lw=0.8, ls="--")
    ax.set_xlim(lims)
    ax.set_ylim(lims)
    ax.set_title(f"(b) scatter, R² = {metrics['r2']:.3f}", loc="left")
    ax.set_xlabel("proxy target (kW/kWp)")
    ax.set_ylabel("predicted (kW/kWp)")

    fig.tight_layout()
    save(fig, OUT_DIR, "pv_forecaster")
    plt.close(fig)


def fig_ev_availability() -> None:
    df = pd.read_parquet(CACHE_DIR / "ev_availability_lgbm_test_cache.parquet")
    fig, axes = plt.subplots(1, 2, figsize=(W_DOUBLE, 2.6), sharey=True)
    for ax, is_weekend, title in ((axes[0], False, "(a) weekday"), (axes[1], True, "(b) weekend")):
        subset = df[df["is_weekend"] == is_weekend]
        for fleet_type, group in subset.groupby("fleet_type"):
            by_hour = group.assign(hour=pd.to_datetime(group["time"]).dt.hour).groupby("hour")
            actual = by_hour["plugged_in_share"].mean()
            pred = by_hour["pred_share"].mean()
            color = FLEET_COLOR[fleet_type]
            ax.plot(actual.index, actual.values, color=color, lw=1.3, label=f"{fleet_type} actual")
            ax.plot(pred.index, pred.values, color=color, lw=1.0, ls="--", label=f"{fleet_type} pred")
        ax.set_title(title, loc="left")
        ax.set_xlabel("hour of day")
    axes[0].set_ylabel("plugged-in share")
    axes[1].legend(
        loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=6, frameon=True, edgecolor="#1d1a17"
    )
    fig.tight_layout()
    save(fig, OUT_DIR, "ev_availability_forecaster")
    plt.close(fig)


def fig_cyber() -> None:
    df = pd.read_parquet(CACHE_DIR / "cyber_iforest_test_cache.parquet")
    metrics = _metrics("cyber_iforest")

    attack_run_id = df.loc[df["is_attack"], "run_id"].iloc[0]
    run = df[df["run_id"] == attack_run_id].sort_values("tick")
    onset = int(run["attack_onset_tick"].iloc[0])
    attack_end = int(run.loc[run["is_attack"], "tick"].max())
    attack_type = run.loc[run["is_attack"], "attack_type"].iloc[0]

    fig = plt.figure(figsize=(W_DOUBLE, 5.6))
    ax1 = fig.add_subplot(2, 2, (1, 2))
    ax1.axvspan(onset, attack_end, color=STATUS["crit"], alpha=0.15, label="injected attack")
    ax1.plot(run["tick"], run["score"], color=TIER["t0"], lw=1.2, label="anomaly score")
    for level, ls in ((0.3, ":"), (0.5, "-."), (0.7, "--"), (0.9, "-")):
        ax1.axhline(level, color="#7c8797", lw=0.6, ls=ls)
    ax1.set_ylim(0, 1)
    ax1.set_title(f"(a) score timeline, run {attack_run_id} ({attack_type})", loc="left")
    ax1.set_xlabel("tick (15 min)")
    ax1.set_ylabel("anomaly score")
    ax1.legend(loc="upper right", fontsize=6)

    ax2 = fig.add_subplot(2, 2, 3)
    precision, recall, _ = precision_recall_curve(df["is_attack"], df["score"])
    ax2.plot(recall, precision, color=TIER["t1"], lw=1.3)
    ax2.scatter([metrics["recall"]], [metrics["precision"]], color=STATUS["crit"], zorder=5, s=20,
                label=f"threshold={metrics['detection_threshold']}")
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1.02)
    ax2.set_title("(b) precision-recall (tick-level)", loc="left")
    ax2.set_xlabel("recall")
    ax2.set_ylabel("precision")
    ax2.legend(loc="lower left", fontsize=6)

    ax3 = fig.add_subplot(2, 2, 4)
    lead_times = []
    threshold = metrics["detection_threshold"]
    for _run_id, g in df[df["is_attack"] | (df["attack_onset_tick"] >= 0)].groupby("run_id"):
        g = g.sort_values("tick")
        onset_i = int(g["attack_onset_tick"].iloc[0])
        if onset_i < 0:
            continue
        above = g[(g["tick"] >= onset_i) & (g["score"] >= threshold)]
        if len(above):
            lead_times.append(int(above["tick"].iloc[0]) - onset_i)
    ax3.hist(lead_times, bins=range(0, max(lead_times, default=1) + 2), color=TIER["t3"],
             edgecolor="#0b0b0b", linewidth=0.4)
    ax3.set_title("(c) detection lead-time distribution", loc="left")
    ax3.set_xlabel("ticks after attack onset")
    ax3.set_ylabel("attack runs")

    fig.tight_layout()
    save(fig, OUT_DIR, "cyber_anomaly_detector")
    plt.close(fig)


def fig_summary_dashboard() -> None:
    """One 2x3, 16:9 slide dashboard: headline number per model. Every panel carries an axis label
    with its unit (S7 fix round 1 item 8) -- a slide with no legend key must still be readable."""
    demand_m = _metrics("demand_lgbm")
    pv_m = _metrics("pv_lgbm")
    ev_m = _metrics("ev_availability_lgbm")
    cyber_m = _metrics("cyber_iforest")
    horizon_m = json.loads((MODELS_DIR / "demand_lgbm_horizon_metrics.json").read_text())
    demand_df = pd.read_parquet(CACHE_DIR / "demand_lgbm_test_cache.parquet").sort_index().iloc[-24 * 3 :]
    pv_df = pd.read_parquet(CACHE_DIR / "pv_lgbm_test_cache.parquet").sort_index().iloc[-24 * 3 :]
    ev_df = pd.read_parquet(CACHE_DIR / "ev_availability_lgbm_test_cache.parquet")
    cyber_df = pd.read_parquet(CACHE_DIR / "cyber_iforest_test_cache.parquet")
    attack_run_id = cyber_df.loc[cyber_df["is_attack"], "run_id"].iloc[0]
    cyber_run = cyber_df[cyber_df["run_id"] == attack_run_id].sort_values("tick")

    fig, axes = plt.subplots(2, 3, figsize=(W_DOUBLE, W_DOUBLE * 9 / 16))

    ax = axes[0, 0]
    ax.fill_between(demand_df.index, demand_df["p10_mw"], demand_df["p90_mw"], color=TIER["t0"], alpha=0.2)
    ax.plot(demand_df.index, demand_df["consumption_mw"], color="#1d1a17", lw=1.0)
    ax.plot(demand_df.index, demand_df["p50_mw"], color=TIER["t0"], lw=1.2)
    step_mape = demand_m["model_p50"]["mape_pct"]
    title = f"Demand — 72h MAPE {horizon_m['overall_mape_pct']:.1f}% (1-step {step_mape:.1f}%)"
    ax.set_title(title, fontsize=7, loc="left")
    ax.set_ylabel("national consumption (MW)", fontsize=6)
    ax.tick_params(axis="x", labelrotation=30, labelsize=5)

    ax = axes[0, 1]
    ax.plot(pv_df.index, pv_df["pv_kw_per_kwp"], color="#1d1a17", lw=1.0)
    ax.plot(pv_df.index, pv_df["pred_kw_per_kwp"], color=SOURCE["pv"], lw=1.2)
    ax.set_title(f"PV — R² {pv_m['r2']:.3f}", fontsize=7, loc="left")
    ax.set_ylabel("kW / kWp", fontsize=6)
    ax.tick_params(axis="x", labelrotation=30, labelsize=5)

    ax = axes[0, 2]
    for fleet_type, group in ev_df.groupby("fleet_type"):
        hour = pd.to_datetime(group["time"]).dt.hour
        by_hour = group.assign(hour=hour).groupby("hour")["pred_share"].mean()
        ax.plot(by_hour.index, by_hour.values, color=FLEET_COLOR[fleet_type], lw=1.2, label=fleet_type)
    ev_mean_mae = np.mean([v["mae"] for v in ev_m.values()])
    ax.set_title(f"EV availability — mean MAE {ev_mean_mae:.3f}", fontsize=7, loc="left")
    ax.set_xlabel("hour of day", fontsize=6)
    ax.set_ylabel("plugged-in share (0-1)", fontsize=6)
    ax.legend(fontsize=5, loc="upper right")

    ax = axes[1, 0]
    onset = int(cyber_run["attack_onset_tick"].iloc[0])
    attack_end = int(cyber_run.loc[cyber_run["is_attack"], "tick"].max())
    ax.axvspan(onset, attack_end, color=STATUS["crit"], alpha=0.15)
    ax.plot(cyber_run["tick"], cyber_run["score"], color=TIER["t0"], lw=1.2)
    ax.axhline(cyber_m["detection_threshold"], color="#7c8797", lw=0.6, ls="--")
    caught = f"{cyber_m['attack_runs_detected']}/{cyber_m['attack_runs_total']}"
    title = f"Cyber — P {cyber_m['precision']:.2f} / R {cyber_m['recall']:.2f}, {caught} runs caught"
    ax.set_title(title, fontsize=7, loc="left")
    ax.set_xlabel("tick (15 min)", fontsize=6)
    ax.set_ylabel("anomaly score (0-1)", fontsize=6)

    ax = axes[1, 1]
    ax.axis("off")
    ev_mean_mae_text = np.mean([v["mae"] for v in ev_m.values()])
    lines = [
        f"Demand 72h MAPE: {horizon_m['overall_mape_pct']:.1f}% (national MW;"
        f" 1-step w/ real lags: {step_mape:.1f}%)",
        f"PV MAPE (daylight): {pv_m['mape_pct_daylight']:.1f}% (kW/kWp, synthetic proxy target)",
        f"EV avail. mean MAE: {ev_mean_mae_text:.3f} (share 0-1, synthetic-to-synthetic)",
        f"Cyber mean detection latency: {cyber_m['mean_detection_latency_ticks']:.1f} ticks (15 min/tick)",
        "All artifacts < 50 MB, trained on TalTech HPC. use_ml_forecast defaults off.",
    ]
    ax.text(0.0, 0.9, "S7 — ML track summary", fontsize=9, fontweight="bold", transform=ax.transAxes)
    for i, line in enumerate(lines):
        ax.text(0.0, 0.68 - i * 0.17, line, fontsize=6, transform=ax.transAxes)

    axes[1, 2].axis("off")

    fig.tight_layout()
    save(fig, OUT_DIR, "summary_dashboard")
    plt.close(fig)


def main() -> None:
    apply_style()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig_demand()
    fig_pv()
    fig_ev_availability()
    fig_cyber()
    fig_summary_dashboard()


if __name__ == "__main__":
    main()
