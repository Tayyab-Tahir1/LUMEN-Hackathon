# S9 brief — worker `lumen-s9-ship` (Sonnet) — shareable Docker image + team handover

Why (Tayyab, 22 Sep): he may not be at the hackathon; teammates must be able to run the whole demo from a
Docker image on their own laptop with no conda, no node, no repo knowledge, and no help from him.
Read first: deploy/README.md, deploy/Dockerfile.api, deploy/Dockerfile.web, deploy/docker-compose.yml,
docs/PILOT.md, docs/LIVE.md ("Demo on stage"), docs/briefs/S9-lumen-demo.md (the other worker builds `make
demo` / `make smoke` / DEMO_SCRIPT.md in parallel — reuse its smoke script inside the container, do not
duplicate), docs/API.md, web/README.md. Docker Desktop is being installed by Tayyab now; until `docker version`
works, prepare everything and validate by reading; then build for real.
Rules: no commits; no new Python deps (the image installs deploy/requirements-api.txt); do not edit files
owned by the parallel workers (`Makefile`, `sim/scripts/smoke_demo.py`, docs/DEMO_*.md → `lumen-s9-demo`;
`sim/lumen_sim/optim/`, `engine/tick_dispatch.py`, `engine/dispatch.py` → `lumen-s9-prevent`). Your scope:
`deploy/`, `.dockerignore`, `web/next.config.ts` (only if needed for `output: "standalone"` / API base URL),
`docs/TEAM_HANDOVER.md`, `sim/scripts/docker_smoke.sh`. Never bake a key into an image; `.env` stays out.

## Deliverables
1. **Build for real** (arm64 first, then `--platform linux/amd64` too, teammates may have Intel Macs / Windows):
   `docker compose build`; fix whatever breaks (dependency closure, geopandas / pyogrio wheels, HiGHS, pandapower,
   the web standalone output, `NEXT_PUBLIC_API_URL` at build vs run time — prefer a runtime-configurable API
   base so one web image works on any host). Non-root user, HEALTHCHECK, `condition: service_healthy`,
   pinned bases (already there — keep).
2. **One image or two, your call, but ONE command for the team**: `docker compose up` from a folder that
   contains only `docker-compose.yml` + `.env.example`, pulling images from **GitHub Container Registry**
   (`ghcr.io/tayyab-tahir1/lumen-api`, `lumen-web`, tags `s9` and `latest`). Add a `deploy/publish.sh` that
   builds multi-arch and pushes (`docker buildx`, `docker login ghcr.io` with a PAT — the login is Tayyab's
   action; document it, never store the token). Also `deploy/export.sh` producing `lumen-s9-<arch>.tar`
   (`docker save`) + `docker load` instructions for a laptop with no registry access at the venue.
3. **Everything the demo needs is inside the image**: snapshots, all 3 city packs, the 8 cached replays, the
   agent transcript cache, ML artifacts + manifest, basemap tiles, `LUMEN_TEST` off, `OPENAI_API_KEY` optional
   (offline agent mode by default — verify the proposal card still appears from the cached transcripts).
   `make demo-live` equivalent: a third compose service `emulator` (profile `live`) running
   `sim/scripts/scada_emulator.py` against the api with the token from `.env`, so `docker compose --profile live
   up` shows beat 5 of the stage script.
4. **Container smoke** `sim/scripts/docker_smoke.sh`: `docker compose up -d`, wait for healthy, run the smoke
   checks from `lumen-s9-demo`'s script against the containers (if its script is not ready when you need it,
   write a minimal curl-based one and tell me), print PASS / FAIL, `docker compose down`. Run it on this Mac with
   Wi-Fi off.
5. **`docs/TEAM_HANDOVER.md`** — written for a teammate who has never opened this repo: install Docker Desktop
   (links for Mac Apple silicon / Intel / Windows, the one setting to change: memory ≥ 6 GB), get the compose
   folder (a zip in the GitHub release or the two files pasted), `docker compose up`, the three URLs, the
   4-beat stage script in short form with the query-param URLs, what to do when X fails (port busy, image pull
   fails → `docker load` the tar, API unhealthy → logs command, Wi-Fi down → everything is offline anyway), how
   to enable the live LLM agent (put the key in `.env`, restart), how to run the SCADA-emulator beat, how to
   stop and reset (`docker compose down -v`), where the after-action PDF is, and a one-line answer per likely
   jury question pointing at the relevant screen. Keep it under two pages; commands in fenced blocks. Add a
   pointer to it at the top of README.md's Quick start (one line, your only README edit).
6. **Release**: `deploy/RELEASE.md` checklist for Tayyab: publish.sh → GitHub release `s9` with the compose
   zip + the tar files as assets → verify a teammate can pull. Do not create the release yourself.

## DoD
`docker compose build` (both arches) output tail, `docker images` sizes, `sim/scripts/docker_smoke.sh` PASS
table on this Mac with Wi-Fi off, `docker compose --profile live up` shows degraded cells in the console,
`docs/TEAM_HANDOVER.md` reviewed by you as if you were the teammate (follow it literally from a fresh folder
in /tmp). Reply to "Lumen supervisor fable" with outputs and image sizes. Stop containers when accepted.
