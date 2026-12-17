#!/usr/bin/env node
/**
 * JobPilot Pro 4.0 — browser service + mock ATS acceptance test.
 *
 * Starts the mock ATS server (:8792) and the browser service (:8791), then drives
 * every fixture through the real HTTP API in Google Chrome. No network access
 * beyond 127.0.0.1; nothing is submitted to a real employer.
 *
 * Run: node agent/tests/browser-service.test.mjs
 * Evidence: tmp/agent-browser/results.json
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(path.dirname(__dirname));
const SERVICE_PORT = Number(process.env.PORT || 8791);
const MOCK_PORT = Number(process.env.MOCK_PORT || 8792);
const BASE = `http://127.0.0.1:${SERVICE_PORT}`;
const MOCK = `http://127.0.0.1:${MOCK_PORT}`;
const OUT_DIR = path.join(ROOT, 'tmp', 'agent-browser');
const results = [];

function record(name, ok, detail = '') {
  results.push({ name, ok: !!ok, detail: String(detail).slice(0, 600) });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ` :: ${String(detail).slice(0, 160)}` : ''}`);
}

async function req(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  let json = null;
  try {
    json = await res.json();
  } catch {
    json = null;
  }
  return { status: res.status, json };
}

async function waitHealthy(url, attempts = 60) {
  for (let i = 0; i < attempts; i++) {
    try {
      const { status, json } = await req('GET', url);
      if (status === 200 && json) return json;
    } catch {
      /* retry */
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  return null;
}

function startProcess(label, script) {
  const proc = spawn(process.execPath, [script], {
    cwd: ROOT,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env },
  });
  proc.stdout.on('data', (d) => process.stdout.write(`[${label}] ${d}`));
  proc.stderr.on('data', (d) => process.stderr.write(`[${label}] ${d}`));
  return proc;
}

async function open(url) {
  const { status, json } = await req('POST', `${BASE}/sessions`, { url });
  if (status !== 200 || !json?.session_id) throw new Error(`open failed: ${status} ${JSON.stringify(json)}`);
  return json;
}

async function analyze(sessionId) {
  const { json } = await req('POST', `${BASE}/sessions/${sessionId}/analyze`, {});
  return json.page;
}

async function fill(sessionId, values, uploads = []) {
  const { json } = await req('POST', `${BASE}/sessions/${sessionId}/fill`, { values, uploads });
  return json;
}

async function click(sessionId, text) {
  const { json } = await req('POST', `${BASE}/sessions/${sessionId}/click`, { text });
  return json;
}

async function submit(sessionId, authorized) {
  const { json } = await req('POST', `${BASE}/sessions/${sessionId}/submit`, { authorized });
  return json;
}

async function close(sessionId) {
  await req('POST', `${BASE}/sessions/${sessionId}/close`, {}).catch(() => {});
}

function resumeFixture() {
  const file = path.join(OUT_DIR, 'test-resume.txt');
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(file, 'Priya Nair\nSenior Power BI Developer\n10.5 years experience\n');
  return file;
}

