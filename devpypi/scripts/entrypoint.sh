#!/usr/bin/env bash
set -euo pipefail

SERVERDIR=${DEVPI_SERVERDIR:-/data}
SEED_DIR=${DEVPI_SEED_DIR:-/opt/devpi-seed}
PASSWORD=${DEVPI_PASSWORD:-changeme}
HOST=${DEVPI_HOST:-0.0.0.0}
PORT=${DEVPI_PORT:-3141}
IMPORT_DIR=${IMPORT_DIR:-/import}
IMPORT_POLL_SECONDS=${IMPORT_POLL_SECONDS:-30}
SCRIPTS_DIR=$(cd "$(dirname "$0")" && pwd)
poll_pid=""

mkdir -p "$SERVERDIR" "$IMPORT_DIR"

# OpenShift may run as a random UID without a writable home.
export HOME=/tmp/devpi-home
mkdir -p "$HOME"

server_initialized() {
  [[ -e "${SERVERDIR}/.nodeinfo" ]] || [[ -e "${SERVERDIR}/.serverversion" ]]
}

if ! server_initialized; then
  echo "Initializing ${SERVERDIR} from baked seed ${SEED_DIR}"
  if [[ -d "$SEED_DIR" ]] && [[ -n "$(ls -A "$SEED_DIR" 2>/dev/null || true)" ]]; then
    cp -a "$SEED_DIR"/. "$SERVERDIR"/
  else
    echo "No baked seed found; running devpi-init"
    devpi-init --serverdir "$SERVERDIR" --root-passwd "$PASSWORD"
  fi
else
  echo "Using existing server data in ${SERVERDIR}"
fi

listen_host=$HOST
# Import scripts talk to loopback even when the server binds 0.0.0.0
client_host=127.0.0.1

devpi-server --serverdir "$SERVERDIR" --host "$listen_host" --port "$PORT" &
server_pid=$!

shutdown() {
  if [[ -n "${poll_pid}" ]]; then
    kill "$poll_pid" 2>/dev/null || true
  fi
  kill "$server_pid" 2>/dev/null || true
  wait "$server_pid" 2>/dev/null || true
}
trap shutdown TERM INT

python3 "$SCRIPTS_DIR/wait_devpi.py" "http://${client_host}:${PORT}/+status" 90

DEVPI_HOST="$client_host" DEVPI_PORT="$PORT" IMPORT_DIR="$IMPORT_DIR" \
  DEVPI_PASSWORD="$PASSWORD" DEVPI_SERVERDIR="$SERVERDIR" \
  "$SCRIPTS_DIR/import-wheels.sh" || true

if [[ "${IMPORT_POLL_SECONDS}" -gt 0 ]]; then
  (
    while true; do
      sleep "$IMPORT_POLL_SECONDS"
      DEVPI_HOST="$client_host" DEVPI_PORT="$PORT" IMPORT_DIR="$IMPORT_DIR" \
        DEVPI_PASSWORD="$PASSWORD" DEVPI_SERVERDIR="$SERVERDIR" \
        "$SCRIPTS_DIR/import-wheels.sh" || true
    done
  ) &
  poll_pid=$!
fi

wait "$server_pid"
