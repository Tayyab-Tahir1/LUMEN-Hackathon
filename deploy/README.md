# Deploying Lumen on the city's own premises

Two images, no cloud dependency (docs/PILOT.md §2, "runs on our premises, offline"): the API image
bundles every committed city pack (Tallinn, Helsinki, Valencia) and cached ML artifact, so a fresh
`up` is a working demo with no internet access required at all after the images are built.

**Validation status (S9, docs/briefs/S9-lumen-ship.md)**: built and run for real, both
architectures. `docker compose build` succeeds; both containers pass their own `HEALTHCHECK`;
`sim/scripts/docker_smoke.sh` (16 checks: health, cities, an 8-tick `lumen_milp` run per city, all
8 replays as cache hits, offline agent proposals, a citizen round trip, the report PDF, `/plant/
adapters`, the 3 web routes) is 16/16 PASS on this Mac with Wi-Fi off. `linux/amd64` (the
teammates' primary target, built under QEMU emulation on this arm64 Mac) boots and passes the same
health checks. See `docs/TEAM_HANDOVER.md` for the no-repo path and `deploy/RELEASE.md` for
publish/export. The S8 validation below (wheel resolution, dependency-closure test) predates this
and is kept for the reasoning trail, not because it's still the only evidence.

<details>
<summary>S8 pre-build validation (superseded by the real build above, kept for context)</summary>

What *was* verified without Docker, before Docker was available:

- Every package in `requirements-api.txt` was resolved and downloaded as a `manylinux_2_28`/
  `manylinux2014` `x86_64`/`cp312` wheel (`pip download --platform ... --only-binary=:all:`) --
  the exact wheel `python:3.12-slim` (Debian bookworm, glibc 2.36) needs, so `Dockerfile.api`'s
  `pip install` should not require a compiler.
- `geopandas` here uses `pyogrio`, not `fiona`/GDAL, as its vector I/O backend (confirmed from the
  dev conda env's installed packages) -- no system GDAL package needs adding to the image.
- `sim/pyproject.toml` only declares three of the packages the code actually imports (`openai`,
  `lightgbm`, `scikit-learn` -- see that file's own comment); `requirements-api.txt` is meant to be
  the complete set, installed *before* `pip install --no-deps -e ./sim` so the editable install
  doesn't trigger a second, incomplete dependency resolution.
- **Completeness is checked mechanically, not just by hand.** The first version of this file was
  wheel-verified but still incomplete -- it was missing `pulp` and `PyYAML` (both imported at
  `lumen_sim.api.app` import time), which would have failed the container at boot despite every
  *listed* package resolving fine. `sim/tests/test_deploy_requirements.py` now imports the app,
  walks `sys.modules` for every top-level third-party name, and asserts each is reachable from this
  file's full transitive dependency closure (not just its own direct listing) -- run it after
  adding a new import anywhere the API imports transitively, before assuming the image still boots.
- `web/package-lock.json` and `web/public/` exist, matching what `Dockerfile.web` copies.
- `docker-compose.yml` parses as valid YAML.

**Fix round 1 item 10** (still without Docker, so still reviewed/linted, not built):
- Both Dockerfiles now pin their base image by digest, not just the `3.12-slim`/`22-slim` tag
  (`python:3.12-slim@sha256:2f17...`, `node:22-slim@sha256:48e4...`) -- resolved against Docker
  Hub's registry HTTPS API directly (no local Docker needed to read a manifest digest), so a build
  today and a build next month use the exact same base layer instead of whatever the tag has
  drifted to by then.
- Both images now run as a non-root user (`lumen`, uid 10001, in `Dockerfile.api`; the `node` user
  `node:22-slim` already ships, in `Dockerfile.web`) and declare a `HEALTHCHECK` against `/health`
  / `http://localhost:3000` using each runtime's own stdlib HTTP client (no `curl` in either slim
  base image, so no package added just for the check).
- `docker-compose.yml`'s `web` service now depends on `api` with `condition: service_healthy`
  instead of the default "container started" -- `web`'s SSR pages call the API on first request, so
  starting `web` before `api` has actually passed its health check produced avoidable first-request
  errors right after `up`.
- The non-root user changes what a host-mounted volume needs: the `/app/sim/data` volume-mount
  example below is written as root by default, but the API process now runs as uid 10001 -- either
  `chown -R 10001:10001` the host directory once, or add a named volume (Docker creates and owns
  those correctly for the container's user automatically, unlike a bind mount of an
  already-existing host directory).

</details>

## Three commands for a city's IT team

```bash
# From the repository root:
cp deploy/.env.example deploy/.env   # optional: add OPENAI_API_KEY for the live LLM agent
docker compose -f deploy/docker-compose.yml up --build
# Open http://localhost:3000 (web) -- it talks to the API at http://localhost:8000
```

To stop: `docker compose -f deploy/docker-compose.yml down`.

**No repo checkout at all?** See `docs/TEAM_HANDOVER.md` -- a two-file `docker compose up` (pulls
from GHCR) or a `docker load` from a tar on a laptop with no internet, either way ending at the
same three URLs. `deploy/release/` is the folder that gets zipped/exported for that path;
`deploy/export.sh` builds it (`~/Desktop/lumen-s9-share/` by default, both architectures, tars +
launchers); `deploy/publish.sh` builds + pushes to GHCR (needs your own `docker login ghcr.io`
first, see `deploy/RELEASE.md`); `sim/scripts/docker_smoke.sh` is the up → healthcheck → smoke →
down loop this doc's validation section above ran.

## Notes

- `OPENAI_API_KEY` is optional. Unset, the Lumen agent falls back to its cached/offline mode
  (docs/PILOT.md §2) -- the rest of the twin (city packs, engine, KPIs, reports) needs no API key
  at all.
- `NEXT_PUBLIC_API_URL` is baked into the web image at *build* time (Next.js convention: anything
  prefixed `NEXT_PUBLIC_` ships in the client bundle, not read at container start). The default in
  `docker-compose.yml` (`http://localhost:8000`) assumes the browser and the containers are on the
  same machine with both ports published, which is the expected single-site pilot deployment (and
  the shape every teammate actually runs -- their own laptop, both ports published locally); a
  city serving the web app from a different host/port needs a different `--build-arg
  NEXT_PUBLIC_API_URL=...` and image rebuild, not a runtime env change. `web/next.config.ts` now
  sets `output: "standalone"` (S9) -- the web image ships a pruned server trace instead of the full
  `node_modules` tree, which took it from 1.79 GB to 424 MB; `NEXT_PUBLIC_OFFLINE=1` is also baked
  in by default so the shipped image always serves the basemap from the tiles already committed
  under `web/public/basemap/` rather than reaching out to a live tile service.
- The API image has no persistent volume: run history (`api/runs.py`'s `RunManager`) and
  bring-your-data CSV overlays (`sim/data/<city>/overlay/`) live only inside the container and are
  lost on `down` unless a volume is mounted over `/app/sim/data`. Add one before a pilot city
  uploads real data it wants to keep across restarts:
  ```yaml
  services:
    api:
      volumes:
        - lumen_data:/app/sim/data
  volumes:
    lumen_data:
  ```
- Bring-your-data CSV upload (docs/INTEGRATION.md) takes the raw file body, not a multipart form
  (`python-multipart` is not an installed dependency -- see docs/INTEGRATION.md for why and the
  one-line upgrade path if that changes).
- Hosting options: any host that can run two containers and expose two ports works (a city's own
  server room, a single VM, or a managed container service) -- nothing here requires a specific
  cloud provider, matching docs/PILOT.md §5's "no vendor lock-in" answer.
