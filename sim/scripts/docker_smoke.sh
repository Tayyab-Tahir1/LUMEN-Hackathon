#!/usr/bin/env bash
set -euo pipefail

# Container smoke test (docs/briefs/S9-lumen-ship.md deliverable 4). Brings the default (non-live)
# compose stack up from ALREADY-BUILT/PULLED images, waits for the API's own HEALTHCHECK, runs
# lumen-s9-demo's sim/scripts/smoke_demo.py against the running containers (health, 3 cities,
# applicable scenarios, an 8-tick lumen_milp run per city, all 8 replays as cache hits, offline
# agent proposals, a citizen profile/check-in/welfare round trip, the report PDF, /plant/adapters,
# and the 3 web routes -- see that script for the full list), prints its PASS/FAIL table, then
# always tears the stack down, PASS or FAIL. It does NOT build or pull images itself, on purpose --
# a stale image should never be silently rebuilt mid-smoke; run
# `docker compose -f deploy/docker-compose.yml build` (or `pull`) first.
#
# Usage (from the REPO ROOT):
#   sim/scripts/docker_smoke.sh [path-to-python-for-smoke_demo.py]
#
# The Python interpreter is only used to run smoke_demo.py OUTSIDE the containers, against their
# published ports -- it needs `httpx` (already in the `lumen` conda env; any interpreter with it
# works, e.g. system python3 with `pip install httpx` in a venv).

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="$ROOT_DIR/deploy/docker-compose.yml"
PY="${1:-/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python}"
SMOKE_PY="$ROOT_DIR/sim/scripts/smoke_demo.py"
export PATH="$HOME/.docker/bin:$PATH"

cleanup() {
  echo "--- docker compose down ---"
  docker compose -f "$COMPOSE_FILE" down
}
trap cleanup EXIT

echo "--- docker compose up -d (api, web) ---"
docker compose -f "$COMPOSE_FILE" up -d api web

echo "--- waiting for api HEALTHCHECK ---"
api_cid="$(docker compose -f "$COMPOSE_FILE" ps -q api)"
healthy=0
for i in $(seq 1 60); do
  status="$(docker inspect --format='{{.State.Health.Status}}' "$api_cid" 2>/dev/null || echo starting)"
  if [ "$status" = "healthy" ]; then
    echo "api healthy after $((i * 2))s"
    healthy=1
    break
  fi
  sleep 2
done
if [ "$healthy" -ne 1 ]; then
  echo "FAIL: api did not become healthy within 120s" >&2
  docker logs "$api_cid" --tail 60
  exit 1
fi

# Minimal curl-based fallback (brief: "if its script is not ready when you need it, write a
# minimal curl-based one and tell me") -- kept as a safety net in case smoke_demo.py moves or is
# absent in a checkout that predates it; the primary path below always prefers the real thing,
# which already covers far more than these five checks.
curl_fallback() {
  echo "--- smoke_demo.py not found at $SMOKE_PY -- running minimal curl fallback ---"
  local fail=0
  check() {
    local name="$1" url="$2" want="${3:-200}"
    local code
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$url" || echo 000)"
    if [ "$code" = "$want" ]; then
      printf '[PASS] %-28s -- %s (%s)\n' "$name" "$url" "$code"
    else
      printf '[FAIL] %-28s -- %s (got %s, want %s)\n' "$name" "$url" "$code" "$want"
      fail=1
    fi
  }
  check "health"            "http://localhost:8000/health"
  check "cities"             "http://localhost:8000/cities"
  check "replays"            "http://localhost:8000/replays"
  check "web:/console"       "http://localhost:3000/console"
  check "web:/replay"        "http://localhost:3000/replay"
  check "web:/citizen/start" "http://localhost:3000/citizen/start"
  return "$fail"
}

if [ -f "$SMOKE_PY" ]; then
  echo "--- smoke_demo.py ---"
  "$PY" "$SMOKE_PY" --api http://localhost:8000 --web http://localhost:3000
else
  curl_fallback
fi
