#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="${HOME}/.gemini/config/plugins/antigravity-monitor"

echo "==> Installing Antigravity Monitor to ${PLUGIN_DIR}"
mkdir -p "${PLUGIN_DIR}/ui" "${PLUGIN_DIR}/assets"

for f in plugin.json mcp_config.json hooks.json launcher.cjs hook_telemetry.cjs server.py session_reader.py watchdog.py; do
  cp -f "${REPO_ROOT}/${f}" "${PLUGIN_DIR}/${f}"
done

cp -R "${REPO_ROOT}/assets/." "${PLUGIN_DIR}/assets/"
if [ ! -f "${REPO_ROOT}/ui/dist/monitor.html" ]; then
  echo "ERROR: ui/dist/monitor.html is missing. Run 'cd ui && npm install && npm run build' first." >&2
  exit 1
fi
mkdir -p "${PLUGIN_DIR}/ui/dist"
cp -f "${REPO_ROOT}/ui/dist/monitor.html" "${PLUGIN_DIR}/ui/dist/monitor.html"

echo "==> Verifying installation via launcher.cjs --doctor"
node "${PLUGIN_DIR}/launcher.cjs" --doctor

echo ""
echo "Done! Restart Antigravity (or reload plugins) and open 'Antigravity Monitor'."
