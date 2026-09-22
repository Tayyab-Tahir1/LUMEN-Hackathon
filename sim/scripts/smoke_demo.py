"""Smoke test for `make demo` (S9 brief, docs/briefs/S9-lumen-demo.md item 2).

Starts nothing itself -- `make demo` must already be running (API on :8000, web on :3000, offline).
Exercises the full demo surface end to end and prints a PASS / FAIL table, exiting non-zero if
anything fails. Target: under 3 minutes on a warm cache.

    python sim/scripts/smoke_demo.py [--api http://localhost:8000] [--web http://localhost:3000]
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass, field

import httpx

REPLAY_PRESET_IDS = (
    "tallinn_coldsnap", "lviv_strike", "valencia_blackout", "cyber_scada",
    "estlink_import_cap", "storm_multiday", "aging_cable", "chp_loss",
)
REPLAY_CACHE_HIT_BUDGET_S = 0.3
RUN_MAX_TICKS = 8
RUN_POLL_TIMEOUT_S = 90.0
RUN_POLL_INTERVAL_S = 1.0
WEB_ROUTES = ("/console", "/replay", "/citizen/start")


@dataclass
class Result:
    name: str
    ok: bool
    detail: str = ""
    seconds: float = 0.0


@dataclass
class Report:
    results: list[Result] = field(default_factory=list)

    def check(self, name: str, fn) -> Result:
        started = time.perf_counter()
        try:
            detail = fn() or ""
            ok = True
        except AssertionError as exc:
            detail = str(exc)
            ok = False
        except Exception as exc:  # noqa: BLE001 -- any failure here is a smoke-test FAIL, not a crash
            detail = f"{type(exc).__name__}: {exc}"
            ok = False
        elapsed = time.perf_counter() - started
        result = Result(name=name, ok=ok, detail=detail, seconds=elapsed)
        self.results.append(result)
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name} ({elapsed:.2f}s)" + (f" -- {detail}" if detail else ""))
        return result

    def print_table(self) -> bool:
        width = max((len(r.name) for r in self.results), default=4)
        print("\n" + "=" * (width + 30))
        print(f"{'CHECK':<{width}}  STATUS  TIME")
        print("-" * (width + 30))
        all_ok = True
        for r in self.results:
            status = "PASS" if r.ok else "FAIL"
            all_ok = all_ok and r.ok
            print(f"{r.name:<{width}}  {status:<6}  {r.seconds:6.2f}s")
        print("=" * (width + 30))
        print("OVERALL: " + ("PASS" if all_ok else "FAIL"))
        return all_ok


def run_smoke(api: str, web: str) -> bool:
    report = Report()
    client = httpx.Client(base_url=api, timeout=30.0)
    web_client = httpx.Client(base_url=web, timeout=30.0)

    def check_health() -> str:
        resp = client.get("/health")
        assert resp.status_code == 200, f"status {resp.status_code}"
        return str(resp.json())

    report.check("health", check_health)

    def check_cities() -> str:
        resp = client.get("/cities")
        assert resp.status_code == 200, f"status {resp.status_code}"
        cities = resp.json()
        ids = {c["id"] for c in cities}
        expected = {"tallinn", "helsinki", "valencia"}
        assert expected <= ids, f"expected {expected}, got {ids}"
        return f"{sorted(ids)}"

    report.check("cities", check_cities)

    city_ids = ["tallinn", "helsinki", "valencia"]
    applicable_scenario_by_city: dict[str, str] = {}

    def check_scenarios_for(city_id: str):
        def fn() -> str:
            resp = client.get("/scenarios", params={"city_id": city_id})
            assert resp.status_code == 200, f"status {resp.status_code}"
            scenarios = resp.json()
            assert scenarios, "no scenarios returned"
            for s in scenarios:
                assert "applicable" in s, f"scenario {s.get('id')} missing 'applicable'"
            applicable = [s["id"] for s in scenarios if s["applicable"]]
            assert applicable, f"no applicable scenario for {city_id}"
            applicable_scenario_by_city[city_id] = applicable[0]
            return f"{len(applicable)}/{len(scenarios)} applicable, using {applicable[0]!r}"

        return fn

    for city_id in city_ids:
        report.check(f"scenarios:{city_id}", check_scenarios_for(city_id))

    run_id_by_city: dict[str, str] = {}

    def check_milp_run_for(city_id: str):
        def fn() -> str:
            scenario_id = applicable_scenario_by_city.get(city_id)
            assert scenario_id, f"no applicable scenario resolved for {city_id}"
            resp = client.post(
                "/runs",
                json={
                    "scenario_id": scenario_id,
                    "controller_name": "lumen_milp",
                    "max_ticks": RUN_MAX_TICKS,
                    "city_id": city_id,
                },
            )
            assert resp.status_code == 200, f"POST /runs status {resp.status_code}: {resp.text}"
            run_id = resp.json()["run_id"]
            run_id_by_city[city_id] = run_id

            deadline = time.monotonic() + RUN_POLL_TIMEOUT_S
            status = "pending"
            while time.monotonic() < deadline:
                poll = client.get(f"/runs/{run_id}")
                assert poll.status_code == 200, f"GET /runs/{{id}} status {poll.status_code}"
                body = poll.json()
                status = body["status"]
                if status in ("completed", "failed"):
                    break
                time.sleep(RUN_POLL_INTERVAL_S)
            assert status == "completed", f"run ended in {status!r} (error={body.get('error')})"
            return f"run {run_id} completed, {body.get('ticks_completed')} ticks"

        return fn

    for city_id in city_ids:
        report.check(f"milp-run:{city_id}", check_milp_run_for(city_id))

    def check_replays_cache_hits() -> str:
        max_seconds = 0.0
        for preset_id in REPLAY_PRESET_IDS:
            started = time.perf_counter()
            resp = client.get(f"/replays/{preset_id}")
            elapsed = time.perf_counter() - started
            max_seconds = max(max_seconds, elapsed)
            assert resp.status_code == 200, (
                f"{preset_id}: status {resp.status_code} (not cached -- run "
                f"`make replays` first)"
            )
            assert elapsed < REPLAY_CACHE_HIT_BUDGET_S, (
                f"{preset_id}: {elapsed * 1000:.0f}ms exceeds "
                f"{REPLAY_CACHE_HIT_BUDGET_S * 1000:.0f}ms cache-hit budget"
            )
        return f"8/8 cache hits, slowest {max_seconds * 1000:.0f}ms"

    report.check("replays-cache-hits", check_replays_cache_hits)

    def check_agent_proposals_offline() -> str:
        tallinn_run_id = run_id_by_city.get("tallinn")
        assert tallinn_run_id, "no tallinn run to check proposals on"
        resp = client.get(f"/runs/{tallinn_run_id}/agent/proposals")
        assert resp.status_code == 200, f"status {resp.status_code}: {resp.text}"
        return f"{len(resp.json())} proposal(s)"

    report.check("agent-proposals-offline", check_agent_proposals_offline)

    profile_state: dict[str, str] = {}

    def check_citizen_round_trip() -> str:
        persona = client.get("/consumers/family_kesklinn")
        assert persona.status_code == 200, f"GET /consumers/family_kesklinn status {persona.status_code}"
        persona_body = persona.json()
        cell_id = persona_body["cell_id"]
        district_id = persona_body["district_id"]
        outage_group = persona_body["outage_group"]

        created = client.post(
            "/citizen/profiles",
            json={
                "name": "Smoke Test",
                "address": "Smoke St 1",
                "cell_id": cell_id,
                "district_id": district_id,
                "outage_group": outage_group,
                "language": "en",
                "household_size": 1,
                "medical_dependency": False,
                "home_type": "flat",
                "heating": "district",
                "has_pv": False,
                "has_battery": False,
            },
        )
        assert created.status_code == 200, (
            f"POST /citizen/profiles status {created.status_code}: {created.text}"
        )
        created_body = created.json()
        profile_id = created_body["profile_id"]
        profile_token = created_body["profile_token"]
        profile_state["profile_id"] = profile_id

        checkin = client.post(
            "/citizen/checkins",
            json={"profile_id": profile_id, "cell_id": cell_id, "kind": "ok"},
            headers={"X-Profile-Token": profile_token},
        )
        assert checkin.status_code == 200, (
            f"POST /citizen/checkins status {checkin.status_code}: {checkin.text}"
        )

        tallinn_run_id = run_id_by_city.get("tallinn")
        assert tallinn_run_id, "no tallinn run to check welfare against"
        welfare = client.get(f"/runs/{tallinn_run_id}/welfare")
        assert welfare.status_code == 200, f"GET welfare status {welfare.status_code}"
        counts = welfare.json()["counts_by_cell"]
        assert any(row["cell_id"] == cell_id for row in counts), f"check-in for {cell_id} not in welfare"
        return f"profile {profile_id}, checkin recorded in cell {cell_id}"

    report.check("citizen-round-trip", check_citizen_round_trip)

    def check_report_pdf() -> str:
        tallinn_run_id = run_id_by_city.get("tallinn")
        assert tallinn_run_id, "no tallinn run to build a report for"
        resp = client.get(f"/runs/{tallinn_run_id}/report.pdf")
        assert resp.status_code == 200, f"status {resp.status_code}: {resp.text[:200]}"
        content_type = resp.headers.get("content-type", "")
        assert content_type.startswith("application/pdf"), content_type
        assert resp.content.startswith(b"%PDF"), "response body is not a PDF"
        return f"{len(resp.content)} bytes"

    report.check("report-pdf", check_report_pdf)

    def check_plant_adapters() -> str:
        resp = client.get("/plant/adapters")
        assert resp.status_code == 200, f"status {resp.status_code}"
        return f"{len(resp.json())} adapter(s)"

    report.check("plant-adapters", check_plant_adapters)

    def check_web_route(path: str):
        def fn() -> str:
            resp = web_client.get(path)
            assert resp.status_code == 200, f"status {resp.status_code}"
            return "200"

        return fn

    for path in WEB_ROUTES:
        report.check(f"web-route:{path}", check_web_route(path))

    return report.print_table()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--web", default="http://localhost:3000")
    args = parser.parse_args()

    started = time.perf_counter()
    ok = run_smoke(args.api, args.web)
    print(f"\nTotal time: {time.perf_counter() - started:.1f}s")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
