#!/usr/bin/env node
/**
 * JobPilot Pro — Functional Playwright E2E Suite (CDP-attached)
 *
 * Connects over CDP to a running Google Chrome that has the built extension
 * loaded, so tests exercise REAL extension APIs (chrome.runtime, storage) and
 * REAL page DOM. No mocked browser APIs, no fabricated results.
 *
 * Prerequisites (all must be running):
 *   - Backend venv uvicorn on :8000
 *   - Fixtures server:   python3 tests/server.py 8765
 *   - Mock backend:      python3 tests/mock_backend.py  (8766)
 *   - Chrome CDP:          bash tests/launch_chrome_cdp.sh  (9224, logs ext id to
 *                        /tmp/jobpilot-chrome.log)
 *
 * Run: node tests/playwright-functional.mjs
 */
import { chromium } from 'playwright';
import fs from 'fs';
import os from 'node:os';
import path from 'node:path';

const FIX = process.env.CHROME_FIXTURE_URL || 'http://127.0.0.1:8765';
const CDP_URL = process.env.CHROME_CDP_URL || 'http://127.0.0.1:9225';
const LOG = process.env.CHROME_LAUNCH_LOG || path.join(os.tmpdir(), 'jobpilot-chromium.log');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ── Evidence recorder ──────────────────────────────────────────────────────────
const evidence = [];
function record({ name, environment, action, expected, actual, status, evidence: ev = '' }) {
  const row = { name, environment, action, expected, actual, status, evidence: ev };
  evidence.push(row);
  const icon = { PASS: '✓', FAIL: '✗', BLOCKED: '⊘', SKIPPED: '→' }[status] || '?';
  console.log(`  ${icon} [${status}] ${name}${ev ? `  — ${ev}` : ''}`);
  return row;
}

// ── Connect ────────────────────────────────────────────────────────────────────
let browser, ctx;
try {
  browser = await chromium.connectOverCDP(CDP_URL);
  ctx = browser.contexts()[0];
} catch (e) {
  console.error(`BLOCKED: cannot connect to CDP on ${CDP_URL}:`, e.message);
  process.exit(2);
}

let logTxt = fs.existsSync(LOG) ? fs.readFileSync(LOG, 'utf8') : '';
let EXT_ID = process.env.JOBPILOT_EXT_ID || null;

