#!/bin/bash
CHROME_BIN="C:/Program Files/Google/Chrome/Application/chrome.exe"
EXT_DIR="D:/jobpilot-pro/apps/extension/dist"
PROFILE="/tmp/jobpilot-chrome-profile"
LOG="/tmp/jobpilot-chrome.log"
CDP_URL="http://127.0.0.1:9224"
FIXTURE_URL="http://127.0.0.1:8765/blank.html"

"$CHROME_BIN" \
  --no-sandbox --disable-dev-shm-usage --disable-gpu \
  --disable-features=DisableLoadExtensionCommandLineSwitch \
  --remote-debugging-port=9224 --remote-allow-origins=* \
  --user-data-dir="$PROFILE" \
  --load-extension="$EXT_DIR" \
  --no-first-run --no-default-browser-check --enable-logging=stderr --v=1 \
  "$FIXTURE_URL" >"$LOG" 2>&1 &
echo $! >/tmp/jobpilot-chrome.pid

for attempt in $(seq 1 40); do
  if curl --fail --silent --connect-timeout 1 --max-time 2 "$CDP_URL/json/version" >/dev/null; then
    echo "Chrome CDP ready at $CDP_URL"
    exit 0
  fi
  sleep 1
done
cat "$LOG"
exit 1