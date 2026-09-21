# S8 pilot fix round 1 — worker `lumen-s8-pilot` (Opus review, 2026-09-20)

Fix all, tests first. Phase A is inside your own files and starts now. Phase B touches shared files and starts
only when I tell you `lumen-s8-sim` has landed.

## Phase A — your files
CRITICAL
1. `deploy/requirements-api.txt`: `pulp` and `PyYAML` are imported at app import and missing → the container
   cannot start. Add `pulp==3.3.2`, `PyYAML==6.0.3`; then derive the list mechanically: a test that imports
   `lumen_sim.api.app`, walks `sys.modules` top-level third-party names and asserts each is covered by the
   requirements file. Correct `deploy/README.md:12-20`.
2. `imports/validate.py:41`: a row with more fields than the header → AttributeError → 500. Guard non-str
   keys/values, emit a RowError ("row has more columns than the header"). Test via the endpoint (422).
HIGH
3. Report endpoints (`report/build.py:56-88`, `routes_pilot.py:121-146`): cache `ReportData` per run (compute
   once, reuse for .json and .pdf), add `Depends(rate_limit)`; build the baseline with
   `lumen_sim.api.runs.build_stepper(run.ctx, run.n_ticks)` + the same risk wrapper so the comparison is
   apples-to-apples (M8).
4. `report/pdf.py`: no pyplot — use `matplotlib.figure.Figure` + Agg canvas (thread-safe); wrap all text
   (`textwrap.fill`, ~110 chars) — the narrative currently runs 2.3× off the page; say "no current-practice
   comparison available" when compare is None; "… and N more" on truncated lists. Test: extract page text /
   assert text bboxes inside the page, and that a survival number appears.
5. `routes_pilot.py:59-93`: reject on `Content-Length` > cap before reading, stream with a running total;
   make the handler sync `def`; load the city once and pass it into `merge_rows`.
6. `imports/merge.py:70-75`: within-file duplicate ids → RowError, membership against the in-progress map.
   `validate.py:74-77`: cap errors at 200 + "N more rows failed"; cap rows per import (5 000).
   Atomic writes (`.tmp` + `os.replace`); `GET …/imports?limit=`.
MEDIUM
7. `citypack/build.py:124,150`: warn when the buildings bbox was shrunk; re-fetch Valencia's buildings so the
   population is not calibrated onto 36 % of the area (70 of 133 cells have population 0 today). If Overpass
   refuses the full bbox, tile it (4 sub-bboxes) in YOUR query module.
8. `citypack/queries.py:23-29`: `out tags` on the area, warn when its name ≠ requested; add
   `--municipality-admin-level` to the CLI + `CityConfig`. `registry.py:32`: fix the inverted Helsinki comment.
9. Templates: ids that really exist in the Tallinn pack; README says raw `text/csv` body (not multipart),
   `import-<kind>-<n>` ids, `osm_site_id` "validated, not yet resolved to a cell" (or resolve it — preferred,
   it is a lookup). `init_city.py:77-84`: require `--bbox` unless the id is in the registry.
10. `.gitignore`: `sim/data/*/overlay/`. `.dockerignore`: `.env`, `**/.env*`, `!**/.env.example`,
    `sim/data/ml/`. Dockerfiles: non-root user, HEALTHCHECK, compose `condition: service_healthy`; pin base
    images by digest only if you can resolve the digest without docker — otherwise pin the minor tag and say so.
11. `report/build.py:136-138`: catch `HTTPException` only, log the rest. Meaningful assertions in
    `test_citypack_helsinki/valencia` (survival or unserved bound), exact cell count in `test_citypack_build`.
12. `docs/PILOT.md:24`: real command (`python sim/scripts/init_city.py …`) or add a `[project.scripts]` entry —
    ask me before touching `sim/pyproject.toml`; simplest is to fix the doc.

## Phase B — integration (wait for my go)
13. **Cities are hardcoded to Tallinn** (`api/registry.py:77` `load_city("tallinn")`, `_SUPPORTED_CITIES`):
    thread `city_id` through `build_context` / `ScenarioContext` / `POST /runs {city_id}` (default tallinn),
    make the preset builders city-agnostic where they are not, widen `_SUPPORTED_CITIES` from the pack
    registry (discover `sim/data/*/city.json`), weather/forecast endpoints per city (snapshot fetch for
    Helsinki / Valencia via the existing Open-Meteo client; Elering stays Estonia-only → `grid_live: null`
    with a documented note for the others).
14. **The overlay is written and never read**: `load_city_with_overlay()` applied in the run path (added
    sites, retiers, gensets, chargers, groups), with a `?baseline=true` escape hatch and the import diff shown
    in the run metadata. Test: importing a genset at a T0 site without backup changes that site's survival.
15. Acceptance: a `valencia_blackout` run ON the Valencia pack and a cold-snap run ON the Helsinki pack
    complete through the API with `lumen_milp` (16 ticks in tests, full horizon timed and reported), and the
    report PDF says the right city. Tell `lumen-s8-web` the `city_id` shapes so it can add the city picker.

DoD per phase: pilot tests + `ruff`; for Phase B the full `pytest sim/tests -q`. Reply with outputs.
