# Bring-your-data CSV templates

Four templates for docs/PILOT.md Stage 1 ("own data, read-only"): a city uploads its real critical
site list, genset inventory, charger list, and rotating-outage group assignments to calibrate the
OSM-built twin to reality. Validation is row-level (pydantic, `lumen_sim.imports.models`); nothing
here geocodes an address -- every row needs either an explicit `lat`/`lon` or a reference to an
existing site already in the city pack (`osm_id`, matched against `Site.id` in
`sim/data/<city>/sites.geojson` -- despite the column name, this also matches a synthetic id such
as `synthetic-siren-...`, not only a literal `osm-*` id).

The example `osm_id`/`site_id`/`osm_site_id`/`cell_id` values below are real ids from the committed
`sim/data/tallinn/` pack (e.g. `osm-way-26856083` is Tallinn's "LTK Nakkuskliinik" hospital, `kesklinna-c6`
is a real Tallinn cell) -- upload them against `tallinn` to see a genuine match; against another
city's pack they will come back `unmatched`.

Upload with `POST /cities/{id}/imports/{kind}` -- the CSV as the **raw request body**, not a
multipart form field (`Content-Type: text/csv`, e.g. `curl --data-binary @file.csv -H
"Content-Type: text/csv" .../imports/critical_sites`; `python-multipart`, which `UploadFile`/
`File()` need, is not installed and this brief adds no new dependency without asking first -- see
docs/INTEGRATION.md). Capped at 2 MB and 5,000 rows, rate-limited. `kind` is one of
`critical_sites`, `gensets`, `chargers`, `outage_groups`, matching these filenames without the
extension. `GET /templates/{kind}` serves the template back. A successful import is merged over the
OSM baseline into `sim/data/<city>/overlay/<kind>.json` and returns a diff (added / retiered /
unmatched); `GET /cities/{id}/imports?limit=` lists import history newest-first, each entry with its
diff.

## critical_sites.csv

| column | required | notes |
|---|---|---|
| `id` | no | generated (`import-<kind>-<n>`, e.g. `import-critical_sites-1`) if blank |
| `osm_id` | one of `osm_id` / (`lat`+`lon`) | must match an existing `Site.id` in the city pack to retier/update it, else the row is `unmatched` |
| `name` | yes | |
| `tier` | yes | one of `T0D`, `T0`, `T1`, `T2`, `T3`, `T4` |
| `kind` | yes | free text, e.g. `hospital`, `water_works`, `shelter` |
| `lat` / `lon` | one of `osm_id` / (`lat`+`lon`) | WGS84 degrees |
| `floor_area_m2` | no | used by `synth_loads` demand synthesis if present |
| `backup_genset_kw` / `backup_fuel_hours` | no | if the site's own genset isn't listed separately in `gensets.csv` |

## gensets.csv

| column | required | notes |
|---|---|---|
| `id` | no | generated if blank |
| `site_id` | yes | a `critical_sites.csv` `id` from this same import, or an existing `osm_id` |
| `kw` | yes | rated output, > 0 |
| `fuel_hours` | yes | full-tank runtime at rated output, >= 0 |
| `min_load_frac` | no | default `0.3` (docs/DATA.md's hospital-genset convention) |

## chargers.csv

| column | required | notes |
|---|---|---|
| `id` | no | generated if blank |
| `name` | yes | |
| `osm_id` / (`lat`+`lon`) | one of the two | same matching rule as `critical_sites.csv` |
| `max_kw` | yes | per-connector rated power, > 0 |
| `connector_count` | no | default `1` |
| `bidirectional` | no | `true`/`false`, default `false` -- V2G-capable per docs/PILOT.md stage 2 |

## outage_groups.csv

Overrides which Lviv-style rotation group (`partition.GROUP_IDS`, `"<1-6>.<1-2>"`) a cell belongs
to, or reassigns the cell a named OSM site sits in.

| column | required | notes |
|---|---|---|
| `cell_id` / `osm_site_id` | one of the two | a `Cell.id` directly, or a `Site.id` -- resolved to that site's own `cell_id` at merge time and written into the overlay alongside the original `osm_site_id` |
| `group_id` | yes | one of `partition.GROUP_IDS`, e.g. `3.2` |
