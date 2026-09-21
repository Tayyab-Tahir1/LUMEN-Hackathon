# Integration surface for a pilot (S8)

What a city IT team or charge-point operator actually has to connect to, if it moves from
docs/PILOT.md's Stage 0 tabletop exercise into Stage 1/2. Nothing here needs the DSO, SCADA, or a
grid-control path -- see docs/PILOT.md sec1/sec5 for why.

## 1. OpenAPI

The full REST surface is self-describing: `GET /openapi.json` on a running API
(`docker compose -f deploy/docker-compose.yml up`, or `make api` in dev) is the source of truth,
and `/docs` serves the interactive Swagger UI. `docs/API.md` narrates the endpoints already shipped
through S7; this brief (S8) adds five more, all under the `pilot` tag:

| Endpoint | Purpose |
|---|---|
| `GET /templates/{kind}` | Downloads a bring-your-data CSV template (`critical_sites`, `gensets`, `chargers`, `outage_groups`) |
| `POST /cities/{city_id}/imports/{kind}` | Validates and merges an uploaded CSV over the city's OSM baseline |
| `GET /cities/{city_id}/imports` | Import history (every past upload's added/retiered/unmatched diff) |
| `GET /runs/{run_id}/report.json` | Exercise / after-action report as JSON |
| `GET /runs/{run_id}/report.pdf` | Same report, rendered as an A4 PDF |

## 2. Bring-your-data CSV import

Four templates, one per real-world inventory list a city already has (docs/PILOT.md Stage 1):
`critical_sites.csv`, `gensets.csv`, `chargers.csv`, `outage_groups.csv`. Full column reference is
in `sim/data/templates/README.md`; nothing is geocoded server-side -- a row supplies either an
explicit `lat`/`lon` or a reference (`osm_id`/`site_id`/`osm_site_id`) to a site the city pack
already has.

**Upload shape.** `POST /cities/{id}/imports/{kind}` takes the CSV as the **raw request body**
(`Content-Type: text/csv`), not a multipart form field -- `python-multipart` (FastAPI's
`UploadFile` dependency) is not an installed dependency, and adding one needs sign-off per this
project's rules. A raw body is one line of curl and needs no browser `<form>` polyfill either way:

```bash
curl -X POST http://localhost:8000/cities/helsinki/imports/critical_sites \
  -H "Content-Type: text/csv" \
  --data-binary @critical_sites.csv
```

A non-`text/csv` `Content-Type` is rejected with `415`; a file over 2 MB is rejected with `413`;
more than 20 POSTs in 10 seconds from one client is rejected with `429` (the existing
`api.rate_limit` dependency, reused unchanged). A row-level validation failure returns `422` with
every bad row's number and message -- nothing is partially merged on a `422`; fix and re-upload the
whole file.

**If real multipart uploads become worth the dependency later**, the upgrade is small: add
`python-multipart` to `deploy/requirements-api.txt`, change `import_city_data`'s signature from
`request: Request` to `file: UploadFile = File(...)`, and read `await file.read()` instead of
`await request.body()` -- the validation/merge/diff logic underneath (`lumen_sim.imports`) does not
change at all.

**Merge semantics.** A successful upload is merged over any previous overlay for that `kind` at
`sim/data/<city>/overlay/<kind>.json` (keyed by row `id`, generated deterministically from upload
order if the CSV left it blank) and appended to `sim/data/<city>/overlay/history.json`. The diff
reports `added` (new ids), `retiered` (an existing id's fields changed -- named for the common case
of a critical site's tier changing, though the same field applies to any changed row), and
`unmatched` (a row's `osm_id`/`site_id`/`osm_site_id` reference doesn't match anything in the OSM
baseline or a `critical_sites` row imported earlier in the same city). The overlay is **not** wired
into a scenario run yet -- that is a real next step (see "Not yet integrated" below), scoped out of
this brief.

## 3. OCPP 2.x subset the charger simulator speaks

`sim/lumen_sim/data/chargers.py`'s `Charger`/`apply_*` functions mirror the subset of OCPP 2.x
message semantics the engine actually needs, so a real Charging Station Management System (CSMS)
can be swapped in later behind the same interface without an engine change:

| Lumen function | OCPP 2.x message | What a real CSMS must send/support |
|---|---|---|
| `apply_boot_notification(id, cell_id, max_kw)` | `BootNotification` | Registers a charge point with its rated power |
| `apply_status_notification(charger, status)` | `StatusNotification` | `connectorStatus` in `{Available, Preparing, Charging, SuspendedEVSE, Finishing, Faulted}` (a subset of the full OCPP enum) |
| `apply_transaction_event(charger, connected)` | `TransactionEvent` (Started/Ended) | A vehicle plug-in/unplug event; unplugging always zeroes the setpoint |
| `set_charging_profile(charger, setpoint_kw)` | `SetChargingProfile` | A signed power limit -- **negative means discharge (V2G/bidirectional)**, clamped to the charger's `max_kw`; a disconnected charger is always forced to zero regardless of the requested setpoint |

`ChargerFleet.aggregate_to_cluster_kw` / `disaggregate_cluster_setpoint` roll individual chargers up
into one cluster setpoint the dispatch engine commands, and split a cluster setpoint back down
across connected chargers proportional to remaining headroom. A real CSMS integration needs, at
minimum: (1) a `BootNotification` webhook/poll so Lumen learns a charger's `max_kw` and V2G
capability, (2) `StatusNotification` push or poll for connect/disconnect and fault state, and (3) a
`SetChargingProfile` (or equivalent OCPP 2.1 `ChargingProfile`/ISO 15118 bidirectional signal) write
path -- Lumen never issues a command outside a human-approved plan (docs/PILOT.md sec1's autonomy
cap; this brief adds no new autonomy).

## 4. Feeds

Both already exist and both already work with no API key -- a pilot needs no new credential for
either:

- **Weather** -- `sim/lumen_sim/data/weather.py`, Open-Meteo, an n x n lat/lon grid over the city's
  bbox, 72 h hourly. `fetch(city, live=True)` re-fetches; `fetch(city)` (default) replays the
  committed offline snapshot under `sim/data/live/` -- one file per city (`weather_snapshot.json`
  for Tallinn, `weather_snapshot_<city_id>.json` for the others, fix round 1 Phase B item 13: before
  this, `fetch(city, live=False)` ignored `city` entirely and always served Tallinn's snapshot
  mislabeled as whichever city was asked). `GET /weather/{city_id}` exposes this; Helsinki and
  Valencia both have a committed offline snapshot already.
- **Grid (TSO)** -- `sim/lumen_sim/data/elering.py`, the Elering dashboard API (frequency,
  production, consumption, balance, Nord Pool day-ahead price) for Estonia specifically. **This is
  Estonia-only** -- Helsinki's TSO is Fingrid and Valencia's is Red Electrica de Espana (REE,
  Spain), neither of which this client talks to. A Helsinki/Valencia pilot's live grid precursor
  feed is a real integration gap, not a documented simplification already covered elsewhere: Fingrid
  publishes an open real-time API (data.fingrid.fi) and REE publishes ESIOS
  (api.esios.ree.es) -- both would need their own client module mirroring `elering.py`'s shape
  (`fetch()`/`fetch(live=True)`, committed offline snapshot fallback), out of this brief's scope.
  `GET /cities/{city_id}/grid-live` (fix round 1 Phase B item 13) makes this gap explicit at the API
  level instead of silent: Tallinn gets a real `grid_live` snapshot, every other city gets
  `grid_live: null` plus a `note` explaining why -- `/grid/live` (no `city_id`, Tallinn-only) is
  unchanged for existing callers.

## 5. CSV templates

Covered in full in section 2 above and `sim/data/templates/README.md`; templates are served live
from the running API at `GET /templates/{kind}` so a city always downloads the version matching its
deployed API, not a possibly-stale copy from this repo.

## 6. Data protection notes

Per docs/PILOT.md sec5's DPIA outline, restated for what this brief specifically adds:

- **`critical_sites.csv`/`chargers.csv` carry no personal data** by design -- they describe
  physical sites and assets, not residents. A city should still avoid `name` fields that
  incidentally identify a private individual (e.g. "John's home charger").
- **The CSV upload endpoint and overlay files are not encrypted at rest** in this hackathon-scope
  image -- `sim/data/<city>/overlay/` is plain JSON on the container's filesystem. A pilot handling
  anything more sensitive than public-facility inventories should mount that path on encrypted
  storage and restrict who can reach the API port (it has no auth layer at all yet, matching the
  rest of the existing API surface -- see docs/API.md).
- **No new tracking**: the import endpoints log to `overlay/history.json` (what was imported, when,
  by diff) but do not log the uploading IP beyond what `api.rate_limit` already keeps in memory for
  its 10-second window, which is never persisted to disk.
- **Retention**: overlay files persist for the container's lifetime (see `deploy/README.md`'s
  volume-mount note) or until a city asks for deletion -- no automatic expiry exists yet.

## 7. Hosting options

No cloud dependency and no vendor lock-in (docs/PILOT.md sec5): `deploy/docker-compose.yml` runs
on a city's own server room, a single VM, or any managed container host. Data formats throughout
are open (GeoJSON, CSV, OpenAPI, OCPP-shaped) so a city keeps its city pack and can move it to a
different host without Lumen's involvement. See `deploy/README.md` for the exact commands and the
current validation status of the two Dockerfiles (written and wheel-verified, not built -- Docker
is not installed on the machine this brief was built on).

## Now integrated (fix round 1 Phase B, was "not yet" above)

- The CSV overlay (section 2) is now read on the run path: `POST /runs {city_id}` (default
  `"tallinn"`) applies `city_id`'s overlay by default -- `lumen_sim.imports.apply.
  load_city_with_overlay` (added sites, retiered/enriched sites by `osm_id`) and `apply_der_overlay`
  (gensets, wired to their referenced site) -- unless `baseline: true` is passed, which runs the
  untouched OSM pack instead. `GET /runs/{id}` reports `overlay_summary` (row counts per kind) so a
  client can tell whether a run used any imported data without re-fetching the diff history.
- `outage_groups.csv` rows now override the named cells' `group_id` the same way, applied by
  `load_city_with_overlay` alongside `critical_sites`/`chargers`.
- New sites from an import are assigned to their nearest cell by centroid lat/lon distance -- an
  approximation, not the exact polygon-containment `data.partition.assign_points_to_cells` uses at
  pack-build time (see `imports/apply.py`'s module docstring for why that tradeoff is fine here).

## Not yet integrated (explicitly out of this brief's scope)

- Fingrid/REE live grid clients (section 4) do not exist yet -- `GET /cities/{id}/grid-live` makes
  the resulting `grid_live: null` explicit at the API level instead of silently missing, with a
  `note` explaining why, for every city but Tallinn.
- `sim/lumen_sim/ml/forecast.py`'s demand/PV forecast (`GET /forecasts/{city_id}`) is still the same
  city-agnostic synthetic-climatology fallback for every city (it was never Tallinn-specific data
  to begin with, so there is no per-city gap the way weather/grid-live had) -- a real per-city
  forecast model is future ML work, not a Phase B integration gap.
