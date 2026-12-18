#!/usr/bin/env node
/**
 * JobPilot Pro 4.0 — local Chrome/Playwright browser service.
 *
 * The Python agent worker drives this over HTTP on 127.0.0.1:8791. It is the only
 * component that touches Playwright/Chrome. One isolated BrowserContext per
 * session; no shared cookies; no page-provided code or instructions are ever
 * executed or followed.
 *
 * Safety invariants (see JOBPILOT_4_0_SECURITY_REPORT.md):
 *   - only http/https URLs are opened; file:, data:, javascript: are refused
 *   - /submit requires {"authorized": true}; without it nothing is clicked
 *   - CAPTCHA / login walls are reported, never solved or bypassed
 *   - /click refuses final-submit controls (only intermediate Next/Continue)
 *   - a submit click is reported as `submitted`; `confirmation_detected` only when
 *     independent evidence (URL/text/reference) is observed afterwards
 *   - screenshots + JSON evidence are written under tmp/agent-browser/evidence/
 */
import http from 'node:http';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const { chromium } = await import('playwright');

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.dirname(__dirname);
const EVIDENCE_ROOT = path.join(REPO_ROOT, 'tmp', 'agent-browser', 'evidence');
const HOST = process.env.HOST || '127.0.0.1';
const PORT = Number(process.env.PORT || 8791);
const HEADLESS = String(process.env.HEADLESS || 'true').toLowerCase() !== 'false';
const MAX_SESSIONS = Number(process.env.MAX_SESSIONS || 3);
const IDLE_MS = Number(process.env.SESSION_IDLE_MS || 10 * 60 * 1000);
const UPLOAD_ROOTS = [REPO_ROOT, path.join(REPO_ROOT, 'tmp')].map((p) => path.resolve(p));

let browserPromise = null;
let launchError = null;
const sessions = new Map();

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------
function json(res, status, payload) {
  const body = JSON.stringify(payload, null, 2);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let raw = '';
    req.on('data', (chunk) => {
      raw += chunk;
      if (raw.length > 2 * 1024 * 1024) reject(new Error('body too large'));
    });
    req.on('end', () => {
      if (!raw.trim()) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch {
        reject(new Error('invalid JSON body'));
      }
    });
    req.on('error', reject);
  });
}

function safeHttpUrl(raw) {
  try {
    const parsed = new URL(String(raw || '').trim());
    if (!['http:', 'https:'].includes(parsed.protocol)) return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

async function getBrowser() {
  if (launchError) throw launchError;
  if (!browserPromise) {
    browserPromise = (async () => {
      const args = ['--no-first-run', '--no-default-browser-check', '--disable-background-networking'];
      try {
        return await chromium.launch({ channel: 'chrome', headless: HEADLESS, args });
      } catch (chromeErr) {
        console.warn('[browser] system Chrome launch failed, falling back to bundled Chromium:', chromeErr.message);
        return await chromium.launch({ headless: HEADLESS, args });
      }
    })().catch((err) => {
      launchError = err;
      throw err;
    });
  }
  return browserPromise;
}

function newSessionId() {
  return crypto.randomBytes(10).toString('hex');
}

function sessionOr404(res, id) {
  const session = sessions.get(id);
  if (!session) {
    json(res, 404, { error: 'unknown_session', session_id: id });
    return null;
  }
  session.lastUsed = Date.now();
  return session;
}

async function openSession(url) {
  const safe = safeHttpUrl(url);
  if (!safe) throw Object.assign(new Error('Only http/https URLs are allowed'), { status: 400 });
  if (sessions.size >= MAX_SESSIONS) {
    // Close the least-recently-used session instead of failing outright.
    let oldest = null;
    for (const [id, session] of sessions) {
      if (!oldest || session.lastUsed < oldest.lastUsed) oldest = { id, ...session };
    }
    if (oldest) await closeSession(oldest.id);
  }
  const browser = await getBrowser();
  const context = await browser.newContext({
    viewport: { width: 1366, height: 900 },
    userAgent:
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36 JobPilotPro/4.0',
    javaScriptEnabled: true,
  });
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  const session = { id: newSessionId(), context, page, createdAt: Date.now(), lastUsed: Date.now(), evidenceDir: null };
  try {
    const response = await page.goto(safe, { waitUntil: 'domcontentloaded', timeout: 45000 });
    // Client-rendered ATS pages (Ashby, Workday) mount their form after the DOM
    // is ready. Measured on a live Ashby posting 2026-12-18: the page ends with
    // 10 visible inputs but the first analysis saw 0 because React had not
    // committed them yet. Wait for controls to attach, then let visibility settle.
    await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});
    await page
      .waitForSelector('input:not([type="hidden"]), textarea, select', { state: 'attached', timeout: 3000 })
      .catch(() => {});
    await page.waitForTimeout(700);
    if (response && response.status() >= 500) {
      // Still analyse: some sites render an error page with a usable body.
    }
  } catch (err) {
    await context.close().catch(() => {});
    throw Object.assign(new Error(`Could not open the page: ${err.message}`), { status: 502 });
  }
  sessions.set(session.id, session);
  return session;
}

