#!/usr/bin/env bash
# S9 demo lifecycle: `make demo` / `make demo-live` / `make stop` (docs/briefs/S9-lumen-demo.md item 1).
# State lives in .demo/ at the repo root (pid + log files), never committed.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
PY="/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python"
DEMO_DIR="$ROOT_DIR/.demo"
API_PORT=8000
WEB_PORT=3000

mkdir -p "$DEMO_DIR"

port_holder() {
  lsof -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | awk 'NR==2 {print $1, $2}'
}

fail_if_port_busy() {
  local port="$1"
  local holder
  holder="$(port_holder "$port")"
  if [ -n "$holder" ]; then
    echo "ERROR: port $port is already in use by: $holder" >&2
    echo "Run 'make stop' first, or kill that process yourself." >&2
    exit 1
  fi
}

wait_for_http() {
  local url="$1" timeout_s="$2" log_file="$3" label="$4"
  local deadline=$((SECONDS + timeout_s))
  while [ "$SECONDS" -lt "$deadline" ]; do
    if curl -fsS -o /dev/null "$url" 2>/dev/null; then
      return 0
    fi
    sleep 1
  done
  echo "ERROR: $label did not become healthy within ${timeout_s}s ($url)" >&2
  echo "--- tail of $log_file ---" >&2
  tail -n 40 "$log_file" >&2 2>/dev/null
  return 1
}

start_api() {
  # bash 3.2 (macOS default) treats an empty array expansion as an unbound-variable error under
  # `set -u`, so a single optional "KEY=VALUE" string (possibly empty) is used instead of an array.
  local extra_env="${1:-}"
  fail_if_port_busy "$API_PORT"
  echo "Starting API on :$API_PORT (no --reload)..."
  (
    cd "$ROOT_DIR/sim" || exit 1
    env ${extra_env:+"$extra_env"} nohup "$PY" -m uvicorn lumen_sim.api.app:app --port "$API_PORT" \
      >"$DEMO_DIR/api.log" 2>&1 &
    echo $! >"$DEMO_DIR/api.pid"
  )
  wait_for_http "http://localhost:$API_PORT/health" 30 "$DEMO_DIR/api.log" "API" || exit 1
}

start_web() {
  fail_if_port_busy "$WEB_PORT"
  echo "Building web app (NEXT_PUBLIC_OFFLINE=1)..."
  (
    cd "$ROOT_DIR/web" || exit 1
    NEXT_PUBLIC_OFFLINE=1 npm run build
  )
  if [ $? -ne 0 ]; then
    echo "ERROR: web build failed" >&2
    exit 1
  fi
  echo "Starting web app on :$WEB_PORT..."
  (
    cd "$ROOT_DIR/web" || exit 1
    nohup npm start -- -p "$WEB_PORT" >"$DEMO_DIR/web.log" 2>&1 &
    echo $! >"$DEMO_DIR/web.pid"
  )
  wait_for_http "http://localhost:$WEB_PORT" 30 "$DEMO_DIR/web.log" "web" || exit 1
}

wait_for_session_id() {
  local log_file="$1" timeout_s="$2"
  local deadline=$((SECONDS + timeout_s))
  local line
  while [ "$SECONDS" -lt "$deadline" ]; do
    line="$(grep -m1 '"session_id"' "$log_file" 2>/dev/null)"
    if [ -n "$line" ]; then
      "$PY" -c "import json, sys; print(json.loads(sys.argv[1])['session_id'])" "$line"
      return 0
    fi
    sleep 1
  done
  return 1
}

print_urls() {
  echo ""
  echo "Demo is up:"
  echo "  console:       http://localhost:$WEB_PORT/console"
  echo "  replay:        http://localhost:$WEB_PORT/replay"
  echo "  citizen start: http://localhost:$WEB_PORT/citizen/start"
}

cmd_up() {
  start_api
  start_web
  print_urls
}

cmd_up_live() {
  local token="${LUMEN_PLANT_TOKEN:-}"
  if [ -z "$token" ]; then
    token="$(openssl rand -hex 24)"
  fi
  start_api "LUMEN_PLANT_TOKEN=$token"
  start_web
  echo "Starting SCADA emulator (beat 5)..."
  (
    cd "$ROOT_DIR" || exit 1
    env "LUMEN_PLANT_TOKEN=$token" nohup "$PY" sim/scripts/scada_emulator.py \
      --api "http://127.0.0.1:$API_PORT" --controller lumen_milp --ticks 24 \
      --accel 900 --freeze-from 8 --freeze-cells 3 --ocpp-port 0 \
      >"$DEMO_DIR/emulator.log" 2>&1 &
    echo $! >"$DEMO_DIR/emulator.pid"
  )
  print_urls
  echo "  LUMEN_PLANT_TOKEN=$token   (not written to .env — export it yourself if you need it elsewhere)"

  # The emulator's own session id IS a run id (docs/LIVE.md) -- the console can now attach to it
  # directly via ?run=, instead of the operator hand-copying a JSON line off stderr (S9 supervisor
  # follow-up: "make demo-live prints ... the ready-made console URL").
  echo "Waiting for the SCADA emulator's session id..."
  local session_id
  if session_id="$(wait_for_session_id "$DEMO_DIR/emulator.log" 30)"; then
    echo "  session id: $session_id"
    echo "  attached console: http://localhost:$WEB_PORT/console?run=$session_id"
  else
    echo "  WARNING: could not read the emulator's session id from $DEMO_DIR/emulator.log within 30s" >&2
    echo "  check the log directly: tail -f $DEMO_DIR/emulator.log" >&2
  fi
}

kill_pidfile() {
  local pidfile="$1" label="$2"
  [ -f "$pidfile" ] || return 0
  local pid
  pid="$(cat "$pidfile" 2>/dev/null)"
  [ -n "$pid" ] || { rm -f "$pidfile"; return 0; }
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$pidfile"
    return 0
  fi
  echo "Stopping $label (pid $pid)..."
  kill "$pid" 2>/dev/null
  local waited=0
  while kill -0 "$pid" 2>/dev/null && [ "$waited" -lt 8 ]; do
    sleep 1
    waited=$((waited + 1))
  done
  if kill -0 "$pid" 2>/dev/null; then
    echo "  $label did not exit cleanly -- SIGKILL (known uvicorn shutdown hang)"
    kill -9 "$pid" 2>/dev/null
  fi
  rm -f "$pidfile"
}

cmd_down() {
  local found=0
  for pf in "$DEMO_DIR"/api.pid "$DEMO_DIR"/web.pid "$DEMO_DIR"/emulator.pid; do
    [ -f "$pf" ] && found=1
  done
  kill_pidfile "$DEMO_DIR/emulator.pid" "SCADA emulator"
  kill_pidfile "$DEMO_DIR/api.pid" "API"
  kill_pidfile "$DEMO_DIR/web.pid" "web"

  # Belt-and-suspenders: anything still listening on our ports after pidfile cleanup.
  for port in "$API_PORT" "$WEB_PORT"; do
    local holder
    holder="$(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null)"
    if [ -n "$holder" ]; then
      echo "Port $port still held by pid(s) $holder -- SIGKILL"
      echo "$holder" | xargs -r kill -9
      found=1
    fi
  done

  if [ "$found" -eq 0 ]; then
    echo "Nothing was running."
  else
    echo "Stopped."
  fi
}

case "${1:-}" in
  up) cmd_up ;;
  up-live) cmd_up_live ;;
  down) cmd_down ;;
  *)
    echo "Usage: $0 {up|up-live|down}" >&2
    exit 1
    ;;
esac
