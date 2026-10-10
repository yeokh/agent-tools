#!/usr/bin/env bash
# Download S4 build inputs into vendor/ for disconnected image builds.
set -euo pipefail

S4_VERSION=${S4_VERSION:-0.3.2}
S5CMD_VERSION=${S5CMD_VERSION:-2.2.2}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VENDOR="${ROOT}/vendor"
PIP_DIR="${VENDOR}/pip"
WORKDIR=$(mktemp -d)
trap 'rm -rf "${WORKDIR}"' EXIT

mkdir -p "${VENDOR}" "${PIP_DIR}"

S4_URL=${S4_SRC_URL:-https://github.com/rh-aiservices-bu/s4/archive/refs/tags/v${S4_VERSION}.tar.gz}
S5CMD_URL=${S5CMD_URL:-https://github.com/peak/s5cmd/releases/download/v${S5CMD_VERSION}/s5cmd_${S5CMD_VERSION}_Linux-64bit.tar.gz}
CEPH_GPG_URL=${CEPH_GPG_URL:-https://download.ceph.com/keys/release.asc}

echo "Fetching s4 source ${S4_URL}"
curl -fsSL "${S4_URL}" -o "${VENDOR}/s4-src.tar.gz"

echo "Fetching s5cmd ${S5CMD_URL}"
curl -fsSL "${S5CMD_URL}" -o "${VENDOR}/s5cmd.tar.gz"

echo "Fetching Ceph GPG key"
curl -fsSL "${CEPH_GPG_URL}" -o "${VENDOR}/ceph-release.asc"

echo "Downloading supervisor wheels"
pip3 download supervisor -d "${PIP_DIR}"

if command -v npm >/dev/null 2>&1; then
  echo "Populating npm cache from s4 source"
  tar -xzf "${VENDOR}/s4-src.tar.gz" -C "${WORKDIR}" --strip-components=1
  npm_cache="${WORKDIR}/npm-cache"
  mkdir -p "${npm_cache}"
  (
    cd "${WORKDIR}"
    npm install --cache "${npm_cache}"
  )
  (
    cd "${ROOT}/mcp"
    npm install --omit=dev --ignore-scripts --cache "${npm_cache}"
    rm -rf node_modules
  )
  tar -czf "${VENDOR}/npm-cache.tar.gz" -C "${npm_cache}" .
  echo "Wrote ${VENDOR}/npm-cache.tar.gz"
else
  echo "npm not found; skip npm-cache.tar.gz (image build will fetch from the registry)"
fi

echo "Vendor directory ready at ${VENDOR}"