async function closeSession(id) {
  const session = sessions.get(id);
  if (!session) return false;
  sessions.delete(id);
  await session.context.close().catch(() => {});
  return true;
}

// ---------------------------------------------------------------------------
// page analysis
// ---------------------------------------------------------------------------
const ATS_RULES = {
  workday: { hosts: [/myworkdayjobs\.com/, /workday\.com/], dom: ['[data-automation-id]', '[data-uxi-widget-type]'], text: ['workday'] },
  greenhouse: { hosts: [/greenhouse\.io/], dom: ['#grnhse_iframe', '.application--container'], text: ['powered by greenhouse'] },
  lever: { hosts: [/lever\.co/], dom: ['.application-page', '.postings-group'], text: ['powered by lever'] },
  icims: { hosts: [/icims\.com/], dom: ['#icims_content'], text: ['icims'] },
  smartrecruiters: { hosts: [/smartrecruiters\.com/], dom: ['[data-test="application-form"]'], text: ['smartrecruiters'] },
  taleo: { hosts: [/taleo\.net/, /tbe\.taleo/], dom: ['#taleoContent'], text: ['taleo'] },
  successfactors: { hosts: [/successfactors\.com/, /sapsf\./], dom: ['#sfPageContainer'], text: ['successfactors'] },
  jobvite: { hosts: [/jobvite\.com/], dom: ['#jvapplication'], text: ['jobvite'] },
  workable: { hosts: [/workable\.com/], dom: ['[data-ui="application-form"]'], text: ['workable'] },
  bamboohr: { hosts: [/bamboohr\.com/], dom: ['#application_form'], text: ['bamboohr'] },
  ashby: { hosts: [/ashbyhq\.com/], dom: ['[class*="ashby"]'], text: ['ashby'] },
};