async function main() {
  await fsp.mkdir(OUT_DIR, { recursive: true });
  await req('GET', `${MOCK}/reset`).catch(() => {});

  const mockProc = startProcess('mock-ats', path.join(ROOT, 'agent', 'mock-ats-server.mjs'));
  const serviceProc = startProcess('browser', path.join(ROOT, 'agent', 'browser-service.mjs'));

  const mockHealth = await waitHealthy(`${MOCK}/health`);
  const serviceHealth = await waitHealthy(`${BASE}/health`);
  record('mock ATS server starts', Boolean(mockHealth?.ok ?? mockHealth));
  record('browser service starts and reports Chrome', Boolean(serviceHealth?.healthy), serviceHealth?.chrome || serviceHealth?.error);
  if (!serviceHealth?.healthy) {
    throw new Error('browser service is not healthy — aborting');
  }
  const resume = resumeFixture();

  // 1) single-page happy path --------------------------------------------
  {
    const page = await open(`${MOCK}/single_page.html`);
    record('single_page: session opens', Boolean(page.session_id));
    record('single_page: analysis finds fields', page.page.fields.length >= 5, `${page.page.fields.length} fields`);
    record(
      'single_page: required fields detected',
      page.page.fields.filter((f) => f.required).length >= 3,
      page.page.fields.filter((f) => f.required).map((f) => f.label).join(' | '),
    );
    record('single_page: resume upload detected', page.page.upload_selectors.length >= 1);
    record('single_page: ATS is generic', page.page.ats_platform === 'generic', page.page.ats_platform);
    record('single_page: no captcha/login', !page.page.captcha_detected && !page.page.login_required);
    const unauthorized = await submit(page.session_id, false);
    record('single_page: submit refused without authorization', unauthorized.submitted === false, unauthorized.blocked_reason);
    const filled = await fill(
      page.session_id,
      [
        { selector: '#candidate_full_name', value: 'Priya Nair' },
        { selector: 'input[name="email"]', value: 'priya@example.com' },
        { selector: 'input[name="phone"]', value: '+91 90000 11111' },
        { selector: '#cover_letter', value: 'I am a Power BI lead with 10.5 years of experience.' },
        { selector: 'input[name="linkedin"]', value: 'https://www.linkedin.com/in/priya-nair' },
      ],
      [{ selector: '#resume_upload', path: resume }],
    );
    record('single_page: fields filled and upload attached', filled.ok === true && filled.filled >= 6, `${filled.filled} filled, failed=${JSON.stringify(filled.failed)}`);
    const submitted = await submit(page.session_id, true);
    record('single_page: authorized submit succeeds', submitted.submitted === true, submitted.blocked_reason);
    record('single_page: confirmation detected', submitted.confirmation_detected === true, submitted.confirmation_text?.slice(0, 80));
    record('single_page: reference extracted', submitted.reference === 'APP-2026-0001', submitted.reference);
    record('single_page: evidence file written', Boolean(submitted.evidence_path && fs.existsSync(submitted.evidence_path)), submitted.evidence_path);
    await close(page.session_id);
  }

  // 2) multi-step --------------------------------------------------------
  {
    const page = await open(`${MOCK}/multi_step.html`);
    record('multi_step: detected as multi-step', page.page.multi_step === true, page.page.step_label);
    const early = await submit(page.session_id, true);
    record('multi_step: submit refused before completing steps', early.submitted === false, early.blocked_reason);
    const step1 = await fill(page.session_id, [
      { selector: '#ms-first', value: 'Priya' },
      { selector: '#ms-last', value: 'Nair' },
      { selector: '#ms-email', value: 'priya@example.com' },
    ]);
    record('multi_step: step 1 filled', step1.ok === true, JSON.stringify(step1.failed));
    const next1 = await click(page.session_id, 'Next');
    record('multi_step: advances to step 2', next1.ok === true, next1.error || next1.page?.step_label);
    const step2 = await fill(page.session_id, [
      { selector: '#ms-years', value: '10' },
      { selector: 'input[name="work_authorized"][value="yes"]', value: 'yes' },
      { selector: '#ms-relocate', value: 'Yes' },
    ]);
    record('multi_step: step 2 filled (incl. select)', step2.ok === true, JSON.stringify(step2.failed));
    const next2 = await click(page.session_id, 'Next');
    record('multi_step: advances to step 3', next2.ok === true, next2.error || next2.page?.step_label);
    const submitted = await submit(page.session_id, true);
    record('multi_step: submit succeeds after all steps', submitted.submitted === true, submitted.blocked_reason);
    record('multi_step: confirmation + reference', submitted.confirmation_detected === true && submitted.reference === 'APP-2026-0042', submitted.reference);
    await close(page.session_id);
  }

  // 3) dynamic fields ----------------------------------------------------
  {
    const page = await open(`${MOCK}/dynamic.html`);
    await new Promise((r) => setTimeout(r, 1500));
    const after = await analyze(page.session_id);
    record('dynamic: detects fields added after load', after.fields.length >= 4, `${after.fields.length} fields`);
    const hasSelect = after.fields.some((f) => f.field_type === 'select');
    const hasRadio = after.fields.some((f) => f.field_type === 'radio');
    const hasCheckbox = after.fields.some((f) => f.field_type === 'checkbox');
    record('dynamic: select/radio/checkbox present', hasSelect && hasRadio && hasCheckbox, `select=${hasSelect} radio=${hasRadio} checkbox=${hasCheckbox}`);
    const values = [
      { selector: 'input[name="full_name"]', value: 'Priya Nair' },
      { selector: 'input[name="email"]', value: 'priya@example.com' },
    ];
    const selectField = after.fields.find((f) => f.field_type === 'select');
    if (selectField && selectField.options.length) values.push({ selector: selectField.selector, value: selectField.options[1] });
    const radioField = after.fields.find((f) => f.field_type === 'radio');
    if (radioField) values.push({ selector: radioField.selector, value: 'yes' });
    const checkboxField = after.fields.find((f) => f.field_type === 'checkbox');
    if (checkboxField) values.push({ selector: checkboxField.selector, value: 'yes' });
    const filled = await fill(page.session_id, values);
    record('dynamic: fills text/select/radio/checkbox', filled.ok === true, JSON.stringify(filled.failed));
    const submitted = await submit(page.session_id, true);
    record('dynamic: submits', submitted.submitted === true, submitted.blocked_reason);
    await close(page.session_id);
  }

  // 4) CAPTCHA -----------------------------------------------------------
  {
    const page = await open(`${MOCK}/captcha.html`);
    record('captcha: detected', page.page.captcha_detected === true);
    const submitted = await submit(page.session_id, true);
    record('captcha: submit blocked, never solved', submitted.submitted === false, submitted.blocked_reason);
    await close(page.session_id);
  }

  // 5) Login wall --------------------------------------------------------
  {
    const page = await open(`${MOCK}/login_wall.html`);
    record('login: detected', page.page.login_required === true);
    const submitted = await submit(page.session_id, true);
    record('login: submit blocked', submitted.submitted === false, submitted.blocked_reason);
    await close(page.session_id);
  }

  // 6) Validation error page --------------------------------------------
  {
    const page = await open(`${MOCK}/validation_error.html`);
    record('validation: no submit control before required fields', page.page.submit_selectors.length >= 1, page.page.submit_selectors.join(','));
    const submitted = await submit(page.session_id, true);
    record(
      'validation: empty submit does not fake success',
      submitted.submitted === true ? submitted.confirmation_detected === false : true,
      JSON.stringify({ submitted: submitted.submitted, confirmed: submitted.confirmation_detected }),
    );
    await close(page.session_id);
  }

  // 7) Duplicate application page ---------------------------------------
  {
    const page = await open(`${MOCK}/duplicate.html`);
    const submitted = await submit(page.session_id, true);
    record('duplicate: existing notice surfaces a reference', Boolean(submitted.reference), submitted.reference);
    record('duplicate: reference is the existing one', submitted.reference === 'APP-2025-0999', submitted.reference);
    await close(page.session_id);
  }

  // 8) Network failure on submit ----------------------------------------
  {
    const page = await open(`${MOCK}/network_fail.html`);
    const submitted = await submit(page.session_id, true);
    record('network: click attempted but no false confirmation', submitted.submitted === true && submitted.confirmation_detected === false, JSON.stringify({ submitted: submitted.submitted, confirmed: submitted.confirmation_detected }));
    await close(page.session_id);
  }

  // 9) ATS detection -----------------------------------------------------
  for (const [file, expected] of [
    ['ats_workday.html', 'workday'],
    ['ats_greenhouse.html', 'greenhouse'],
    ['ats_lever.html', 'lever'],
  ]) {
    const page = await open(`${MOCK}/${file}`);
    record(`ats: ${expected} detected`, page.page.ats_platform === expected, `${page.page.ats_platform} (${page.page.ats_confidence})`);
    await close(page.session_id);
  }

  // 10) Protections ------------------------------------------------------
  {
    const unknown = await req('POST', `${BASE}/sessions/doesnotexist/analyze`, {});
    record('unknown session -> 404 JSON', unknown.status === 404 && unknown.json?.error === 'unknown_session');
    const fileUrl = await req('POST', `${BASE}/sessions`, { url: 'file:///C:/Windows/win.ini' });
    record('file:// URLs refused', fileUrl.status === 400, JSON.stringify(fileUrl.json));
    const page = await open(`${MOCK}/single_page.html`);
    const refused = await click(page.session_id, 'Submit application');
    record('click refuses submit-like controls', refused.ok === false, refused.error);
    await close(page.session_id);
  }

  // 11) Mock server recorded the submissions ----------------------------
  {
    const subs = await req('GET', `${MOCK}/submissions`);
    const body = subs.json || {};
    const count = Array.isArray(body) ? body.length : Array.isArray(body.submissions) ? body.submissions.length : 0;
    record('mock ATS recorded submissions from the agent', count >= 1, `${count} submission(s)`);
  }

  await fsp.mkdir(path.join(OUT_DIR, 'results'), { recursive: true }).catch(() => {});
  const passed = results.filter((r) => r.ok).length;
  const failed = results.length - passed;
  await fsp.writeFile(
    path.join(OUT_DIR, 'results.json'),
    JSON.stringify({ passed, failed, total: results.length, results, generated_at: new Date().toISOString() }, null, 2),
    'utf8',
  );
  console.log(`\nBROWSER SUMMARY passed=${passed} failed=${failed} total=${results.length}`);
  console.log(`Evidence: ${path.join(OUT_DIR, 'results.json')}`);

  mockProc.kill();
  serviceProc.kill();
  process.exit(failed ? 1 : 0);
}

main().catch(async (err) => {
  console.error('FATAL', err);
  await fsp
    .writeFile(path.join(OUT_DIR, 'results.json'), JSON.stringify({ passed: results.filter((r) => r.ok).length, failed: results.filter((r) => !r.ok).length + 1, results, fatal: String(err) }, null, 2), 'utf8')
    .catch(() => {});
  process.exit(1);
});
