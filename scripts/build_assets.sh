#!/usr/bin/env bash
set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -z "${WYESIM_DIR:-}" ]; then
  if [ -d "${PLUGIN_DIR}/../wyesim" ]; then
    WYESIM_DIR="$(cd "${PLUGIN_DIR}/../wyesim" && pwd)"
  else
    WYESIM_DIR="${HOME}/wyesim"
  fi
fi

echo "[1/2] Building embeddable NetBox Vite UI bundle..."
(
  cd "${WYESIM_DIR}"
  npm run build:netbox
)
cp "${WYESIM_DIR}/packages/netbox-ui/dist/bundle.js" "${PLUGIN_DIR}/netbox_wyesim/static/netbox_wyesim/bundle.js"
cp "${WYESIM_DIR}/packages/netbox-ui/dist/bundle.css" "${PLUGIN_DIR}/netbox_wyesim/static/netbox_wyesim/bundle.css"

echo "[2/2] Exporting offline vendor PDU profiles..."
(
  cd "${WYESIM_DIR}"
  npm run profiles:export -- --out "${PLUGIN_DIR}/netbox_wyesim/data/pdu_profiles.json"
)
echo "Assets synced cleanly into ${PLUGIN_DIR}/netbox_wyesim/."
