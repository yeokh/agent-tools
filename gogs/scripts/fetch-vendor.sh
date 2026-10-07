#!/usr/bin/env bash
# Download the Gogs release tarball into vendor/ for disconnected image builds.
set -euo pipefail

VERSION=${GOGS_VERSION:-0.14.3}
ARCH=${TARGETARCH:-amd64}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VENDOR="${ROOT}/vendor"
mkdir -p "${VENDOR}"

URL=${GOGS_TARBALL_URL:-https://github.com/gogs/gogs/releases/download/v${VERSION}/gogs_v${VERSION}_linux_${ARCH}.tar.gz}
OUT="${VENDOR}/gogs.tar.gz"

echo "Fetching ${URL}"
curl -fsSL "${URL}" -o "${OUT}"
echo "Wrote ${OUT}"
