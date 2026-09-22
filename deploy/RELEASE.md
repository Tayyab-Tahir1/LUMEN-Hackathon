# Release checklist (Tayyab only — do not create the GitHub release from a worker session)

Everything up to "create the release" is already done and verified this session
(docs/briefs/S9-lumen-ship.md). What's left needs your GitHub login / registry credentials.

## 1. Publish to GHCR (optional — registry publish is no longer the primary distribution path;
the exported tars in `~/Desktop/lumen-s9-share/` already work standalone, see §3below)

```bash
docker login ghcr.io -u tayyab-tahir1
# paste a Personal Access Token with `write:packages` scope when prompted -- never save it
# to a file, never let it end up in a commit or in this repo

deploy/publish.sh s9        # builds + pushes linux/amd64 + linux/arm64, tags "s9" and "latest"
```

Verify a teammate could actually pull afterward, from a different machine or after `docker rmi`:

```bash
docker pull ghcr.io/tayyab-tahir1/lumen-api:s9
docker pull ghcr.io/tayyab-tahir1/lumen-web:s9
```

By default GHCR packages are private to your account — go to
github.com/users/tayyab-tahir1/packages → each package → Package settings → change visibility
to **Public**, or add the teammates as collaborators, or they won't be able to pull at all.

## 2. Regenerate the share folder (already done once this session, re-run if code changed)

```bash
deploy/export.sh                      # -> ~/Desktop/lumen-s9-share/
```

Verified this session (rmi'd both images, `docker load` from the arm64 tar, `docker compose up`
from the bare folder, full `sim/scripts/smoke_demo.py` run — 16/16 PASS). Re-verify after any
rebuild: `docker rmi <api> <web>`, `docker load -i lumen-s9-<arch>.tar`, `docker compose up -d`,
smoke.

## 3. GitHub release

```bash
gh release create s9 \
  ~/Desktop/lumen-s9-share/lumen-s9-amd64.tar \
  ~/Desktop/lumen-s9-share/lumen-s9-arm64.tar \
  --title "Lumen s9 — shareable demo" \
  --notes "Docker images for the team. Unzip, docker load -i lumen-s9-<your-arch>.tar, then start.bat (Windows) / ./start.sh (Mac). See TEAM_HANDOVER.md."
```

Also zip and attach the small stuff (compose + launchers + docs, not the tars, which are already
individual assets above) so a teammate can grab one zip instead of six separate files:

```bash
cd ~/Desktop/lumen-s9-share
zip lumen-s9-compose-folder.zip docker-compose.yml .env.example start.bat stop.bat start.sh stop.sh TEAM_HANDOVER.md README.txt
gh release upload s9 lumen-s9-compose-folder.zip
```

## 4. Verify

- Download the release zip on a clean machine (or a fresh temp folder on this one) and follow
  `TEAM_HANDOVER.md` literally, starting from "download the zip" — this session already did that
  dry run from `/tmp` for the export-folder path and it worked end to end.
- Confirm both tar assets and the zip show up on the release page and are downloadable without
  being signed in as you (release assets on a public repo are public by default; if the repo
  itself is private, teammates need at least read access to it).

## What NOT to do

- Don't run `deploy/publish.sh` from an unattended/worker session — it needs your own `docker
  login` first and this brief explicitly reserves that action for you.
- Don't commit `.env` or any real `OPENAI_API_KEY` / `LUMEN_PLANT_TOKEN` value anywhere in this
  repo or in the release assets — the tars contain only the built images, no secrets; `.env`
  itself is never part of what's exported or pushed.
