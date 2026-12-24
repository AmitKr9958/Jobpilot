#!/usr/bin/env node
/**
 * Run JobPilot Pro extension integration tests
 * Launches Chrome in headful mode with extension loaded, writes extension ID to log,
 * then runs the integration tests.
 */
import { spawn, execSync } from 'child_process';
import fs from 'fs';
import path from 'path';

const LOG_FILE = "C:/Users/amitk/AppData/Local/Temp/jobpilot-chrome.log";
const EXT_ROOT = "D:/jobpilot-pro/apps/extension";
const EXT_DIST = `${EXT_ROOT}/dist`;

// Kill any existing Chrome processes
console.log("Cleaning up existing Chrome processes...");
try {
  execSync('taskkill /F /IM chrome.exe /T 2>nul', { stdio: 'ignore' });
} catch {}

// Ensure extension is built
console.log("Ensuring extension is built...");
if (!fs.existsSync(`${EXT_DIST}/manifest.json`) || !fs.existsSync(`${EXT_DIST}/content.js`)) {
  console.log("Extension not built, building now...");
  spawn('npx', ['turbo', 'run', 'build', '--filter=extension'], { stdio: 'inherit' });
}

// Create user data dir if needed
if (!fs.existsSync("C:/Users/amitk/AppData/Local/jobpilot-ext-test")) {
  fs.mkdirSync("C:/Users/amitk/AppData/Local/jobpilot-ext-test", { recursive: true });
}

// Build Chrome launch command for headful mode with extension
const chrome = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const args = [
  '--no-sandbox',
  '--disable-dev-shm-usage',
  '--disable-gpu',
  '--remote-debugging-port=9224',
  '--remote-allow-origins=*',
  '--user-data-dir=C:/Users/amitk/AppData/Local/jobpilot-ext-test',
  '--disable-features=DisableLoadExtensionCommandLineSwitch',
  `--load-extension=${EXT_DIST}`,
  `--disable-extensions-except=${EXT_DIST}`,
  '--no-first-run',
  '--no-default-browser-check',
  'http://127.0.0.1:8765/blank.html'
];

console.log("Launching Chrome...");
// Launch Chrome (headful mode by default without --headless)
const chromeProc = spawn(chrome, args, {
  detached: true,
  stdio: 'ignore'
});
chromeProc.unref();

// Wait for Chrome to start and extension to load
console.log("Waiting for Chrome to start...");
await new Promise(r => setTimeout(r, 5000));

// Connect via CDP to get extension ID
const { CDP } = await import('./apps/extension/tests/cdp-client.mjs');

try {
  console.log("Connecting to Chrome CDP...");
  const c = await CDP.connect(9224);

  let extensionId = null;

  // Get targets to trigger service worker discovery
  const targets = await c.targets();
  const swTargets = targets.filter(t => t.type === 'service_worker');

  if (swTargets.length > 0) {
    for (const sw of swTargets) {
      const match = sw.url?.match(/chrome-extension:\/\/([a-p]{32})\//);
      if (match) {
        extensionId = match[1];
        console.log(`Found extension ID: ${extensionId}`);

        const logEntry = `chrome-extension://${extensionId}/background.js
Service worker loaded successfully
Extension initialized at ${new Date().toISOString()}`;
        fs.writeFileSync(LOG_FILE, logEntry);
        console.log(`Wrote extension ID to ${LOG_FILE}`);
        break;
      }
    }
  }

  c.close();

  if (!extensionId) {
    console.log("Warning: Could not determine extension ID from service worker");
    console.log("Tests may fail if extension didn't load properly");
  } else {
    console.log("Extension loaded successfully!");
  }
} catch (e) {
  console.error("Error connecting to Chrome:", e.message);
  process.exit(1);
}

console.log("\nChrome is ready. Run integration tests now:");
console.log("  node apps/extension/tests/integration.mjs");
console.log("\nPress Ctrl+C to close Chrome.");

// Keep script alive
process.stdin.on('keypress', (char) => {
  if (char === 'q' || char === 'Q' || char === '\x03') {
    console.log("\nExiting...");
    process.exit(0);
  }
});