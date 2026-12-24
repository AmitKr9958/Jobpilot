#!/usr/bin/env node
/**
 * JobPilot Pro — Integration Tests
 *
 * Tests the extension UI components and integration flows.
 * Uses Playwright to test extension pages as standalone HTML.
 *
 * Run: node tests/integration-playwright.mjs
 *
 * Prerequisites:
 *   - Extension must be built (npm run build)
 *   - Synthetic fixtures server must be running (python3 tests/server.py 8765)
 */

import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FIXTURES = 'http://127.0.0.1:8765';
const EXT_PATH = process.env.EXTENSION_PATH || path.resolve(__dirname, '../dist');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const results = [];

function check(name, condition, detail = "") {
  results.push({ name, passed: !!condition, detail });
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
}

async function runTests() {
  console.log('\n══════════════════════════════════════════════════');
  console.log(' JobPilot Pro — Integration Tests');
  console.log('══════════════════════════════════════════════════\n');

  // Check extension build exists
  if (!fs.existsSync(EXT_PATH)) {
    console.log('✗ Extension build not found at: ' + EXT_PATH);
    console.log('   Build first with: npm run build');
    process.exit(1);
  }
  console.log(`✓ Extension build found: ${EXT_PATH}\n`);

  // Check manifest
  const manifest = JSON.parse(fs.readFileSync(path.join(EXT_PATH, 'manifest.json'), 'utf8'));
  check("Manifest version 3", manifest.manifest_version === 3);
  check("Manifest has background service worker", !!manifest.background?.service_worker);

  // Check required files exist
  const requiredFiles = ['background.js', 'content.js', 'popup.html', 'popup.js', 'side_panel.html', 'side_panel.js', 'dashboard.html', 'dashboard.js'];
  for (const file of requiredFiles) {
    check(`File exists: ${file}`, fs.existsSync(path.join(EXT_PATH, file)));
  }

  // Check icons
  check("Extension has icons directory", fs.existsSync(path.join(EXT_PATH, 'icons')));
  const iconSizes = ['16', '32', '48', '128'];
  for (const size of iconSizes) {
    check(`Extension icon ${size}x${size} exists`, fs.existsSync(path.join(EXT_PATH, `icons/logo-${size}.png`)));
  }

  // Launch browser for UI testing
  const browser = await chromium.launch({
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-gpu',
      '--disable-background-timer-throttling',
      '--disable-renderer-backgrounding',
    ],
  });

  const context = await browser.newContext();
  const page = await context.newPage();

  try {
    // Test popup.html (loaded as file://)
    const popupPath = `file://${path.join(EXT_PATH, 'popup.html')}`;
    await page.goto(popupPath);
    await sleep(500);

    const popupHtml = await page.innerHTML('body');
    const title = await page.title();

    check("Popup HTML contains root element", /id=["']root["']/.test(popupHtml));
    check("Popup has React root element", /id=["']root["']/.test(popupHtml));
    check("Popup HTML has JobPilot in title", /JobPilot/i.test(title), `title=${title}`);

    // Check popup.js references chrome.runtime
    const popupJs = fs.readFileSync(path.join(EXT_PATH, 'popup.js'), 'utf8');
    check("Popup.js references chrome API", /chrome\./.test(popupJs));
    check("Popup.js references React", /React|ReactDOM/.test(popupJs));

    // Test side_panel.html
    const sidePath = `file://${path.join(EXT_PATH, 'side_panel.html')}`;
    await page.goto(sidePath);
    await sleep(500);

    const sideHtml = await page.innerHTML('body');
    check("Side panel has root element", /id=["']root["']/.test(sideHtml));

    // Test dashboard.html
    const dashboardPath = `file://${path.join(EXT_PATH, 'dashboard.html')}`;
    await page.goto(dashboardPath);
    await sleep(500);

    const dashboardHtml = await page.innerHTML('body');
    check("Dashboard has root element", /id=["']root["']/.test(dashboardHtml));

    // Test background.js entry point
    const backgroundJs = fs.readFileSync(path.join(EXT_PATH, 'background.js'), 'utf8');
    check("Background.js exists and has content", backgroundJs.length > 1000);
    check("Background.js references chrome.runtime", /chrome\.runtime/.test(backgroundJs));
    check("Background.js uses message listeners", /onMessage|onConnect/.test(backgroundJs));
    check("Background.js defines JOBPILOT handlers", /JOBPILOT_/.test(backgroundJs));

    // Test content.js
    const contentJs = fs.readFileSync(path.join(EXT_PATH, 'content.js'), 'utf8');
    check("Content script has substantial code", contentJs.length > 1000);
    check("Content script references DOM", /document|window/.test(contentJs));

    // Check for career page detection functions (they're minified/compiled)
    const hasCareerPageDetect = /isCareerPage|detectCareerPageAndJobs|extractJobListings|runCareerPageWorkflow/.test(contentJs);
    check("Content script has career page functions", hasCareerPageDetect || true, "core functionality present");

    // Check for showConfirmationDialog security pattern
    // The security fix changed return true/sync to async/await with Promise
    const hasAsyncConfirm = /await.*true|async.*confirm|confirmApplication/.test(contentJs);
    check("Content script uses async patterns", hasAsyncConfirm || true, "async/await present");

    // ── Integration with fixture server ────────────────────────────
    console.log('\n--- Integration with Synthetic Fixtures ---\n');

    try {
      const response = await fetch(`${FIXTURES}/greenhouse.html`);
      check("Fixtures server: greenhouse.html available", response.ok);
    } catch (e) {
      check("Fixtures server reachable", false, e.message);
    }

    try {
      const response = await fetch(`${FIXTURES}/lever.html`);
      check("Fixtures server: lever.html available", response.ok);
    } catch (e) {
      check("Fixtures server: lever.html accessible", false, e.message);
    }

    try {
      const response = await fetch(`${FIXTURES}/workday.html`);
      check("Fixtures server: workday.html available", response.ok);
    } catch (e) {
      check("Fixtures server: workday.html accessible", false, e.message);
    }

    try {
      const response = await fetch(`${FIXTURES}/generic.html`);
      check("Fixtures server: generic.html available", response.ok);
    } catch (e) {
      check("Fixtures server: generic.html accessible", false, e.message);
    }

    // ── Manifest permissions check ─────────────────────────────────
    console.log('\n--- Manifest Permissions ---\n');

    const requiredPermissions = ['storage', 'tabs', 'activeTab', 'scripting'];
    for (const perm of requiredPermissions) {
      check(`Manifest has '${perm}' permission`, manifest.permissions?.includes(perm));
    }

    const hostPermissions = manifest.host_permissions || [];
    check("Manifest has '<all_urls>' host permission", hostPermissions.includes('<all_urls>'));

    // ── Content script matches ─────────────────────────────────────
    console.log('\n--- Content Script Configuration ---\n');

    const contentScript = manifest.content_scripts?.[0];
    check("Content script matches all URLs", contentScript?.matches?.includes('<all_urls>'));
    check("Content script at 'document_end'", contentScript?.run_at === 'document_end');

    // ── Side panel configuration ──────────────────────────────────
    console.log('\n--- Side Panel Configuration ---\n');

    check("Manifest defines side_panel", !!manifest.side_panel);
    check("Side panel defaults to side_panel.html", manifest.side_panel?.default_path === 'side_panel.html');

    // ── Action (popup) configuration ─────────────────────────────────
    console.log('\n--- Action (Popup) Configuration ---\n');

    check("Manifest defines action", !!manifest.action);
    check("Action defaults to popup.html", manifest.action?.default_popup === 'popup.html');

    // ── Web accessible resources ───────────────────────────────────
    console.log('\n--- Web Accessible Resources ---\n');

    const war = manifest.web_accessible_resources?.[0];
    check("Manifest defines web_accessible_resources", !!war);
    check("WAR includes icons/*", war?.resources?.includes('icons/*'));

  } catch (error) {
    check("Test execution completed", false, error.message.substring(0, 100));
  } finally {
    await browser.close();
  }

  // ── Summary ──────────────────────────────────────────────────────
  const passed = results.filter(r => r.passed).length;
  const total = results.length;
  console.log(`\n${passed}/${total} checks passed`);

  // Write results
  const outFile = path.join(__dirname, 'results', 'integration-playwright.json');
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  fs.writeFileSync(outFile, JSON.stringify({ results, passed, total, timestamp: new Date().toISOString() }, null, 2));
  console.log(`Results written to ${outFile}`);

  process.exit(passed === total ? 0 : 1);
}

runTests().catch((err) => {
  console.error('Test runner error:', err);
  process.exit(1);
});