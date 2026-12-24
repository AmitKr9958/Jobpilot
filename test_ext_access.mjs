/**
 * Script to properly access extension pages via CDP
 * Uses Extensions.loadUnpacked and attaches to existing extension page targets
 */
import { CDP } from "./apps/extension/tests/cdp-client.mjs";

const EXTENSION_PATH = "D:/jobpilot-pro/apps/extension/dist";
const PORT = 9224;
const FIXTURES = "http://127.0.0.1:8765/";

const results = [];
const consoleErrors = [];

function check(name, condition, detail = "") {
  results.push({ name, passed: !!condition, detail });
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  console.log("Connecting to Chrome CDP...");
  const c = await CDP.connect(PORT);

  c.on((msg) => {
    if (msg.method === "Runtime.exceptionThrown") {
      consoleErrors.push("exception: " + (msg.params.exceptionDetails?.exception?.description || msg.params.exceptionDetails?.text));
    }
    if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error") {
      consoleErrors.push("log: " + msg.params.entry.text);
    }
  });

  // Load extension first
  console.log("\nLoading extension via Extensions.loadUnpacked...");
  const result = await c.send("Extensions.loadUnpacked", { path: EXTENSION_PATH });
  const extensionId = typeof result === 'object' ? result.id : result;
  console.log("Extension ID:", extensionId);

  // Wait for extension to be ready
  await sleep(2000);

  // Get all targets
  const allTargets = await c.targets();
  console.log("\nAll targets:");
  allTargets.forEach(t => {
    console.log("  ", t.type, t.targetId, t.url || '(no URL)');
  });

  // Find extension pages by URL pattern
  const popupTarget = allTargets.find(t => t.url?.includes('popup.html') && t.type === 'page');
  const settingsTarget = allTargets.find(t => t.url?.includes('ai-settings.html') && t.type === 'page');
  const blankTarget = allTargets.find(t => t.url?.includes('blank.html') && t.type === 'page');

  console.log("\n--- Extension Pages ---");
  console.log("Popup target:", popupTarget?.targetId);
  console.log("Settings target:", settingsTarget?.targetId);

  // Test 1: Extension ID discovered
  check("Extension discovered via CDP", !!extensionId, extensionId);

  // Test 2: Check if extension pages are available
  const extensionPagesFound = !!(popupTarget || settingsTarget);
  check("Extension pages found in targets", extensionPagesFound);

  if (popupTarget) {
    console.log("\n--- Testing Popup ---");
    const popupSession = await c.attach(popupTarget.targetId);
    await c.send("Runtime.enable", {}, popupSession);
    await c.send("Page.enable", {}, popupSession);
    await c.send("Log.enable", {}, popupSession);

    const popupState = await c.evaluate(popupSession, `(() => {
      console.log('Popup loaded');
      const scripts = [...document.scripts].map(s => s.src || 'inline');
      return {
        title: document.title,
        readyState: document.readyState,
        hasRoot: !!document.getElementById('root'),
        rootContent: document.getElementById('root')?.textContent?.slice(0, 200),
        bodyHtml: document.body?.outerHTML?.slice(0, 300),
        scriptCount: scripts.length,
        scriptSrcs: scripts.slice(0, 3)
      };
    })()`);

    console.log("Popup state:", JSON.stringify(popupState, null, 2));
    check("Popup loads with React root", popupState.hasRoot === true);

    // Check for chrome.runtime
    const runtimeState = await c.evaluate(popupSession, `() => ({
      hasRuntime: !!chrome.runtime,
      runtimeId: chrome.runtime?.id
    })`);
    console.log("Runtime state:", runtimeState);
    check("Popup has chrome.runtime", !!runtimeState.hasRuntime);
  }

  // Test 3: ATS fixtures
  console.log("\n--- Testing ATS Fixtures ---");
  for (const file of ["greenhouse.html", "lever.html", "workday.html", "generic.html"]) {
    const tId = await c.newPage(FIXTURES + file);
    await sleep(500);
    const session = await c.attach(tId);
    await c.send("Runtime.enable", {}, session);
    await c.send("Log.enable", {}, session);

    // Inject test submit tracking
    await c.evaluate(session, `window.__jobpilot_test_submitted = false; document.querySelector('form')?.addEventListener('submit', function(){ window.__jobpilot_test_submitted = true; });`);

    const injected = await c.evaluate(session, `(() => ({
      tagged: document.querySelectorAll('[data-jobpilot-field-id]').length,
      totalInputs: document.querySelectorAll('input:not([type=hidden]),select,textarea').length,
      title: document.title
    }))()`);
    check(`${file}: fixture loaded`, injected.totalInputs > 0, JSON.stringify(injected));
  }

  // Summary
  console.log("\n=== TEST SUMMARY ===");
  const passed = results.filter(r => r.passed).length;
  console.log(`${passed}/${results.length} checks passed`);

  c.close();
  console.log("\nDone.");
}

main().catch(console.error);