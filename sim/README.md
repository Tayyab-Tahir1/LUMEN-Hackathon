# lumen_sim

Python package for the Lumen blackout-survivability simulator: domain model, data pipeline,
scenario engine, dispatch optimiser, and API. Always use the `lumen` conda environment
(`/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python`) — never a global or system interpreter.

## Commands

Run these from the `sim/` directory.

```bash
# Run the test suite (no network calls)
PY -m pytest -q

# Lint
PY -m ruff check .

# Rebuild a city snapshot from OpenStreetMap (network call, run manually when the data
# needs refreshing — see docs/DATA.md)
PY -m lumen_sim.data.overpass --city tallinn

# Rebuild from already-cached raw Overpass responses instead (no network call) — useful
# after a parsing/geometry code change
PY -m lumen_sim.data.overpass --city tallinn --from-cache
```

Where `PY` is `/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python`.