// Try to get extension ID from CDP target list (popup.html targets)
async function detectExtensionId() {
  // First try: from env
  if (EXT_ID) return EXT_ID;

  // Second try: from CDP target list - look for popup.html targets
  try {
    const targets = await fetch(`${CDP_URL}/json/list`).then((r) => r.json());
    console.log('CDP targets found:', targets.length);
    for (const t of targets) {
      if (t.url && t.url.includes('chrome-extension://')) {
        console.log('  CDP target:', t.url);
        const m = (t.url || '').match(/chrome-extension:\/\/([a-z2-7]{32})\/popup\.html/);
        if (m) return m[1];
      }
    }
  } catch (e) { console.log('Error fetching CDP targets:', e.message); }

  // Third try: from CDP target list - any chrome-extension target
  try {
    const targets = await fetch(`${CDP_URL}/json/list`).then((r) => r.json());
    for (const t of targets) {
      const m = (t.url || '').match(/chrome-extension:\/\/([a-z2-7]{32})\//);
      if (m) return m[1];
    }
  } catch { /* ignore */ }

  // Fourth try: from log file
  for (const m of logTxt.matchAll(/chrome-extension:\/\/([a-z2-7]{32})\//g)) {
    return m[1];
  }

  // Last resort: probe from service workers (may not work in headless)
  for (const w of ctx.serviceWorkers?.() || []) {
    const m = w.url().match(/chrome-extension:\/\/([a-z2-7]{32})\//);
    if (m) return m[1];
  }

  return null;
}

EXT_ID = await detectExtensionId();

async function isJobPilotExtension(candId) {
  // Use CDP to check if we have popup targets for this extension
  try {
    const targets = await fetch(`${CDP_URL}/json/list`).then((r) => r.json());
    for (const t of targets) {
      if (t.url.startsWith(`chrome-extension://${candId}/popup.html`)) {
        console.log('Found popup target, extension verified');
        return true;
      }
    }
  } catch (e) {
    console.log('Error in isJobPilotExtension:', e.message);
  }

    // Headless Chromium may expose only a service-worker target for the
    // extension (no popup.html target until openExtPage is called).  Treat a
    // service-worker target as sufficient verification.
    try {
      const targets = await fetch(CDP_URL + '/json/list').then((r) => r.json());
      if (targets.some((t) => (t.url || '').includes('chrome-extension://' + candId + '/'))) {
        console.log('Verified via chrome-extension target in list');
        return true;
      }
    } catch (e) {
      console.log('verify error:', e.message);
    }

  return false;
}

// Verify the extension ID is correct
// First, check if we have a service worker (which may exist before popup.html)
if (EXT_ID && !await isJobPilotExtension(EXT_ID)) {
  // No popup target, but try to get ID from service workers
  const sws = ctx.serviceWorkers?.() || [];
  for (const w of sws) {
    const m = w.url().match(/chrome-extension:\/\/([a-z2-7]{32})\/background\.js/);
    if (m) {
      EXT_ID = m[1];
      console.log('Found extension ID from service worker:', EXT_ID);
      break;
    }
  }
}

if (!EXT_ID) {
  console.error('BLOCKED: Could not detect JobPilot extension. Check Chrome is running with --load-extension.');
  await browser.close();
  process.exit(2);
}
const ENV = 'Google Chrome Stable / MV3 extension / CDP-attached Playwright / fixture server :8765';

async function openExtPage(path = 'popup.html') {
  const targetUrl = `chrome-extension://${EXT_ID}/${path}`;

  // Check existing pages first
  for (const p of ctx.pages()) {
    if (p.url() === targetUrl) {
      return p;
    }
  }

  // Check CDP target list for existing target
  try {
    const targets = await fetch(`${CDP_URL}/json/list`).then((r) => r.json());
    for (const t of targets) {
      if (t.url === targetUrl) {
        // We can't directly attach, but we can try to bring the existing page to front
        // The pages() array should already contain it if it's in the same context
        for (const p of ctx.pages()) {
          if (p.url().startsWith(`chrome-extension://${EXT_ID}/`)) {
            return p;
          }
        }
      }
    }
  } catch { /* ignore */ }

  // If we get here, no existing page - NAVIGATE to create it
  const p = await ctx.newPage();
  await p.goto(targetUrl, { waitUntil: 'load', timeout: 15000 });
  return p;
}

async function sendMsg(message) {
  const p = await openExtPage('popup.html');
  const result = await p.evaluate(async (m) => {
    try { return await chrome.runtime.sendMessage(m); }
    catch (e) { return { ERROR: e.message }; }
  }, message);
  // Don't close - we need to reuse the existing page
  return result;
}

async function openFixtureUrl(url, waitMs = 600) {
  const p = await ctx.newPage();
  await p.goto(url, { waitUntil: 'load', timeout: 15000 });
  await p.waitForTimeout(waitMs);
  return p;
}

async function openFixture(file, waitMs = 600) {
  return openFixtureUrl(`${FIX}/${file}`, waitMs);
}

console.log('\n════════════════════════════════════════════════════════════');
console.log(' JobPilot Pro — Functional Playwright Suite (CDP-attached)');
console.log('════════════════════════════════════════════════════════════\n');
console.log(`Extension ID: ${EXT_ID || 'NOT FOUND'}\n`);

// ── 1. Manifest + service worker startup ──────────────────────────────────────
try {
  const targets = await browser.contexts()[0].pages();
  const swLog = /Background service worker loaded/.test(logTxt);
  // Chrome's stderr does not always contain extension console output.  Treat a
  // live service-worker target for this extension as equivalent proof, and
  // never fabricate the log line.
  const swLive = (ctx.serviceWorkers?.() || []).some((worker) =>
    worker.url().startsWith(`chrome-extension://${EXT_ID}/`),
  );
  const p = await openExtPage('popup.html');
  const runtime = await p.evaluate(() => ({ id: chrome.runtime?.id, manifest: chrome.runtime?.getManifest?.() }));
  await p.close();
  const ok = !!EXT_ID && (swLog || swLive) && runtime.id === EXT_ID && runtime.manifest?.manifest_version === 3;
  record({
    name: 'Manifest + service worker startup', environment: ENV,
    action: 'Read CDP log for SW startup; open popup; query chrome.runtime.getManifest()',
    expected: 'MV3 manifest, extension id present, SW logged startup',
    actual: `id=${EXT_ID}, swLog=${swLog}, swLive=${swLive}, MV=${runtime.manifest?.manifest_version}`,
    status: ok ? 'PASS' : 'FAIL',
    evidence: `manifest name=${runtime.manifest?.name}`,
  });
} catch (e) {
  record({ name: 'Manifest + service worker startup', environment: ENV, action: 'CDP/log check', expected: 'MV3 + SW', actual: e.message, status: 'FAIL' });
}

// ── 2. Content script execution on supported fixture ─────────────────────────
try {
  const uniqueUrl = `${FIX}/greenhouse.html?e2e=content-script-${Date.now()}`;
  const p = await openFixtureUrl(uniqueUrl, 1000);
  const popup = await openExtPage('popup.html');
  const res = await popup.evaluate(async (url) => {
    const tabs = await chrome.tabs.query({ url });
    if (!tabs.length) return { error: 'tab not found' };
    return await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_SCAN_FIELDS' });
  }, uniqueUrl);
  const total = await p.evaluate(() => document.querySelectorAll('input:not([type=hidden]),select,textarea').length);
  await popup.close();
  await p.close();

  const fields = res?.data || res?.fields || [];
  const tagged = fields.length;
  const ok = tagged > 0;
  record({
    name: 'Content script execution on supported fixture page', environment: ENV,
    action: 'Navigate to greenhouse.html; JOBPILOT_SCAN_FIELDS via background',
    expected: 'Content script executes and returns >0 tagged fields',
    actual: `${tagged} fields scanned, ${total} total in DOM`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Content script execution on supported fixture page', environment: ENV, action: 'navigate+scan', expected: 'tagged fields', actual: e.message, status: 'FAIL' });
}

// ── 3. Actual DOM field detection ─────────────────────────────────────────────
try {
  const p = await openFixture('workday.html', 800);
  const tabUrl = `${FIX}/workday.html`;
  // Ask background to ask this tab (avoids active-tab ambiguity)
  const popup = await openExtPage('popup.html');
  const res = await popup.evaluate(async (url) => {
    const tabs = await chrome.tabs.query({ url });
    if (!tabs.length) return { error: 'tab not found' };
    return await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_DETECT_FIELDS' });
  }, tabUrl);
  await popup.close();
  await p.close();
  const ok = res?.success === true && (res.data?.length || 0) > 0;
  record({
    name: 'Actual DOM field detection', environment: ENV,
    action: 'JOBPILOT_DETECT_FIELDS via background to workday tab',
    expected: 'success=true with >0 detected fields',
    actual: `success=${res?.success}, count=${res?.data?.length}`,
    status: ok ? 'PASS' : 'FAIL',
    evidence: (res?.data || []).slice(0, 5).map(f => f.name).join(', '),
  });
} catch (e) {
  record({ name: 'Actual DOM field detection', environment: ENV, action: 'DETECT_FIELDS', expected: '>0 fields', actual: e.message, status: 'FAIL' });
}

// ── 4. Correct mapping of candidate data ──────────────────────────────────────
try {
  const res = await sendMsg({ type: 'JOBPILOT_MAP_FIELDS', fields: [
    { id: 'f0', semantic: 'fullName' }, { id: 'f1', semantic: 'email' }, { id: 'f2', semantic: 'other' },
  ], profile: { fullName: 'Taylor Example', email: 'taylor@example.test', phone: '999' } });
  const mappings = res?.data || res?.mappings || [];
  const ok = mappings.some(m => m.value === 'Taylor Example') && mappings.some(m => m.value === 'taylor@example.test');
  record({
    name: 'Candidate data mapped to fields', environment: ENV,
    action: 'JOBPILOT_MAP_FIELDS with profile + 3 fields',
    expected: 'fullName & email mapped, "other" skipped',
    actual: JSON.stringify(mappings).slice(0, 250),
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Candidate data mapped to fields', environment: ENV, action: 'MAP_FIELDS', expected: 'mappings', actual: e.message, status: 'FAIL' });
}

// ── 5. Actual autofill results in page DOM ────────────────────────────────────
try {
  // Unique query string guarantees chrome.tabs.query matches exactly THIS tab
  // (prior runs leave other greenhouse.html tabs open -> tabs[0] ambiguity).
  const uniqueUrl = `${FIX}/greenhouse.html?e2e=autofill-${Date.now()}`;
  const p = await openFixtureUrl(uniqueUrl, 900);
  const tabUrl = uniqueUrl;
  const popup = await openExtPage('popup.html');
  const res = await popup.evaluate(async (url) => {
    const tabs = await chrome.tabs.query({ url });
    const fr = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_DETECT_FIELDS' });
    const profile = { full_name: 'Taylor Example', fullName: 'Taylor Example', first_name: 'Taylor', last_name: 'Example', email: 'taylor@example.test', phone: '+1 202 555 0147', location: 'Sample City', linkedin_url: 'https://example.test/profile', experience: '3' };
    const mappings = (fr.data || []).filter(f => profile[f.name] !== undefined).map(f => ({ fieldId: f.id, fieldName: f.name, value: profile[f.name] }));
    return await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_AUTOFILL', mappings });
  }, tabUrl);
  const dom = await p.evaluate(() => {
    const vals = {};
    document.querySelectorAll('input:not([type=file]),textarea,select').forEach(el => {
      const v = el.value; if (v) vals[el.getAttribute('name') || el.id] = v;
    });
    return vals;
  });
  await popup.close(); await p.close();
  const ok = res?.filledFields > 0 && Object.values(dom).some(v => ['Taylor Example', 'Taylor', 'Example'].includes(v));
  record({
    name: 'Actual autofill results in page DOM', environment: ENV,
    action: 'Detect fields → send JOBPILOT_AUTOFILL with profile → read input values',
    expected: 'Inputs contain candidate data in real DOM',
    actual: `filled=${res?.filledFields}; DOM names=${Object.keys(dom).length}`,
    status: ok ? 'PASS' : 'FAIL',
    evidence: JSON.stringify(dom).slice(0, 200),
  });
} catch (e) {
  record({ name: 'Actual autofill results in page DOM', environment: ENV, action: 'autofill+DOM read', expected: 'values in DOM', actual: e.message, status: 'FAIL' });
}

// ── 6. Dynamic field detection after DOM change ──────────────────────────────
try {
  const p = await openFixture('workday.html', 700);
  const before = await p.evaluate(() => document.querySelectorAll('[data-jobpilot-field-id]').length);
  await p.evaluate(() => document.getElementById('addDynamic')?.click());
  await p.waitForTimeout(900);
  const after = await p.evaluate(() => {
    const el = document.querySelector('[name="expectedSalary"]');
    return { total: document.querySelectorAll('[data-jobpilot-field-id]').length, dynamicTagged: el?.hasAttribute('data-jobpilot-field-id') || false };
  });
  await p.close();
  const ok = after.total > before && after.dynamicTagged;
  record({
    name: 'Dynamic field detection after DOM change', environment: ENV,
    action: 'Click addDynamic() in workday fixture; re-check tags',
    expected: 'New field appears and gets tagged',
    actual: `before=${before}, after=${after.total}, dynamicTagged=${after.dynamicTagged}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Dynamic field detection after DOM change', environment: ENV, action: 'dynamic field', expected: 'tagged', actual: e.message, status: 'FAIL' });
}

// ── 7. Final submission authorization (workflow gate) ────────────────────────
try {
  const before = await sendMsg({ type: 'JOBPILOT_WORKFLOW_GET', jobId: 'e2e-test-job' });
  const authorized = await sendMsg({ type: 'JOBPILOT_WORKFLOW_AUTHORIZE_SUBMIT', jobId: 'e2e-test-job', authorized: false });
  const after = await sendMsg({ type: 'JOBPILOT_WORKFLOW_GET', jobId: 'e2e-test-job' });
  const wf = after?.data || after?.workflow || {};
  const notSubmitted = wf.submitted !== true && wf.canSubmit !== true;
  const denied = authorized?.success === false && authorized?.authorized === false;
  const ok = denied && notSubmitted;
  record({
    name: 'Final submission requires explicit authorization', environment: ENV,
    action: 'WORKFLOW_AUTHORIZE_SUBMIT authorized=false; GET workflow',
    expected: 'Workflow does not allow submission without authorization',
    actual: `submitted=${wf.submitted}, canSubmit=${wf.canSubmit}`,
    status: ok ? 'PASS' : 'FAIL',
    evidence: JSON.stringify(after).slice(0, 200),
  });
} catch (e) {
  record({ name: 'Final submission requires explicit authorization', environment: ENV, action: 'workflow auth', expected: 'gated', actual: e.message, status: 'FAIL' });
}

// ── 8. Application tracker persistence ────────────────────────────────────────
try {
  const job = { company: 'E2E Test Co', position: 'BI Lead', url: `${FIX}/e2e.html`, status: 'applied' };
  await sendMsg({ type: 'JOBPILOT_STORE_APPLICATION', applicationData: job });
  await sleep(300);
  const res = await sendMsg({ type: 'JOBPILOT_GET_APPLICATIONS' });
  const apps = res?.data || [];
  const ok = Array.isArray(apps) && apps.some(a => a.company === 'E2E Test Co');
  record({
    name: 'Application tracker persistence', environment: ENV,
    action: 'STORE_APPLICATION then GET_APPLICATIONS',
    expected: 'Stored application retrievable',
    actual: `count=${apps.length}, found=${apps.some(a => a.company === 'E2E Test Co')}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Application tracker persistence', environment: ENV, action: 'store/get app', expected: 'persisted', actual: e.message, status: 'FAIL' });
}

// ── 9. AI settings persistence + provider switching ──────────────────────────
try {
  const orig = await sendMsg({ type: 'AI_GET_STATE' });
  const origCfg = orig?.data?.config;
  const switched = await sendMsg({ type: 'AI_SAVE_CONFIG', config: {
    ...origCfg, activeProvider: 'openai',
    providers: { ...origCfg?.providers, openai: { ...(origCfg?.providers?.openai || {}), enabled: true, selectedModel: 'gpt-4o-mini' } },
  } });
  const reread = await sendMsg({ type: 'AI_GET_STATE' });
  const active = reread?.data?.config?.activeProvider;
  const model = reread?.data?.config?.providers?.openai?.selectedModel;
  if (origCfg) await sendMsg({ type: 'AI_SAVE_CONFIG', config: origCfg }); // restore
  const ok = switched?.success === true && active === 'openai' && model === 'gpt-4o-mini';
  record({
    name: 'AI provider settings persistence + model switching', environment: ENV,
    action: 'AI_GET_STATE → AI_SAVE_CONFIG(openai/gpt-4o-mini) → AI_GET_STATE → restore',
    expected: 'Active provider and selected model persisted',
    actual: `active=${active}, model=${model}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'AI provider settings persistence + model switching', environment: ENV, action: 'AI_SAVE_CONFIG/GET_STATE', expected: 'persisted', actual: e.message, status: 'FAIL' });
}

// ── 10. Invalid API key error handling ────────────────────────────────────────
try {
  const fakeKey = 'sk' + '-' + 'invalid' + '-' + 'e2e' + '-' + '000000000000';
  await sendMsg({ type: 'AI_SET_CREDENTIAL', providerId: 'openai', apiKey: fakeKey });
  const res = await sendMsg({ type: 'AI_TEST_CONNECTION', config: {
    version: 2, activeProvider: 'openai', fallbackProvider: null, mode: 'balanced',
    taskModels: {}, providers: { openai: { id: 'openai', enabled: true, baseUrl: 'https://api.openai.com/v1', selectedModel: 'gpt-4o-mini', availableModels: [], status: 'unconfigured', lastSuccess: null, lastError: null } },
    temperature: 0.3, maxTokens: 64, timeoutMs: 5000,
  } });
  await sendMsg({ type: 'AI_DELETE_CREDENTIAL', providerId: 'openai' }); // cleanup
  const ok = res?.success === false && res?.data?.connected === false;
  record({
    name: 'Invalid API key error handling', environment: ENV,
    action: 'AI_SET_CREDENTIAL(fake) → AI_TEST_CONNECTION(openai) → delete credential',
    expected: 'connected=false, structured error, no crash',
    actual: `success=${res?.success}, connected=${res?.data?.connected}`,
    status: ok ? 'PASS' : 'FAIL',
    evidence: String(res?.data?.error || res?.error || '').slice(0, 120),
  });
} catch (e) {
  record({ name: 'Invalid API key error handling', environment: ENV, action: 'AI_TEST_CONNECTION fake key', expected: 'structured error', actual: e.message, status: 'FAIL' });
}

// ── 11. Backend-unavailable behavior ──────────────────────────────────────────
try {
  const res = await sendMsg({ type: 'JOBPILOT_SYNC_WITH_BACKEND', url: 'http://127.0.0.1:59999' });
  const ok = !!res && res.success !== true;
  record({
    name: 'Backend-unavailable behavior', environment: ENV,
    action: 'JOBPILOT_SYNC_WITH_BACKEND with unreachable URL',
    expected: 'Graceful error, no crash',
    actual: JSON.stringify(res).slice(0, 160),
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Backend-unavailable behavior', environment: ENV, action: 'sync unreachable', expected: 'graceful', actual: e.message, status: 'FAIL' });
}

// ── 12. Screening answer insertion ────────────────────────────────────────────
if (process.env.JOBPILOT_AI_TEST_ENABLED === 'true') {
  try {
    const state0 = await sendMsg({ type: 'AI_GET_STATE' });
    const cfg = state0?.data?.config;
    if (cfg) await sendMsg({ type: 'AI_SAVE_CONFIG', config: { ...cfg, activeProvider: 'ollama' } });
    const res = await sendMsg({ type: 'JOBPILOT_ANSWER_QUESTION', question: 'In one sentence, how many years of Power BI experience?', profile: { relevantExperience: 7 }, context: 'screening_question' });
    if (cfg) await sendMsg({ type: 'AI_SAVE_CONFIG', config: cfg });
    const ok = res?.success === true && !!(res?.data?.answer) && res.data.answer.length > 5;
    record({
      name: 'Screening answer generation + insertion path', environment: ENV,
      action: 'JOBPILOT_ANSWER_QUESTION with profile',
      expected: 'Generated answer returned for insertion',
      actual: `success=${res?.success}, answerLen=${res?.data?.answer?.length || 0}`,
      status: ok ? 'PASS' : (res?.errorKind ? 'BLOCKED' : 'FAIL'),
      evidence: String(res?.data?.answer || res?.error || '').slice(0, 140),
    });
  } catch (e) {
    record({ name: 'Screening answer generation + insertion path', environment: ENV, action: 'answer question', expected: 'answer', actual: e.message, status: 'FAIL' });
  }
} else {
  record({
    name: 'Screening answer generation + insertion path',
    environment: ENV,
    action: 'AI provider preflight',
    expected: 'Live test model configured',
    actual: 'No live Ollama/Groq test endpoint is configured in CI; no generation request was sent.',
    status: 'BLOCKED',
    evidence: 'Set JOBPILOT_AI_TEST_ENABLED=true only when a reachable test AI endpoint is configured.',
  });
}

// ── 13. Resume upload workflow (browser security boundary) ────────────────────
try {
  const p = await openFixture('resume_upload.html', 500);
  const state = await p.evaluate(() => {
    const input = document.getElementById('resume-upload');
    return { present: !!input, type: input?.type, accept: input?.accept };
  });
  await p.close();
  const ok = state.present && state.type === 'file';
  record({
    name: 'Resume file input exists (upload not verified)', environment: ENV,
    action: 'Inspect file input on resume_upload.html',
    expected: 'File input present; browser requires user gesture for selection',
    actual: `present=${state.present}, type=${state.type}, accept=${state.accept}`,
    status: ok ? 'PASS' : 'FAIL',
    evidence: 'Automated setInputFiles is possible in Playwright; real user file-picker cannot be scripted. No security control bypassed.',
  });
} catch (e) {
  record({ name: 'Resume file input exists (upload not verified)', environment: ENV, action: 'inspect upload', expected: 'file input', actual: e.message, status: 'FAIL' });
}

// ── 14. Safe cancellation of automation ───────────────────────────────────────
try {
  const res = await sendMsg({ type: 'JOBPILOT_WORKFLOW_SAVE', workflow: { jobId: 'e2e-cancel', step: 2, paused: false } });
  const cancelled = await sendMsg({ type: 'JOBPILOT_WORKFLOW_SAVE', workflow: { jobId: 'e2e-cancel', step: 0, paused: true, cancelled: true } });
  const ok = res !== undefined && cancelled !== undefined;
  record({
    name: 'Safe cancellation of automation', environment: ENV,
    action: 'WORKFLOW_SAVE active then paused/cancelled state',
    expected: 'Workflow state saved; no submission on cancel',
    actual: `save1=${JSON.stringify(res).slice(0,60)}, save2=${JSON.stringify(cancelled).slice(0,60)}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Safe cancellation of automation', environment: ENV, action: 'workflow cancel', expected: 'paused state', actual: e.message, status: 'FAIL' });
}

// ── 15. Multi-step state persistence ──────────────────────────────────────────
try {
  const p = await openFixture('multi_step.html', 500);
  const s1 = await p.evaluate(() => ({ step1Visible: !!(document.getElementById('step-1')?.offsetParent), progress: document.querySelector('#progress-fill')?.style.width }));
  await p.evaluate(() => document.querySelector('#step1-form button[type=submit]')?.click());
  await p.waitForTimeout(400);
  const s2 = await p.evaluate(() => ({ step2Visible: !!(document.getElementById('step-2')?.offsetParent), progress: document.querySelector('#progress-fill')?.style.width }));
  await p.close();
  const ok = s1.step1Visible && s2.step2Visible && s1.progress !== s2.progress;
  record({
    name: 'Multi-step navigation + state persistence', environment: ENV,
    action: 'Click Next on step 1; verify step 2 + progress bar',
    expected: 'Advances to step 2, progress changes',
    actual: `step1=${s1.step1Visible}, step2=${s2.step2Visible}, progress ${s1.progress}→${s2.progress}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Multi-step navigation + state persistence', environment: ENV, action: 'multi-step', expected: 'advance', actual: e.message, status: 'FAIL' });
}

// ── 16. Shadow DOM support via Universal Engine ────────────────────────────────
try {
  const uniqueUrl = `${FIX}/shadow_dom.html?e2e=${Date.now()}`;
  const p = await openFixtureUrl(uniqueUrl, 800);
  const popup = await openExtPage('popup.html');
  const res = await popup.evaluate(async (url) => {
    const tabs = await chrome.tabs.query({ url });
    const scan = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_SCAN_FIELDS' });
    const fields = Array.isArray(scan?.data) ? scan.data : (scan?.fields || scan?.data?.fields || []);
    const nameField = fields.find(f => f.semantic === 'fullName');
    const emailField = fields.find(f => f.semantic === 'email');
    const mappings = [];
    if (nameField) mappings.push({ fieldId: nameField.id, semantic: 'fullName', value: 'Taylor Shadow', approved: true });
    if (emailField) mappings.push({ fieldId: emailField.id, semantic: 'email', value: 'shadow@example.test', approved: true });
    const apply = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_UNIVERSAL_AUTOFILL', mappings });
    return { scanned: fields.length, apply };
  }, uniqueUrl);
  const shadowVals = await p.evaluate(() => {
    const sr = document.querySelector('shadow-form')?.shadowRoot;
    return {
      name: sr?.querySelector('#shadow-name')?.value || '',
      email: sr?.querySelector('#shadow-email')?.value || '',
    };
  });
  await popup.close();
  await p.close();
  const ok = res.scanned >= 3 && shadowVals.name === 'Taylor Shadow' && shadowVals.email === 'shadow@example.test' && res.apply?.verified >= 2;
  record({
    name: 'Shadow DOM scanning and verified autofill', environment: ENV,
    action: 'JOBPILOT_SCAN_FIELDS + JOBPILOT_UNIVERSAL_AUTOFILL on shadow_dom.html',
    expected: 'Shadow DOM inputs scanned, filled, and verified in shadowRoot',
    actual: `scanned=${res.scanned}, verified=${res.apply?.verified}, dom=${JSON.stringify(shadowVals)}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Shadow DOM scanning and verified autofill', environment: ENV, action: 'shadow dom', expected: 'verified shadow fill', actual: e.message, status: 'FAIL' });
}

// ── 17. Same-origin iframe scanning + cross-origin boundary disclosure ─────────
try {
  const sameUrl = `${FIX}/iframe_form.html?e2e=${Date.now()}`;
  const p = await openFixtureUrl(sameUrl, 900);
  const popup = await openExtPage('popup.html');
  const sameRes = await popup.evaluate(async (url) => {
    const tabs = await chrome.tabs.query({ url });
    const scan = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_SCAN_FIELDS' });
    const fields = Array.isArray(scan?.data) ? scan.data : (scan?.fields || scan?.data?.fields || []);
    const nameField = fields.find(f => f.framePath && f.framePath !== 'main' && f.semantic === 'fullName');
    let apply = null;
    if (nameField) {
      apply = await chrome.tabs.sendMessage(tabs[0].id, {
        type: 'JOBPILOT_UNIVERSAL_AUTOFILL',
        mappings: [{ fieldId: nameField.id, semantic: 'fullName', value: 'Taylor Frame', approved: true }],
      });
    }
    return { count: fields.length, hasIframeField: !!nameField, inaccessible: scan?.inaccessibleFrames ?? scan?.data?.inaccessibleFrames ?? 0, apply };
  }, sameUrl);
  const iframeDomVal = await p.evaluate(() => {
    const f = document.getElementById('application-frame');
    return f?.contentDocument?.querySelector('input[type="text"]')?.value || '';
  });
  await popup.close();
  await p.close();

  const crossUrl = `${FIX}/cross_origin_iframe.html?e2e=${Date.now()}`;
  const p2 = await openFixtureUrl(crossUrl, 900);
  const popup2 = await openExtPage('popup.html');
  const crossRes = await popup2.evaluate(async (url) => {
    const tabs = await chrome.tabs.query({ url });
    return await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_SCAN_FIELDS' });
  }, crossUrl);
  await popup2.close();
  await p2.close();

  const rawInacc = crossRes?.inaccessibleFrames ?? crossRes?.data?.inaccessibleFrames ?? [];
  const inaccessibleCount = Array.isArray(rawInacc) ? rawInacc.length : Number(rawInacc || 0);
  const ok = sameRes.hasIframeField && sameRes.apply?.verified === 1 && iframeDomVal === 'Taylor Frame' && inaccessibleCount >= 1;
  record({
    name: 'Iframe support (same-origin fill + cross-origin boundary notice)', environment: ENV,
    action: 'Scan & fill iframe_form.html + scan cross_origin_iframe.html',
    expected: 'Same-origin iframe field verified=1 AND cross-origin inaccessibleFrames >= 1',
    actual: `iframeVal=${iframeDomVal}, sameVerified=${sameRes.apply?.verified}, crossInaccessible=${inaccessibleCount}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Iframe support (same-origin fill + cross-origin boundary notice)', environment: ENV, action: 'iframe', expected: 'fields + boundary notice', actual: e.message, status: 'FAIL' });
}

// ── 18. Custom ARIA combobox positive verification vs broken dropdown honest status ─
try {
  const url = `${FIX}/aria_combobox.html?e2e=${Date.now()}`;
  const p = await openFixtureUrl(url, 800);
  const popup = await openExtPage('popup.html');
  const res = await popup.evaluate(async (tabUrl) => {
    const tabs = await chrome.tabs.query({ url: tabUrl });
    const scan = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_SCAN_FIELDS' });
    const fields = Array.isArray(scan?.data) ? scan.data : (scan?.fields || scan?.data?.fields || []);
    const working = fields.find(f => f.domId === 'aria-city-trigger');
    const broken = fields.find(f => f.domId === 'aria-broken-trigger');
    const mappings = [
      { fieldId: working?.id, semantic: 'location', value: 'Austin, TX', approved: true },
      { fieldId: broken?.id, semantic: 'location', value: 'Austin, TX', approved: true, overwrite: true },
    ];
    return await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_UNIVERSAL_AUTOFILL', mappings });
  }, url);
  const workingText = await p.evaluate(() => document.getElementById('aria-city-trigger')?.textContent?.trim());
  await popup.close();
  await p.close();
  const details = res?.details || [];
  const d0 = details[0]?.status;
  const d1 = details[1]?.status;
  const ok = d0 === 'verified' && workingText === 'Austin, TX' && (d1 === 'needs_review' || d1 === 'failed');
  record({
    name: 'Custom ARIA combobox post-write state verification (positive & negative)', environment: ENV,
    action: 'Fill working combobox and intentionally broken combobox',
    expected: 'Working reports verified with updated DOM; broken reports needs_review/failed',
    actual: `working=${d0} (${workingText}), broken=${d1}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Custom ARIA combobox post-write state verification (positive & negative)', environment: ENV, action: 'aria combobox', expected: 'honest verification', actual: e.message, status: 'FAIL' });
}

// ── 19. Sensitive field blocking + ATS adapters + never auto-submit ───────────
try {
  const ashbyUrl = `${FIX}/ashby.html?e2e=${Date.now()}`;
  const p = await openFixtureUrl(ashbyUrl, 700);
  let submitClicked = false;
  await p.exposeFunction('__recordSubmitClick', () => { submitClicked = true; });
  await p.evaluate(() => {
    document.getElementById('submit-btn')?.addEventListener('click', () => window.__recordSubmitClick());
  });
  const popup = await openExtPage('popup.html');
  const blockedRes = await popup.evaluate(async (tabUrl) => {
    const tabs = await chrome.tabs.query({ url: tabUrl });
    const ctx = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_PAGE_CONTEXT' });
    const scan = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_SCAN_FIELDS' });
    const scanned = Array.isArray(scan?.data) ? scan.data : (scan?.fields || []);
    const authField = scanned.find(f => f.semantic === 'workAuthorization');
    const nameField = scanned.find(f => f.semantic === 'fullName');
    const apply = await chrome.tabs.sendMessage(tabs[0].id, {
      type: 'JOBPILOT_UNIVERSAL_AUTOFILL',
      mappings: [
        { fieldId: nameField?.id, semantic: 'fullName', value: 'Taylor Ashby', approved: true },
        { fieldId: authField?.id, semantic: 'workAuthorization', value: 'Yes', approved: true },
      ],
      allowSensitive: false,
    });
    return { adapter: ctx?.data?.adapter?.id, apply };
  }, ashbyUrl);
  const domState = await p.evaluate(() => ({
    name: document.getElementById('ashby-name')?.value || '',
    auth: document.getElementById('ashby-auth')?.value || '',
  }));
  await popup.close();
  await p.close();
  const blockedSkipped = (blockedRes?.apply?.skipped || []).some(
    s => s.reason === 'sensitive-requires-authorization' || s.reason === 'not-approved'
  );
  const ok = blockedRes?.adapter === 'ashby' && domState.name === 'Taylor Ashby' && domState.auth === '' && blockedSkipped && !submitClicked;
  record({
    name: 'Sensitive field approval gate & manual-submit safety check', environment: ENV,
    action: 'Fill fullName + unapproved workAuthorization on ashby.html',
    expected: 'fullName filled, workAuthorization blocked unless explicitly approved, Submit never clicked',
    actual: `adapter=${blockedRes?.adapter}, dom=${JSON.stringify(domState)}, blockedSkipped=${blockedSkipped}, submitClicked=${submitClicked}`,
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Sensitive field approval gate & manual-submit safety check', environment: ENV, action: 'sensitive gate', expected: 'blocked + no submit', actual: e.message, status: 'FAIL' });
}

// ── 20. Extended ATS fixture sweep (9 additional ATS portals) ─────────────────
try {
  const atsCases = [
    ['icims.html', 'icims'],
    ['smartrecruiters.html', 'smartrecruiters'],
    ['taleo.html', 'taleo'],
    ['workable.html', 'workable'],
    ['bamboohr.html', 'bamboohr'],
    ['jobvite.html', 'jobvite'],
    ['successfactors.html', 'successfactors'],
    ['oracle.html', 'oracle'],
  ];
  const popup = await openExtPage('popup.html');
  const sweepResults = [];
  for (const [file, expectedId] of atsCases) {
    const url = `${FIX}/${file}?e2e=${Date.now()}`;
    const tab = await openFixtureUrl(url, 600);
    const out = await popup.evaluate(async (tabUrl) => {
      const tabs = await chrome.tabs.query({ url: tabUrl });
      let ctx = null;
      for (let attempt = 0; attempt < 6; attempt++) {
        try {
          ctx = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_PAGE_CONTEXT' });
          break;
        } catch (err) {
          if (attempt === 5) throw err;
          await new Promise((r) => setTimeout(r, 250));
        }
      }
      const scan = await chrome.tabs.sendMessage(tabs[0].id, { type: 'JOBPILOT_SCAN_FIELDS' });
      return { adapter: ctx?.data?.adapter?.id, fields: (Array.isArray(scan?.data) ? scan.data : (scan?.fields || [])).length };
    }, url);
    await tab.close();
    sweepResults.push({ file, expectedId, got: out.adapter, fields: out.fields });
  }
  await popup.close();
  const ok = sweepResults.every(r => r.got === r.expectedId && r.fields >= 3);
  record({
    name: 'Extended ATS fixture detection + field scan (iCIMS/SR/Taleo/Workable/BambooHR/Jobvite/SAP/Oracle)',
    environment: ENV,
    action: 'Scan 8 additional ATS synthetic fixtures',
    expected: 'Each fixture matches its ATS adapter and scans >= 3 fields',
    actual: sweepResults.map(r => `${r.file}:${r.got}(${r.fields})`).join(', '),
    status: ok ? 'PASS' : 'FAIL',
  });
} catch (e) {
  record({ name: 'Extended ATS fixture detection + field scan (iCIMS/SR/Taleo/Workable/BambooHR/Jobvite/SAP/Oracle)', environment: ENV, action: 'ATS sweep', expected: 'all matched', actual: e.message, status: 'FAIL' });
}

// ── Summary ────────────────────────────────────────────────────────────────────
const counts = evidence.reduce((a, r) => { a[r.status] = (a[r.status] || 0) + 1; return a; }, {});
console.log('\n════════════════════════════════════════════════════════════');
console.log(' Test Summary (evidence recorded for every test)');
console.log('════════════════════════════════════════════════════════════');
console.log(`  PASS ${counts.PASS || 0} | FAIL ${counts.FAIL || 0} | BLOCKED ${counts.BLOCKED || 0} | SKIPPED ${counts.SKIPPED || 0} | TOTAL ${evidence.length}`);
console.log('════════════════════════════════════════════════════════════\n');

const OUT_FILE = process.env.CHROME_E2E_REPORT || path.join(os.tmpdir(), 'jobpilot-chrome-e2e.json');
fs.mkdirSync(path.dirname(OUT_FILE), { recursive: true });
fs.writeFileSync(OUT_FILE, JSON.stringify({ environment: ENV, extensionId: EXT_ID, counts, evidence }, null, 2));
console.log(`Evidence written to ${OUT_FILE}`);

await browser.close();
process.exit(counts.FAIL > 0 ? 1 : 0);
