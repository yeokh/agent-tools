#!/usr/bin/env bash
set -euo pipefail

REQ_DIR=${REQ_DIR:-/opt/requirements}
VENDOR_DIR=${VENDOR_DIR:-/opt/vendor}
PACKAGES_DIR=${PACKAGES_DIR:-/packages}
SERVERDIR=${DEVPI_SERVERDIR:-/data}
PASSWORD=${DEVPI_PASSWORD:-changeme}
HOST=${DEVPI_HOST:-127.0.0.1}
PORT=${DEVPI_PORT:-3141}
SCRIPTS_DIR=$(cd "$(dirname "$0")" && pwd)

mkdir -p "$PACKAGES_DIR" "$SERVERDIR"
export HOME=/tmp/devpi-home
mkdir -p "$HOME"

python3 "$SCRIPTS_DIR/collect_requirements.py" \
  "$REQ_DIR" /tmp/combined-requirements.txt /tmp/python-versions.txt

mapfile -t PYS < /tmp/python-versions.txt
if [[ ${#PYS[@]} -eq 0 ]]; then
  PYS=(3.11 3.12)
fi

download_wheels() {
  local py=$1
  local abi="cp${py//./}"
  echo "Downloading Linux x86_64 wheels for CPython ${py} (${abi})"
  pip download \
    -r /tmp/combined-requirements.txt \
    --dest "$PACKAGES_DIR" \
    --python-version "$py" \
    --platform manylinux2014_x86_64 \
    --platform manylinux_2_17_x86_64 \
    --platform manylinux_2_28_x86_64 \
    --implementation cp \
    --abi "$abi" \
    --only-binary=:all:
}

if [[ -s /tmp/combined-requirements.txt ]]; then
  wheel_ok=0
  for py in "${PYS[@]}"; do
    if download_wheels "$py"; then
      wheel_ok=1
    else
      echo "Wheel-only download failed for Python ${py}; continuing" >&2
    fi
  done
  if [[ "$wheel_ok" -eq 0 ]]; then
    echo "Falling back to unconstrained pip download (wheels + sdists for build Python)"
    pip download -r /tmp/combined-requirements.txt --dest "$PACKAGES_DIR"
  else
    echo "Also fetching sdists / remaining deps for packages without matching wheels"
    pip download -r /tmp/combined-requirements.txt --dest "$PACKAGES_DIR" || true
  fi
else
  echo "No requirements found under ${REQ_DIR}; initializing an empty index"
fi

if [[ -d "$VENDOR_DIR" ]]; then
  find "$VENDOR_DIR" -type f \( -name '*.whl' -o -name '*.tar.gz' -o -name '*.zip' \) \
    -exec cp -n {} "$PACKAGES_DIR"/ \; || true
fi

devpi-init --serverdir "$SERVERDIR" --root-passwd "$PASSWORD"

devpi-server --serverdir "$SERVERDIR" --host "$HOST" --port "$PORT" &
seed_pid=$!
trap 'kill "$seed_pid" 2>/dev/null || true' EXIT

python3 "$SCRIPTS_DIR/wait_devpi.py" "http://${HOST}:${PORT}/+status" 90

devpi use "http://${HOST}:${PORT}"
devpi login root --password "$PASSWORD"
devpi index -c offline bases=root/pypi volatile=True mirror_whitelist='*'
devpi use root/offline

shopt -s nullglob
artifacts=("$PACKAGES_DIR"/*.whl "$PACKAGES_DIR"/*.tar.gz "$PACKAGES_DIR"/*.zip)
if [[ ${#artifacts[@]} -gt 0 ]]; then
  echo "Uploading ${#artifacts[@]} artifacts to root/offline"
  devpi upload --from-dir "$PACKAGES_DIR"
else
  echo "No artifacts to upload"
fi

kill "$seed_pid"
wait "$seed_pid" 2>/dev/null || true
trap - EXIT
echo "Seed complete"