async function analysePage(page) {
  const data = await page.evaluate(() => {
    const isVisible = (el) => {
      if (!el) return false;
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };
    const labelOf = (el) => {
      const parts = [];
      if (el.id) {
        const explicit = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (explicit && explicit.innerText.trim()) parts.push(explicit.innerText.trim());
      }
      const wrapping = el.closest('label');
      if (wrapping && wrapping.innerText.trim()) parts.push(wrapping.innerText.trim());
      const aria = el.getAttribute('aria-label');
      if (aria) parts.push(aria.trim());
      const labelledBy = el.getAttribute('aria-labelledby');
      if (labelledBy) {
        labelledBy.split(/\s+/).forEach((id) => {
          const node = document.getElementById(id);
          if (node && node.innerText.trim()) parts.push(node.innerText.trim());
        });
      }
      if (!parts.length && el.placeholder) parts.push(el.placeholder.trim());
      if (!parts.length) {
        const prev = el.closest('p, div, td, li');
        const text = prev ? prev.innerText.trim().split('\n')[0] : '';
        if (text && text.length < 160) parts.push(text);
      }
      // Prefer the shortest confident label. Greenhouse, for example, wraps the
      // input in a <label> whose innerText repeats the explicit label, which used
      // to produce "First Name* First Name" (measured 2026-12-18).
      const cleaned = Array.from(new Set(parts.map((p) => p.trim()).filter(Boolean)))
        .map((p) => p.replace(/[*:]+$/, '').trim())
        .filter(Boolean)
        .sort((a, b) => a.length - b.length);
      const kept = [];
      for (const part of cleaned) {
        const needle = part.toLowerCase();
        if (kept.some((existing) => existing.toLowerCase().includes(needle))) continue;
        kept.push(part);
      }
      return kept.join(' ').replace(/\s+/g, ' ').trim().slice(0, 400);
    };
    const selectorOf = (el) => {
      if (el.id) return `#${CSS.escape(el.id)}`;
      if (el.name) return `${el.tagName.toLowerCase()}[name="${el.name}"]`;
      const path = [];
      let node = el;
      let depth = 0;
      while (node && node.nodeType === 1 && depth < 5) {
        let part = node.tagName.toLowerCase();
        if (node.type) part += `[type="${node.type}"]`;
        const siblings = node.parentElement ? Array.from(node.parentElement.children).filter((c) => c.tagName === node.tagName) : [];
        if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
        path.unshift(part);
        node = node.parentElement;
        depth += 1;
      }
      return path.join(' > ');
    };
    const fields = [];
    const controls = document.querySelectorAll('input, textarea, select');
    controls.forEach((el) => {
      const type = (el.getAttribute('type') || (el.tagName === 'TEXTAREA' ? 'textarea' : el.tagName === 'SELECT' ? 'select' : 'text')).toLowerCase();
      if (['hidden', 'submit', 'button', 'reset', 'image'].includes(type)) return;
      if (!isVisible(el)) return;
      fields.push({
        selector: selectorOf(el),
        label: labelOf(el),
        field_type: type === 'textarea' ? 'textarea' : type === 'select' ? 'select' : type,
        required: Boolean(el.required || el.getAttribute('aria-required') === 'true'),
        options: el.tagName === 'SELECT'
          ? Array.from(el.options).map((o) => (o.value ? o.textContent.trim() : '')).filter(Boolean)
          : type === 'radio'
            ? (el.name ? Array.from(document.querySelectorAll(`input[name="${CSS.escape(el.name)}"]`)).map((r) => labelOf(r)) : [labelOf(el)])
            : [],
        max_length: el.maxLength && el.maxLength > 0 ? el.maxLength : null,
        name: el.name || null,
        current_value: el.type === 'checkbox' || el.type === 'radio' ? (el.checked ? 'on' : '') : el.value || '',
        visible: true,
      });
    });
    const textOf = (el) => (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().toLowerCase();
    const submit_selectors = [];
    document.querySelectorAll('button, input[type=submit], input[type=button], a[role=button]').forEach((el) => {
      if (!isVisible(el)) return;
      const text = textOf(el);
      if (/(submit|apply|send application|submit application)/.test(text) && !/next|continue|back|save/.test(text)) {
        submit_selectors.push(selectorOf(el));
      }
    });
    const upload_selectors = [];
    document.querySelectorAll('input[type=file]').forEach((el) => {
      if (isVisible(el)) upload_selectors.push(selectorOf(el));
    });
    const passwordVisible = Array.from(document.querySelectorAll('input[type=password]')).some(isVisible);
    const bodyText = (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 8000);
    const lower = bodyText.toLowerCase();
    const login_required = passwordVisible || /sign in to (continue|apply)|log in to (continue|apply)/.test(lower);
    const datadome_detected =
      Boolean(document.querySelector('.datadome-captcha, [data-datadome], iframe[src*="datadome"], iframe[title*="DataDome" i]')) ||
      /datadome|verifying your browser|security check to continue|enable javascript and cookies/.test(lower);
    const captcha_detected =
      datadome_detected ||
      Boolean(document.querySelector('.g-recaptcha, .h-captcha, .cf-turnstile, iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"]')) ||
      /verify you are human|i'?m not a robot|confirm you are human/.test(lower);
    const stepSections = document.querySelectorAll('[data-step]').length;
    const stepIndicator = document.querySelector('#step-indicator, [class*="step-indicator"], [aria-label*="step"]');
    const stepText = stepIndicator ? (stepIndicator.innerText || stepIndicator.getAttribute('aria-label') || '').trim() : '';
    const visibleNext = Array.from(document.querySelectorAll('button, input[type=button]')).some((el) => {
      if (!isVisible(el)) return false;
      const t = textOf(el);
      return /^(next|continue|save and continue|save & continue)/.test(t);
    });
    const multi_step = stepSections > 1 || Boolean(stepText) || visibleNext;
    const metaAts = (document.querySelector('meta[name="jobpilot-ats"]') || {}).content || '';
    const generator = (document.querySelector('meta[name="generator"]') || {}).content || '';
    return {
      url: location.href,
      title: document.title,
      fields,
      submit_selectors: Array.from(new Set(submit_selectors)).slice(0, 5),
      upload_selectors: Array.from(new Set(upload_selectors)).slice(0, 3),
      login_required,
      captcha_detected,
      datadome_detected,
      multi_step,
      step_label: stepText || null,
      body_text: bodyText,
      meta_ats: metaAts,
      generator,
      heading: (document.querySelector('h1') || {}).innerText || '',
    };
  });

  const hostname = new URL(data.url).hostname.toLowerCase();
  let platform = 'generic';
  let confidence = 0.2;
  const metaAts = String(data.meta_ats || '').toLowerCase().trim();
  if (metaAts && ATS_RULES[metaAts]) {
    platform = metaAts;
    confidence = 0.95;
  } else {
    for (const [name, rule] of Object.entries(ATS_RULES)) {
      let score = 0;
      if (rule.hosts.some((re) => re.test(hostname))) score += 2;
      if (data.generator && data.generator.toLowerCase().includes(name)) score += 2;
      if (rule.text.some((t) => String(data.generator || '').toLowerCase().includes(t))) score += 1;
      if (data.body_text.toLowerCase().includes(name)) score += 1;
      if (score > confidence * 4) {
        platform = name;
        confidence = Math.min(0.9, 0.4 + score * 0.15);
      }
    }
  }

  return {
    url: data.url,
    title: data.title,
    ats_platform: platform,
    ats_confidence: confidence,
    fields: data.fields,
    submit_selectors: data.submit_selectors,
    upload_selectors: data.upload_selectors,
    login_required: data.login_required,
    captcha_detected: data.captcha_detected,
    datadome_detected: data.datadome_detected,
    multi_step: data.multi_step,
    step_label: data.step_label,
    body_text: data.body_text,
    screenshot_path: null,
    raw: {
      generator: data.generator,
      meta_ats: data.meta_ats,
      heading: data.heading,
      hostname,
      challenge_type: data.datadome_detected ? 'datadome' : data.captcha_detected ? 'captcha' : null,
    },
  };
}

async function screenshot(session, label = 'page') {
  try {
    if (!session.evidenceDir) {
      session.evidenceDir = path.join(EVIDENCE_ROOT, session.id);
      await fsp.mkdir(session.evidenceDir, { recursive: true });
    }
    const file = path.join(session.evidenceDir, `${label}-${Date.now()}.png`);
    await session.page.screenshot({ path: file, fullPage: true }).catch(() => {});
    return file;
  } catch {
    return null;
  }
}

async function writeEvidence(session, payload) {
  try {
    if (!session.evidenceDir) {
      session.evidenceDir = path.join(EVIDENCE_ROOT, session.id);
      await fsp.mkdir(session.evidenceDir, { recursive: true });
    }
    const file = path.join(session.evidenceDir, `submit-${Date.now()}.json`);
    await fsp.writeFile(file, JSON.stringify(payload, null, 2), 'utf8');
    return file;
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------
// fill / click / submit
// ---------------------------------------------------------------------------
function isTruthy(value) {
  const v = String(value ?? '').trim().toLowerCase();
  return ['1', 'true', 'yes', 'on', 'y', 'checked', 'agree'].includes(v);
}

function safeUploadPath(raw) {
  const resolved = path.resolve(String(raw || ''));
  const allowed = UPLOAD_ROOTS.some((root) => resolved === root || resolved.startsWith(root + path.sep));
  if (!allowed) return null;
  if (!fs.existsSync(resolved) || !fs.statSync(resolved).isFile()) return null;
  return resolved;
}

async function fillFields(session, values, uploads) {
  const results = { filled: 0, failed: [] };
  for (const item of Array.isArray(values) ? values : []) {
    const selector = String(item?.selector || '');
    const rawValue = item?.value ?? '';
    if (!selector) continue;
    try {
      const locator = session.page.locator(selector).first();
      if ((await locator.count()) === 0) {
        results.failed.push({ selector, error: 'element not found' });
        continue;
      }
      await locator.scrollIntoViewIfNeeded({ timeout: 5000 }).catch(() => {});
      const tag = await locator.evaluate((el) => el.tagName.toLowerCase());
      const type = await locator.evaluate((el) => (el.getAttribute('type') || '').toLowerCase());
      if (tag === 'select') {
        const options = await locator.evaluate((el) => Array.from(el.options).map((o) => ({ value: o.value, text: o.textContent.trim() })));
        const wanted = String(rawValue).trim().toLowerCase();
        const match = options.find((o) => o.text.toLowerCase() === wanted) ||
          options.find((o) => o.value.toLowerCase() === wanted) ||
          options.find((o) => o.text.toLowerCase().includes(wanted) && wanted);
        if (!match) {
          results.failed.push({ selector, error: `no option matching "${rawValue}"` });
          continue;
        }
        await locator.selectOption(match.value || { label: match.text });
      } else if (type === 'checkbox' || type === 'radio') {
        const shouldCheck = isTruthy(rawValue);
        const checked = await locator.isChecked().catch(() => false);
        if (shouldCheck && !checked) await locator.check({ timeout: 5000 }).catch(() => locator.click());
        if (!shouldCheck && checked) await locator.uncheck().catch(() => {});
      } else {
        await locator.fill('', { timeout: 5000 }).catch(() => {});
        await locator.fill(String(rawValue), { timeout: 8000 });
      }
      // Verify the value actually landed.
      const current = await locator.evaluate((el) => (el.type === 'checkbox' || el.type === 'radio' ? (el.checked ? 'on' : '') : el.value));
      if (type === 'checkbox' || type === 'radio') {
        const want = isTruthy(rawValue);
        if (Boolean(current) !== want) throw new Error('selection did not stick');
      } else if (tag === 'select') {
        if (!current) throw new Error('select value empty after set');
      } else if (String(current ?? '') !== String(rawValue) && !String(rawValue).startsWith('0')) {
        // Some inputs normalise (e.g. dates/phone); accept a non-empty value.
        if (!String(current ?? '').length) throw new Error('value empty after fill');
      }
      results.filled += 1;
    } catch (err) {
      results.failed.push({ selector, error: String(err.message || err).slice(0, 300) });
    }
  }
  for (const item of Array.isArray(uploads) ? uploads : []) {
    const selector = String(item?.selector || '');
    const uploadPath = safeUploadPath(item?.path);
    if (!selector) continue;
    if (!uploadPath) {
      results.failed.push({ selector, error: 'upload path is missing or outside the allowed roots' });
      continue;
    }
    try {
      const locator = session.page.locator(selector).first();
      if ((await locator.count()) === 0) {
        results.failed.push({ selector, error: 'file input not found' });
        continue;
      }
      await locator.setInputFiles(uploadPath, { timeout: 15000 });
      results.filled += 1;
    } catch (err) {
      results.failed.push({ selector, error: String(err.message || err).slice(0, 300) });
    }
  }
  return results;
}

const SUBMIT_TEXT = /^(submit|apply|apply now|send application|submit application|finish|complete application)$/i;

async function findSubmitControl(session) {
  const page = session.page;
  const candidates = await page.evaluate(() => {
    const isVisible = (el) => {
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') return false;
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };
    const out = [];
    document.querySelectorAll('button, input[type=submit], input[type=button], a[role=button]').forEach((el) => {
      if (!isVisible(el)) return;
      const text = (el.innerText || el.value || el.getAttribute('aria-label') || '').trim();
      const type = (el.getAttribute('type') || '').toLowerCase();
      out.push({ text, type, id: el.id || '', name: el.getAttribute('name') || '' });
    });
    return out;
  });
  const submit = candidates.find((c) => c.type === 'submit' || SUBMIT_TEXT.test(c.text));
  if (!submit) return null;
  if (submit.id) return { kind: 'css', value: `#${submit.id}` };
  if (submit.name) return { kind: 'css', value: `${submit.type === 'submit' ? 'input' : 'button'}[name="${submit.name}"]` };
  return { kind: 'text', value: submit.text };
}

async function clickControl(session, control) {
  if (control.kind === 'css') {
    return session.page.locator(control.value).first().click({ timeout: 15000 });
  }
  return session.page.getByRole('button', { name: control.value, exact: false }).first().click({ timeout: 15000 });
}

function extractionOf(url, text) {
  const haystack = `${url}\n${text}`;
  const patterns = [
    /(?:application|confirmation|reference|tracking)\s*(?:id|number|no\.?|ref(?:erence)?)?\s*[:#-]?\s*([A-Z]{2,6}[-_/]?\d{2,4}[-_/]?\d{2,6})/i,
    /[?&]ref=([A-Za-z0-9._-]{3,40})/i,
    /\b(APP-\d{4}-\d{4,})\b/,
  ];
  for (const pattern of patterns) {
    const match = haystack.match(pattern);
    if (match) return match[1];
  }
  return null;
}

function confirmationOf(url, text) {
  const lower = text.toLowerCase();
  const urlLower = url.toLowerCase();
  const already = /already (applied|submitted|an applicant)|application (already )?exists/.test(lower);
  const confirmed =
    already ||
    /thank you for (applying|your application)|application (has been |was )?(submitted|received|sent)|successfully (applied|submitted)|we(?:'ve| have) received your application|your application (is )?(in|complete)/.test(lower) ||
    /(thank-you|thankyou|success|confirmation|applied|application-submitted)/.test(urlLower);
  return { confirmed, already };
}

// ---------------------------------------------------------------------------
// HTTP API
// ---------------------------------------------------------------------------
async function handle(req, res) {
  const url = new URL(req.url, `http://${req.headers.host || `${HOST}:${PORT}`}`);
  const pathname = url.pathname;

  if (req.method === 'GET' && (pathname === '/health' || pathname === '/__alive')) {
    let chromeVersion = null;
    let playwrightVersion = null;
    try {
      const browser = await getBrowser();
      playwrightVersion = 'playwright';
      chromeVersion = browser.version();
    } catch (err) {
      return json(res, 200, {
        healthy: false,
        error: String(err.message || err).slice(0, 300),
        playwright: null,
        chrome: null,
        sessions: sessions.size,
        headless: HEADLESS,
      });
    }
    return json(res, 200, {
      healthy: true,
      chrome: chromeVersion,
      chrome_available: Boolean(chromeVersion),
      playwright: playwrightVersion,
      sessions: sessions.size,
      headless: HEADLESS,
      url: `http://${HOST}:${PORT}`,
    });
  }

  if (req.method === 'POST' && pathname === '/sessions') {
    const body = await readBody(req);
    const session = await openSession(body.url);
    const page = await analysePage(session.page);
    page.screenshot_path = await screenshot(session, 'open');
    return json(res, 200, { session_id: session.id, page });
  }

  const match = pathname.match(/^\/sessions\/([A-Za-z0-9_-]+)\/(analyze|fill|click|submit|screenshot|close|navigate)$/);
  if (match) {
    const session = sessionOr404(res, match[1]);
    if (!session) return undefined;
    const action = match[2];
    const body = req.method === 'POST' ? await readBody(req) : {};

    if (action === 'analyze') {
      return json(res, 200, { page: await analysePage(session.page) });
    }

    if (action === 'fill') {
      const result = await fillFields(session, body.values, body.uploads);
      const page = await analysePage(session.page);
      return json(res, 200, { ok: result.failed.length === 0, filled: result.filled, failed: result.failed, page });
    }

    if (action === 'click') {
      const selector = body.selector ? String(body.selector) : null;
      const text = body.text ? String(body.text) : null;
      if (!selector && !text) return json(res, 400, { error: 'selector or text is required' });
      if (text && SUBMIT_TEXT.test(text.trim())) {
        return json(res, 200, {
          ok: false,
          error: 'refusing to advance by clicking a submit control',
          page: await analysePage(session.page),
        });
      }
      const target = selector
        ? session.page.locator(selector).first()
        : session.page.getByRole('button', { name: text, exact: false }).or(
            session.page.getByRole('link', { name: text, exact: false }),
          ).first();
      if ((await target.count()) === 0) {
        return json(res, 200, { ok: false, error: 'control not found', page: await analysePage(session.page) });
      }
      const label = (await target.innerText().catch(() => '')) || '';
      if (SUBMIT_TEXT.test(label.trim())) {
        return json(res, 200, {
          ok: false,
          error: 'refusing to advance by clicking a submit control',
          page: await analysePage(session.page),
        });
      }
      try {
        await target.click({ timeout: 15000 });
        await session.page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});
      } catch (err) {
        return json(res, 200, { ok: false, error: String(err.message || err).slice(0, 300), page: await analysePage(session.page) });
      }
      return json(res, 200, { ok: true, clicked: selector || text, page: await analysePage(session.page) });
    }

    if (action === 'submit') {
      if (body.authorized !== true) {
        return json(res, 200, {
          submitted: false,
          confirmation_detected: false,
          blocked_reason: 'submit was not authorized by the agent',
          blocked_reason_code: 'not_authorized',
        });
      }
      const before = await analysePage(session.page);
      if (before.captcha_detected) {
        return json(res, 200, {
          submitted: false,
          confirmation_detected: false,
          blocked_reason: 'CAPTCHA detected — a human must complete the verification; the agent will not bypass it',
          blocked_reason_code: 'captcha',
          page: before,
        });
      }
      if (before.login_required) {
        return json(res, 200, {
          submitted: false,
          confirmation_detected: false,
          blocked_reason: 'Login required — the agent cannot authenticate on your behalf',
          blocked_reason_code: 'login_required',
          page: before,
        });
      }
      const control = await findSubmitControl(session);
      if (!control) {
        return json(res, 200, {
          submitted: false,
          confirmation_detected: false,
          blocked_reason: before.multi_step
            ? 'multi-step form not completed (no visible final submit control)'
            : 'no submit control found',
          blocked_reason_code: 'no_submit_control',
          page: before,
        });
      }
      const startedAt = Date.now();
      const beforeUrl = session.page.url();
      let clickError = null;
      try {
        await clickControl(session, control);
      } catch (err) {
        clickError = String(err.message || err).slice(0, 500);
      }
      await session.page.waitForLoadState('networkidle', { timeout: 25000 }).catch(() => {});
      await session.page.waitForTimeout(600).catch(() => {});

      const after = await analysePage(session.page);
      const { confirmed, already } = confirmationOf(session.page.url(), after.body_text);
      const reference = extractionOf(session.page.url(), after.body_text);
      const screenshotPath = await screenshot(session, 'confirm');
      const evidence = {
        action: 'submit',
        started_at: new Date(startedAt).toISOString(),
        before_url: beforeUrl,
        final_url: session.page.url(),
        click_error: clickError,
        confirmation_detected: confirmed,
        already_applied: already,
        reference,
        title: after.title,
        document_text_excerpt: after.body_text.slice(0, 4000),
        screenshot_path: screenshotPath,
        ats_platform: after.ats_platform,
        captcha_detected: after.captcha_detected,
        login_required: after.login_required,
      };
      const evidencePath = await writeEvidence(session, evidence);
      return json(res, 200, {
        submitted: true,
        confirmation_detected: confirmed,
        confirmation_text: after.body_text.slice(0, 600),
        reference,
        final_url: session.page.url(),
        evidence_path: evidencePath,
        blocked_reason: null,
        raw: evidence,
      });
    }

    if (action === 'navigate') {
      const target = safeHttpUrl(body.url);
      if (!target) return json(res, 400, { error: 'Only http/https URLs are allowed' });
      try {
        await session.page.goto(target, { waitUntil: 'domcontentloaded', timeout: 45000 });
        await session.page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});
      } catch (err) {
        return json(res, 200, { ok: false, error: String(err.message || err).slice(0, 300), page: await analysePage(session.page) });
      }
      return json(res, 200, { ok: true, page: await analysePage(session.page) });
    }

    if (action === 'screenshot') {
      return json(res, 200, { path: await screenshot(session, 'manual') });
    }

    if (action === 'close') {
      await closeSession(session.id);
      return json(res, 200, { ok: true });
    }
  }

  return json(res, 404, { error: 'not_found', path: pathname });
}

// ---------------------------------------------------------------------------
// server + lifecycle
// ---------------------------------------------------------------------------
const server = http.createServer((req, res) => {
  handle(req, res).catch((err) => {
    json(res, err.status || 500, { error: String(err.message || err).slice(0, 500) });
  });
});

const janitor = setInterval(() => {
  const now = Date.now();
  for (const [id, session] of [...sessions.entries()]) {
    if (now - session.lastUsed > IDLE_MS) closeSession(id);
  }
}, 60 * 1000);
janitor.unref?.();

server.listen(PORT, HOST, () => {
  console.log(`[browser-service] listening on http://${HOST}:${PORT} (headless=${HEADLESS})`);
});

async function shutdown() {
  clearInterval(janitor);
  for (const id of [...sessions.keys()]) await closeSession(id);
  try {
    const browser = await browserPromise;
    if (browser) await browser.close();
  } catch {
    /* ignore */
  }
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 3000).unref();
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
process.on('unhandledRejection', (err) => console.error('[browser-service] unhandled rejection', err));
process.on('uncaughtException', (err) => console.error('[browser-service] uncaught exception', err));
