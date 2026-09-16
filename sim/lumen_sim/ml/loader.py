"""Finds and loads `sim/models/*.pkl` artifacts (S7 deliverable 6), with graceful absence: every
`load_*` function returns `None` (not an exception) when its artifact is missing, corrupt,
tampered, or fails to unpickle, so `forecast.py`/`anomaly.py` can fall back to a synthetic curve
identically to how the app runs before any HPC training job has been run at all (docs/briefs/
S7-lumen-ml.md's DoD explicitly tests both paths). Loaded artifacts are cached in-process
(`functools.lru_cache`) -- they are read-only, and re-unpickling a multi-MB booster on every API
call would be wasteful.

**Integrity (S7 fix round 1, items 3-4, 6):** every artifact must have a matching entry in
`sim/models/manifest.json` (`{filename: sha256}`, written by `write_manifest()`) or it is refused,
not loaded -- a file with no manifest entry or a mismatched digest never reaches `pickle.load`.
Unpickling itself is wrapped in `try/except Exception` (covers `ModuleNotFoundError` from a
library-version mismatch, `UnpicklingError` from truncated/corrupt bytes, etc.) -- any failure
there is logged and treated as absent, never raised. Each bundle also carries a `"versions"` dict
(library name -> version string at training time); a mismatch against the installed version is
logged as a warning (results may differ) but does not block loading -- unlike the sha256 check,
this is advisory, not a refusal, since two point-releases usually agree numerically.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import pickle
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from lumen_sim.data.osm_fetch import SIM_ROOT

logger = logging.getLogger(__name__)

MODELS_DIR = SIM_ROOT / "models"
MANIFEST_PATH = MODELS_DIR / "manifest.json"

DEMAND_PATH = MODELS_DIR / "demand_lgbm.pkl"
PV_PATH = MODELS_DIR / "pv_lgbm.pkl"
EV_AVAILABILITY_PATH = MODELS_DIR / "ev_availability_lgbm.pkl"
CYBER_PATH = MODELS_DIR / "cyber_iforest.pkl"


@dataclass(frozen=True)
class ArtifactInfo:
    """What's on disk for one model, without loading it -- used by `/forecasts` responses and
    `docs/ML.md` to report which artifacts are present and their content hash."""

    name: str
    path: Path
    present: bool
    size_bytes: int | None = None
    sha256_short: str | None = None


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _artifact_info(name: str, path: Path) -> ArtifactInfo:
    if not path.exists():
        return ArtifactInfo(name=name, path=path, present=False)
    digest = _sha256(path)
    return ArtifactInfo(
        name=name, path=path, present=True, size_bytes=path.stat().st_size, sha256_short=digest[:12]
    )


def artifact_status() -> dict[str, ArtifactInfo]:
    """One `ArtifactInfo` per model, keyed by name -- present or not, regardless of cache state."""
    return {
        "demand": _artifact_info("demand", DEMAND_PATH),
        "pv": _artifact_info("pv", PV_PATH),
        "ev_availability": _artifact_info("ev_availability", EV_AVAILABILITY_PATH),
        "cyber": _artifact_info("cyber", CYBER_PATH),
    }


def write_manifest() -> dict[str, str]:
    """Writes `sim/models/manifest.json`: `{filename: sha256}` for every artifact currently on
    disk. Run this after training/pulling new artifacts back (docs/ML.md "how to retrain") --
    `_load_pickle` refuses to load any `.pkl` whose digest is missing here or doesn't match."""
    manifest = {
        path.name: _sha256(path)
        for path in (DEMAND_PATH, PV_PATH, EV_AVAILABILITY_PATH, CYBER_PATH)
        if path.exists()
    }
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return manifest


def _load_manifest() -> dict[str, str]:
    if not MANIFEST_PATH.exists():
        return {}
    try:
        return json.loads(MANIFEST_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        logger.warning("ml.loader: manifest unreadable at %s -- treating as empty", MANIFEST_PATH)
        return {}


def _installed_version(library: str) -> str | None:
    try:
        module = importlib.import_module(library)
    except ImportError:
        return None
    return getattr(module, "__version__", None)


def _check_versions(name: str, bundle: dict[str, Any]) -> None:
    for library, trained_version in (bundle.get("versions") or {}).items():
        installed_version = _installed_version(library)
        if installed_version is not None and installed_version != trained_version:
            logger.warning(
                "ml.loader: %s was trained with %s==%s, this env has %s==%s -- predictions may differ",
                name, library, trained_version, library, installed_version,
            )


def _load_pickle(name: str, path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    manifest = _load_manifest()
    expected_digest = manifest.get(path.name)
    if expected_digest is None:
        logger.warning(
            "ml.loader: %s has no entry in %s -- refusing to load (run ml.loader.write_manifest())",
            path.name, MANIFEST_PATH,
        )
        return None
    actual_digest = _sha256(path)
    if actual_digest != expected_digest:
        logger.warning(
            "ml.loader: %s sha256 mismatch (manifest %s, on disk %s) -- refusing to load",
            path.name, expected_digest[:12], actual_digest[:12],
        )
        return None
    try:
        with open(path, "rb") as f:
            bundle = pickle.load(f)
    except Exception:
        logger.warning("ml.loader: %s failed to unpickle -- treating as absent", path.name, exc_info=True)
        return None
    _check_versions(name, bundle)
    return bundle


@lru_cache(maxsize=1)
def load_demand() -> dict[str, Any] | None:
    """`{"models": {"p10"|"p50"|"p90": LGBMRegressor}, "feature_cols": [...], "versions": {...}}`
    or `None`."""
    return _load_pickle("demand", DEMAND_PATH)


@lru_cache(maxsize=1)
def load_pv() -> dict[str, Any] | None:
    """`{"model": LGBMRegressor, "feature_cols": [...], "versions": {...}}` or `None`."""
    return _load_pickle("pv", PV_PATH)


@lru_cache(maxsize=1)
def load_ev_availability() -> dict[str, Any] | None:
    """`{"models": {fleet_type: LGBMRegressor}, "feature_cols": [...], "versions": {...}}` or
    `None`."""
    return _load_pickle("ev_availability", EV_AVAILABILITY_PATH)


@lru_cache(maxsize=1)
def load_cyber() -> dict[str, Any] | None:
    """`{"model": IsolationForest, "feature_cols": [...], "score_lo": float, "score_hi": float,
    "versions": {...}}` or `None`."""
    return _load_pickle("cyber", CYBER_PATH)


def clear_cache() -> None:
    """Drops every cached artifact -- tests use this to flip between "artifact present" and
    "artifact absent" within one process without a real file-system round trip mattering, and it
    is what a hot-reload after retraining would call."""
    load_demand.cache_clear()
    load_pv.cache_clear()
    load_ev_availability.cache_clear()
    load_cyber.cache_clear()
