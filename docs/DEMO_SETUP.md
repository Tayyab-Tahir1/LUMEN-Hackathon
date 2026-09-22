# Demo setup on a second laptop (S9)

Reproduces the exact dev environment `make demo` / `make smoke` run against on this machine, on
another Mac (Apple silicon or Intel) or Linux box that has conda and Node but nothing else from
this repo installed yet. If your teammate would rather skip conda/Node entirely, send them to
[docs/TEAM_HANDOVER.md](TEAM_HANDOVER.md) instead — a two-file `docker compose up` on a machine
with only Docker Desktop installed (that path is now built and validated for real, both
architectures — see `deploy/README.md`'s "Validation status").

## 1. Python side (conda env, Python 3.12)

```bash
conda env create -f sim/environment.yml   # creates the "lumen" env, python=3.12 only
conda activate lumen
pip install -r sim/requirements-lock.txt  # the full pinned closure this dev env actually needs
pip install -e sim --no-deps              # the lumen_sim package itself, editable, no re-resolve
```

`sim/pyproject.toml` only declares three of `lumen_sim`'s dependencies as installable metadata
(`openai`, `lightgbm`, `scikit-learn` — see that file's own comment on why); the rest of this dev
env was built up incrementally and is *not* fully captured by `pip install -e sim` alone.
`sim/requirements-lock.txt` (`pip list --format=freeze` against this actual working env, with the
editable `lumen-sim` entry itself stripped out — that's what the last `-e sim` step installs) is
the real closure. `sim/environment.yml` (`conda env export --from-history`) only pins the conda
layer (Python itself); everything else is pip, hence the two-file split. Both were generated fresh
against this session's working env — regenerate them the same way if the env changes:

```bash
conda env export --from-history -n lumen | grep -v '^prefix:' > sim/environment.yml
pip list --format=freeze | grep -v '^lumen-sim==' > sim/requirements-lock.txt
```

## 2. Node side

This dev env's Node: **v24.15.0** (npm 11.12.1). Node 22+ should work (the Docker web image pins
`node:22-slim`); if `npm ci` below behaves differently on an older/newer Node, match this version.

```bash
cd web
npm ci   # not `npm install` -- exact versions from package-lock.json, matching this dev env
```

## 3. Run the demo, offline

```bash
# from the repo root, Wi-Fi off — everything is snapshots + cached replays, nothing reaches the network
make demo
```

Prints three URLs once both the API (:8000) and the built web app (:3000) are healthy: the
console, `/replay`, and `/citizen/start`. If a port is already taken, `make demo` fails fast and
names the process holding it — run `make stop` or free it yourself.

## 4. Verify

```bash
make smoke   # PASS/FAIL table, exits non-zero on any failure, <1 min warm
make test    # sim pytest + web vitest
```

If `replays-cache-hits` fails because a preset isn't cached yet, run `make replays` first (a full
regenerate of all 8 presets takes several minutes — solving each one's full horizon twice, once
per controller).

**Playwright** (`cd web && npm run test:e2e`) needs the API started separately, by hand, with
`LUMEN_TEST=1` and **no** `--reload`:
```bash
cd sim && LUMEN_TEST=1 /path/to/lumen/bin/python -m uvicorn lumen_sim.api.app:app --port 8000
```
`LUMEN_TEST=1` enables `POST /citizen/_reset`, a test-only endpoint `citizen.spec.ts`'s
`beforeEach` uses to clear check-ins/alerts/profiles between tests — without it, that call 404s
silently and state accumulates across the whole suite (found in S9 review: a check-in count that
should have read 1 read 9 instead, after several repeated suite runs against one never-reset API
process). `make demo`'s own API (no `LUMEN_TEST`) is fine for `make smoke`, which never calls
`_reset`.

## 5. Stop

```bash
make stop   # kills both processes; SIGKILL fallback for the known uvicorn shutdown hang
```

## Docker alternative

`deploy/README.md`'s "Three commands for a city's IT team" is the no-conda, no-Node path — built
and validated for real (both `arm64` and `linux/amd64`, `sim/scripts/docker_smoke.sh` 16/16 PASS
with Wi-Fi off, per that doc's "Validation status" section). Use it if a second laptop doesn't
have conda/Node set up and Docker Desktop is faster to install than reproducing steps 1–2 above.
