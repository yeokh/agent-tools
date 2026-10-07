#!/usr/bin/env bash
set -euo pipefail

IMPORT_DIR=${IMPORT_DIR:-/import}
SERVERDIR=${DEVPI_SERVERDIR:-/data}
PASSWORD=${DEVPI_PASSWORD:-changeme}
HOST=${DEVPI_HOST:-127.0.0.1}
PORT=${DEVPI_PORT:-3141}
STAMP_DIR=${DEVPI_IMPORT_STAMP:-${SERVERDIR}/.imported}

if [[ ! -d "$IMPORT_DIR" ]]; then
  exit 0
fi

mkdir -p "$STAMP_DIR"

mapfile -t files < <(find "$IMPORT_DIR" -type f \( -name '*.whl' -o -name '*.tar.gz' -o -name '*.zip' \) | sort)
if [[ ${#files[@]} -eq 0 ]]; then
  exit 0
fi

devpi use "http://${HOST}:${PORT}/root/offline" >/dev/null
devpi login root --password "$PASSWORD" >/dev/null

uploaded=0
for file in "${files[@]}"; do
  stamp="${STAMP_DIR}/$(basename "$file").sha256"
  hash=$(sha256sum "$file" | awk '{print $1}')
  if [[ -f "$stamp" ]] && [[ "$(cat "$stamp")" == "$hash" ]]; then
    continue
  fi
  echo "Importing ${file}"
  if devpi upload "$file"; then
    echo "$hash" > "$stamp"
    uploaded=$((uploaded + 1))
  else
    echo "Failed to import ${file}" >&2
  fi
done

if [[ "$uploaded" -gt 0 ]]; then
  echo "Imported ${uploaded} artifact(s) from ${IMPORT_DIR}"
fi
