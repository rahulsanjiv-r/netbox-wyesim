#!/usr/bin/env bash
set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-${PLUGIN_DIR}/.venv/bin/python}"
DIST_DIR="${PLUGIN_DIR}/dist"
WHL_DIR="${DIST_DIR}/wheelhouse"

rm -rf "${DIST_DIR}"
mkdir -p "${WHL_DIR}"

echo "[1/4] Building wheel..."
"${PYTHON_BIN}" -m build --wheel --outdir "${DIST_DIR}" "${PLUGIN_DIR}"

WHL_FILE="$(ls "${DIST_DIR}"/netbox_wyesim-*.whl | head -n 1)"
echo "[2/4] Verifying static, template, and data assets inside $(basename "${WHL_FILE}")..."
"${PYTHON_BIN}" - "${WHL_FILE}" <<'PY'
import sys, zipfile
required = {
    "netbox_wyesim/static/netbox_wyesim/bundle.js",
    "netbox_wyesim/static/netbox_wyesim/bundle.css",
    "netbox_wyesim/data/pdu_profiles.json",
    "netbox_wyesim/templates/netbox_wyesim/rack_wyesim_tab.html",
    "netbox_wyesim/templates/netbox_wyesim/inc/rack_power_card.html",
    "netbox_wyesim/templates/netbox_wyesim/overview.html",
}
with zipfile.ZipFile(sys.argv[1]) as zf:
    names = set(zf.namelist())
missing = sorted(required - names)
if missing:
    raise SystemExit(f"ERROR: Missing required assets in wheel: {missing}")
if not any(n.endswith(".dist-info/licenses/NOTICE") for n in names):
    raise SystemExit("ERROR: Missing .dist-info/licenses/NOTICE inside wheel")
print("Wheel asset check PASSED:", len(required), "required assets + NOTICE verified.")
PY

echo "[3/4] Collecting offline wheelhouse..."
cp "${WHL_FILE}" "${WHL_DIR}/"
"${PYTHON_BIN}" -m pip wheel --no-deps "${WHL_FILE}" -w "${WHL_DIR}"

echo "[4/4] Packaging netbox-wyesim-wheelhouse.tar.gz + SHA256SUMS.txt..."
tar -czf "${DIST_DIR}/netbox-wyesim-wheelhouse.tar.gz" -C "${DIST_DIR}" wheelhouse
(
  cd "${DIST_DIR}"
  sha256sum "$(basename "${WHL_FILE}")" netbox-wyesim-wheelhouse.tar.gz > SHA256SUMS.txt
  cat SHA256SUMS.txt
)
echo "Wheelhouse build complete."
