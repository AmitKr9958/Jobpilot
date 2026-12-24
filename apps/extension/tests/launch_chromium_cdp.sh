#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)/dist"
CHROMIUM_BIN="${CHROMIUM_BIN:-/c/Users/amitk/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe}"
PROFILE="${CHROME_TEST_PROFILE:-/tmp/jobpilot-chromium-profile}"
LOG="${CHROME_LAUNCH_LOG:-/tmp/jobpilot-chromium.log}"
CDP_URL="${CHROME_CDP_URL:-http://127.0.0.1:9225}"
FIXTURE_URL="${CHROME_FIXTURE_URL:-http://127.0.0.1:8765/blank.html}"
if [[ ! -f "$CHROMIUM_BIN" ]]; then
  echo "Chromium binary not found: $CHROMIUM_BIN" >&2
  exit 1
fi
if [[ ! -f "$EXT_DIR/manifest.json" ]]; then
  echo "Built extension manifest missing: $EXT_DIR/manifest.json" >&2
  exit 1
fi
mkdir -p "$PROFILE"
"$CHROMIUM_BIN" \
  --no-sandbox --disable-dev-shm-usage --disable-gpu \
  --disable-features=DisableLoadExtensionCommandLineSwitch \
  --remote-debugging-port=9225 --remote-allow-origins=* \
  --user-data-dir="$PROFILE" \
  --load-extension="$EXT_DIR" \
  --no-first-run --no-default-browser-check --enable-logging=stderr --v=1 \
  "$FIXTURE_URL" >"$LOG" 2>&1 &
echo $! >/tmp/jobpilot-chromium.pid
for attempt in $(seq 1 40); do
  if curl --fail --silent --connect-timeout 1 --max-time 2 "$CDP_URL/json/version" >/dev/null; then
    echo "Chromium CDP ready at $CDP_URL"
    exit 0
  fi
  if ! kill -0 "$(cat /tmp/jobpilot-chromium.pid)" 2>/dev/null; then cat "$LOG"; exit 1; fi
  sleep 1
done
cat "$LOG"
echo "Chromium CDP did not become ready." >&2
exit 1