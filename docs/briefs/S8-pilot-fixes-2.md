# S8 pilot fix round 2 — multi-city + city scenarios (Opus review, 2026-09-20). Tests first.

Clean bill on the helper-agent incident: every module imports, no half-finished or duplicate code; Tallinn
parity is bit-identical; 422 + force work. Fix:

HIGH
1. `GET /scenarios?city_id=<unknown>` → 500 (`routes_misc.py:105-109`): 404 for unknown city.
2. `ApplicabilityError` escapes as 500 from `GET /cities/{id}/ders?scenario_id=` (`routes_misc.py:98`) and
   `GET /scenarios/{id}/capacity-gap` (`:118`) — including `GET /scenarios/dana_flood/capacity-gap` with the
   default city, which the web app calls. Map to 422 with the reason; `FileNotFoundError` → 404.
3. `POST /compare` 500s for `heatwave` / `dana_flood` (`api/compare.py:40,53`): thread `city_id` through
   `CreateCompareRequest`, catch `ApplicabilityError` → 422.
4. **Path traversal via `city_id`** (`loaders.city_meta:21`, `load_city:30`, `imports.merge.overlay_dir:35`,
   `weather._snapshot_path_for:31`): `load_city("../data/tallinn")` works, and `POST /runs {"city_id":"../tallinn"}`
   returns a 404 that leaks the absolute server path. Validate once at the boundary against
   `available_city_ids()` (plus a strict `^[a-z0-9_-]{1,40}$` pattern on every schema field carrying a city id),
   and never put a filesystem path in an error body. Tests: unknown → 404, traversal → 422/404, no path leak.
5. The city profile is written but not read: `synth_loads.elec_heat_share:217` and `cooling_penetration:328`
   use hardcoded per-city dicts; `city.json` `energy_system.electric_heating_share` / `cooling_penetration` have
   no reader, so a fourth city silently runs on defaults. Read the profile first, fall back to the module dicts;
   keep Tallinn bit-identical (parity test stays green).
6. `dana_flood` "staged south-to-north restoration" is ONE stage on the real Valencia pack (all 40 cells back at
   tick 112). Stage by latitude band over the sorted affected cells (≥ 4 stages); fix the vacuous test
   (`test_library_climate.py:53` asserts `>= 1`) to assert ≥ 3 stages in south-to-north order.
7. Replay cache: `_inputs_hash` ignores the city pack. Today's cache is fresh (regenerated 21:50–22:10, after the
   last `sites.geojson` change at 21:20 — verified by mtime), but the next pack edit would be served stale.
   Add a cheap pack fingerprint (size + sha256 of `sites.geojson`, `cells.geojson`, `edges.json`, computed once
   per process) to the hash — coordinate with `lumen-s8-sim` (its file); if it is still busy, do it yourself and
   tell it. Then confirm all 8 are still hits, or regenerate.
MEDIUM
8. `season_multiplier` is Nordic for every city (`synth_loads.py:255-262`): Valencia's heatwave runs at the lower
   summer multiplier. Make it profile-driven (`typical_peak_season`), Tallinn unchanged.
9. `runs.py:314`: `overlay_summary` empty when `baseline=True`.
10. `tests/test_imports_apply.py:157-175` writes into and rmtree's the real `sim/data/helsinki/overlay/`:
    monkeypatch to `tmp_path`.
11. `lru_cache` on `city_meta` (after item 4's validation), single read in `scenario_description`.
12. `imports/apply.py:57,69,75`: empty-cells guard, `.get` for kind/tier, O(rows × sites) → dict.
13. Docstrings naming symbols that do not exist (`applicability.py:11`, `library_climate.py:14`); nested parens in
    the Valencia interconnector title; dead `climate.weather_snapshot_ref` (read it or delete it).
14. docs: `/replays` only serves the sourced case library (new presets are not replayable) — say so in
    docs/API.md; carry DATA.md's caveat on Helsinki's −26 °C into docs/PILOT.md:25; mark the DANA grid-impact
    figures as secondary reporting.
15. Missing tests listed in the review: force run really uses the forced city; site outside every cell;
    stale `osm_id` with no lat/lon.

DoD: targeted tests + `ruff`; full suite on a quiet machine (ask `lumen-s8-sim` first); tell `lumen-s8-web` if
any status code it relies on changed. Reply with outputs.
