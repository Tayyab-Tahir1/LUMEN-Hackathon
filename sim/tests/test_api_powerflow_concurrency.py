"""S4-fixes H3: the powerflow endpoint's shared pandapower network + cache must not race across
concurrent request threads. `PowerflowCache.get_or_compute` now holds a lock across the whole
check-and-compute-and-store, so a `pandapowerNet` shared per run_id is never mutated/solved by two
threads at once."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)


def setup_function() -> None:
    reset_rate_limits()


def _wait_for_run(run_id: str, timeout_s: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.1)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


def test_concurrent_powerflow_requests_match_sequential():
    body = client.post(
        "/runs", json={"scenario_id": "lviv_strike", "controller_name": "lviv_groups_diesel", "max_ticks": 8},
    ).json()
    run_id = body["run_id"]
    assert _wait_for_run(run_id)["status"] == "completed"

    ticks = list(range(8))
    sequential = [client.get(f"/runs/{run_id}/powerflow/{t}").json() for t in ticks]

    # A fresh run + fresh cache entries so this genuinely exercises first-computation concurrency,
    # not just re-reads of the already-cached sequential results above.
    body2 = client.post(
        "/runs", json={"scenario_id": "lviv_strike", "controller_name": "lviv_groups_diesel", "max_ticks": 8},
    ).json()
    run_id2 = body2["run_id"]
    assert _wait_for_run(run_id2)["status"] == "completed"

    with ThreadPoolExecutor(max_workers=8) as pool:
        concurrent_results = list(
            pool.map(lambda t: client.get(f"/runs/{run_id2}/powerflow/{t}").json(), ticks)
        )

    for seq, conc in zip(sequential, concurrent_results, strict=True):
        assert conc["converged"] == seq["converged"]
        assert conc["bus_voltages_pu"] == seq["bus_voltages_pu"]
        assert conc["line_loadings_pct"] == seq["line_loadings_pct"]
        assert conc["violations"] == seq["violations"]
