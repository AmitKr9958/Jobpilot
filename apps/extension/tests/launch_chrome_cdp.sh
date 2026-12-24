#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)/dist"
CHROME_BIN="${CHROME_BIN:-$(command -v google-chrome || command -v google-chrome-stable || command -v chromium || true)}"
PROFILE="${CHROME_TEST_PROFILE:-/tmp/jobpilot-chrome-profile}"
LOG="${CHROME_LAUNCH_LOG:-/tmp/jobpilot-chrome.log}"
CDP_URL="${CHROME_CDP_URL:-http://127.0.0.1:9224}"
FIXTURE_URL="${CHROME_FIXTURE_URL:-http://127.0.0.1:8765/blank.html}"
if [[ -z "$CHROME_BIN" || ! -x "$CHROME_BIN" ]]; then
  echo "Google Chrome binary not found. Set CHROME_BIN to the Chrome executable." >&2
  exit 1
fi
if [[ ! -f "$EXT_DIR/manifest.json" ]]; then
  echo "Built extension manifest missing: $EXT_DIR/manifest.json" >&2
  exit 1
fi
mkdir -p "$PROFILE"
# Chrome for Testing supports Manifest V3 extensions in new headless mode.
# This is more reliable than depending on Xvfb on the runner.
"$CHROME_BIN" \
  --headless=new --no-sandbox --disable-dev-shm-usage --disable-gpu \
  --disable-features=DisableLoadExtensionCommandLineSwitch \
  --remote-debugging-port=9224 --remote-allow-origins=* \
  --user-data-dir="$PROFILE" \
  --load-extension="$EXT_DIR" \
  --no-first-run --no-default-browser-check --enable-logging=stderr --v=0 \
  "$FIXTURE_URL" >"$LOG" 2>&1 &
echo $! >/tmp/jobpilot-chrome.pid
for attempt in $(seq 1 40); do
  if curl --fail --silent --connect-timeout 1 --max-time 2 "$CDP_URL/json/version" >/dev/null; then
    echo "Chrome CDP ready at $CDP_URL"
    exit 0
  fi
  if ! kill -0 "$(cat /tmp/jobpilot-chrome.pid)" 2>/dev/null; then cat "$LOG"; exit 1; fi
  sleep 1
done
cat "$LOG"
echo "Chrome CDP did not become ready." >&2
exit 1
