# S8 brief — worker `lumen-s8-pilot` (Sonnet) — city packs, bring-your-data import, exercise report, packaging

Why: Tehnopol's key question is "could a city realistically pilot this after the hackathon?". Read docs/PILOT.md
first (it is the spec), then docs/DATA.md, docs/PROGRESS.md (S7 entry), `sim/lumen_sim/data/` (osm_fetch,
loaders, partition, synth), `sim/data/tallinn/`, docs/API.md.
Two other workers are live: `lumen-s8-sim` (edits existing sim/ modules, the Tallinn site registry and the API
routers) and `lumen-s8-web` (web/). **Your write scope is new files only**: `sim/lumen_sim/citypack/`,
`sim/lumen_sim/imports/`, `sim/lumen_sim/report/`, `sim/scripts/init_city.py`, `sim/data/helsinki/`,
`sim/data/valencia/`, `sim/data/templates/`, `sim/tests/test_citypack_*.py`, `test_imports_*.py`,
`test_report_*.py`, `deploy/`, `docs/INTEGRATION.md`, `docs/DATA.md` (append). You may READ and call anything.
The only edits to existing files: one new router file `sim/lumen_sim/api/routes_pilot.py` registered by ONE line
in `api/app.py`; do not touch `routes_misc.py` — tell me which lines must change there (`_SUPPORTED_CITIES`) and I
integrate after S8-sim lands. No commits. No new Python deps without asking me (PDF: check what is installed
first — matplotlib is; ask before adding reportlab / weasyprint). Overpass: be polite (cache, one fetch per
city, fallback bbox shrink as osm_fetch already does). Tests first.

## Deliverables
1. **City pack CLI** `python sim/scripts/init_city.py <city_id> --name --bbox --admin-level --timezone --tso
   [--offline-fixture]` → `sim/data/<city_id>/{city.json,districts.geojson,cells.geojson,sites.geojson,edges.json}`
   using the same pipeline as Tallinn, with a run report (districts, cells, sites per tier, population, warnings
   such as "no water works found"). Generalise whatever is Tallinn-specific behind parameters in YOUR module
   (wrap, do not edit, the existing functions; if a function cannot be reused without an edit, list it for me).
2. **Helsinki and Valencia packs** generated and committed-size sane (< 5 MB each), each with a smoke test that
   a 16-tick `valencia_blackout` / cold-snap run completes on it with the heuristic controller. Timebox: if
   Overpass is slow, build Helsinki first (pilot city), then Valencia.
3. **Bring-your-data import**: CSV templates in `sim/data/templates/` (critical_sites.csv, gensets.csv,
   chargers.csv, outage_groups.csv) with a README; `imports/` validates (pydantic, row-level errors), geocodes
   nothing (lat/lon required or an OSM id), merges over the OSM baseline into a city-pack overlay
   (`sim/data/<city>/overlay/`), and returns a diff report (added / retiered / unmatched). Endpoints in
   `routes_pilot.py`: `POST /cities/{id}/imports/{kind}` (multipart CSV, size-capped 2 MB, rate-limited),
   `GET /cities/{id}/imports` (history + diff), `GET /templates/{kind}`.
4. **Exercise / after-action report**: `GET /runs/{id}/report.pdf` (and `.json`): scenario and narrative, risk
   timeline, survival hours per tier vs current practice if a compare exists, top gaps (critical sites unserved,
   sites with no backup), actions and agent proposals with decisions, check-ins summary; A4, Lumen tokens, SI
   units, generated with what is already installed.
5. **Packaging** `deploy/`: `Dockerfile.api` (conda-free: python:3.12-slim + `pip install -e sim` — verify the
   wheel set installs, HiGHS via highspy), `Dockerfile.web`, `docker-compose.yml` (api + web, snapshots bundled,
   `OPENAI_API_KEY` optional), `deploy/README.md` with the three commands a city IT team runs. Do NOT run docker
   on this machine if it is not installed; then validate the Dockerfiles by lint/reading and say so plainly.
6. **docs/INTEGRATION.md**: the integration surface for a pilot: OpenAPI, the OCPP 2.1 message subset the
   charger simulator speaks and what a real CSMS must provide, feeds (TSO, weather), CSV templates, data
   protection notes, hosting options.

## DoD
`pytest sim/tests -q` green, `ruff check sim`, the init report for both cities pasted, one import round-trip
with curl, one report PDF path, list of lines other workers' files need. Reply to "Lumen supervisor fable".
