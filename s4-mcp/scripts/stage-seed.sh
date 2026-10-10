#!/usr/bin/env bash
# Stage sample jobs into seed/ (build context) in the layout pydantic_agent.py reads:
#   seed/<bucket>/<S3_PREFIX>/<job-id>/{agent,input}/...
# Top-level files in the source (shared skills etc.) go to seed/<bucket>/shared/.
# A default AGENTS.md is added to each job's agent/ when missing (required by the agent).
#
#   ./scripts/stage-seed.sh [SRC_JOBS_DIR] [AGENTS_MD]
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SRC=${1:-/root/agent-harness/pydantic-assistant/sample-jobs}
AGENTS_MD=${2:-/root/agent-harness/pydantic-agent/agent/AGENTS.md}
BUCKET=${S3_BUCKET:-agent-jobs}
PREFIX=${S3_PREFIX:-jobs}
DEST="${ROOT}/seed/${BUCKET}"

[ -d "$SRC" ] || { echo "missing $SRC" >&2; exit 1; }
rm -rf "${ROOT}/seed"; mkdir -p "${DEST}/${PREFIX}" "${DEST}/shared"
for d in "$SRC"/*/; do
  [ -d "${d}agent" ] || continue
  job=$(basename "$d")
  cp -r "$d" "${DEST}/${PREFIX}/${job}"
  [ -f "${DEST}/${PREFIX}/${job}/agent/AGENTS.md" ] || cp "$AGENTS_MD" "${DEST}/${PREFIX}/${job}/agent/AGENTS.md"
done
find "$SRC" -maxdepth 1 -type f -exec cp {} "${DEST}/shared/" \;
echo "Staged $(find "${DEST}/${PREFIX}" -mindepth 1 -maxdepth 1 -type d | wc -l) jobs into ${ROOT}/seed/${BUCKET}"
