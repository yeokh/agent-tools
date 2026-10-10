#!/usr/bin/env bash
# Create buckets and upload SEED_DIR/<bucket>/** once RGW is up. Idempotent:
# a marker object (.seeded) stops re-seeding, so edits made later are never overwritten.
# Set SEED_FORCE=true to re-upload.
set -uo pipefail
SEED_DIR="${SEED_DIR:-/opt/seed}"
EP="${AWS_S3_ENDPOINT:-http://localhost:7480}"
S5=(s5cmd --endpoint-url "$EP")
log() { printf '[seed] %s\n' "$*"; }

[ -d "$SEED_DIR" ] || { log "no seed dir ($SEED_DIR); nothing to do"; exit 0; }

for i in $(seq 1 90); do
  "${S5[@]}" ls >/dev/null 2>&1 && break
  sleep 2
done
"${S5[@]}" ls >/dev/null 2>&1 || { log "S3 API not ready; giving up"; exit 1; }

rc=0
for b in "$SEED_DIR"/*/; do
  [ -d "$b" ] || continue
  name=$(basename "$b")
  if [ "${SEED_FORCE:-false}" != "true" ] && "${S5[@]}" ls "s3://${name}/.seeded" >/dev/null 2>&1; then
    log "bucket ${name} already seeded; skipping"; continue
  fi
  "${S5[@]}" mb "s3://${name}" >/dev/null 2>&1 || true
  log "uploading ${name} ..."
  if "${S5[@]}" cp "${b}*" "s3://${name}/" >/dev/null; then
    date -u +%FT%TZ | "${S5[@]}" pipe "s3://${name}/.seeded" >/dev/null
    log "bucket ${name}: $("${S5[@]}" ls "s3://${name}/*" | wc -l) objects"
  else
    log "upload to ${name} FAILED"; rc=1
  fi
done
exit $rc
