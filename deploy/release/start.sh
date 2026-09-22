#!/usr/bin/env bash
set -euo pipefail
# Lumen -- one-click start (Mac/Linux). Secondary to start.bat -- Tayyab's own machine.
cd "$(dirname "${BASH_SOURCE[0]}")"

echo "=== Checking Docker is running ==="
if ! docker version >/dev/null 2>&1; then
  echo "Docker Desktop does not seem to be running. Start it, wait for it to finish starting, then re-run this script."
  exit 1
fi

echo "=== Starting Lumen (api + web) ==="
docker compose up -d

echo "=== Waiting for the API to become healthy ==="
api_cid="$(docker compose ps -q api)"
for i in $(seq 1 60); do
  status="$(docker inspect --format='{{.State.Health.Status}}' "$api_cid" 2>/dev/null || echo starting)"
  [ "$status" = "healthy" ] && break
  if [ "$i" -eq 60 ]; then
    echo "API did not become healthy within 2 minutes. Run: docker compose logs api"
    exit 1
  fi
  sleep 2
done

echo
echo "=== Lumen is up ==="
echo "  Console: http://localhost:3000/console"
echo "  Replay:  http://localhost:3000/replay"
echo "  Citizen: http://localhost:3000/citizen/start"
open "http://localhost:3000/console" 2>/dev/null || true
