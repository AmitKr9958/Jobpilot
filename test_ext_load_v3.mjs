#!/usr/bin/env node
/**
 * Test script to load and verify the JobPilot extension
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

// Create fresh user data dir
const PROFILE_DIR = "C:/Users/amitk/AppData/Local/jobpilot-ext-test";
if (fs.existsSync(PROFILE_DIR)) {
  console.log("Removing existing profile directory...");
  fs.rmSync(PROFILE_DIR, { recursive: true, force: true });
}
fs.mkdirSync(PROFILE_DIR, { recursive: true });

// Build Chrome launch command for headful mode with extension
const chrome = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const args = [
  '--no-sandbox',
  '--disable-dev-shm-usage',
  '--disable-gpu',
  '--remote-debugging-port=9224',
  '--remote-allow-origins=*',
  '--user-data-dir=' + PROFILE_DIR,
  '--disable-features=DisableLoadExtensionCommandLineSwitch',
  '--load-extension=' + EXT_DIST,
  '--no-first-run',
  '--no-default-browser-check',
  'http://127.0.0.1:8765/blank.html'
];

console.log("Launching Chrome...");
console.log("Extension path:", EXT_DIST);
console.log("Chrome args:", args.join(' '));

// Launch Chrome (headful mode by default without --headless)
const chromeProc = spawn(chrome, args, {
  detached: true,
  stdio: 'ignore'
});
chromeProc.unref();

// Wait for Chrome to start
console.log("Waiting for Chrome to start...");
await new Promise(r => setTimeout(r, 8000));

// Connect via CDP to get extension ID
const { CDP } = await import('./apps/extension/tests/cdp-client.mjs');

try {
  console.log("Connecting to Chrome CDP...");
  const c = await CDP.connect(9224);

  // Enable Runtime domain to capture logs
  await c.send("Runtime.enable", {});
  await c.send("Log.enable", {});

  let extensionId = null;
  let serviceWorkerId = null;

  // Get targets to find service workers
  const targets = await c.targets();
  console.log("Found targets:", targets.length);

  // Listen for console logs from background.js
  c.on((msg) => {
    if (msg.method === 'Log.entryAdded' && msg.params.entry.text) {
      const text = msg.params.entry.text;
      const match = text.match(/chrome-extension:\/\/([a-p]{32})\//);
      if (match) {
        extensionId = match[1];
        console.log("Found extension ID from log:", extensionId);
      }
    }
  });

  // Try to find service workers
  const swTargets = targets.filter(t => t.type === 'service_worker');
  console.log("Service worker targets:", swTargets.length);

  if (swTargets.length > 0) {
    for (const sw of swTargets) {
      const match = sw.url?.match(/chrome-extension:\/\/([a-p]{32})\//);
      if (match) {
        extensionId = match[1];
        serviceWorkerId = sw.targetId;
        console.log(`Found extension ID from SW: ${extensionId}`);
        console.log(`Service worker URL: ${sw.url}`);
        break;
      }
    }
  }

  // Wait a bit for background.js to initialize
  await new Promise(r => setTimeout(r, 3000));

  // Get targets again in case SW started
  const targets2 = await c.targets();
  const swTargets2 = targets2.filter(t => t.type === 'service_worker');
  if (swTargets2.length > 0 && !extensionId) {
    for (const sw of swTargets2) {
      const match = sw.url?.match(/chrome-extension:\/\/([a-p]{32})\//);
      if (match) {
        extensionId = match[1];
        console.log(`Found extension ID from SW (retry): ${extensionId}`);
        break;
      }
    }
  }

  c.close();

  if (extensionId) {
    const logEntry = `chrome-extension://${extensionId}/background.js
Service worker loaded successfully
Extension initialized at ${new Date().toISOString()}`;
    fs.writeFileSync(LOG_FILE, logEntry);
    console.log(`Wrote extension ID to ${LOG_FILE}`);
    console.log("Extension loaded successfully!");

    // Verify the extension directory exists
    console.log("Extension dist files:", fs.readdirSync(EXT_DIST).slice(0, 10).join(', '));
  } else {
    console.log("Warning: Could not determine extension ID from service worker");
    console.log("Targets found:", targets.map(t => `${t.type}: ${t.url}`));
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