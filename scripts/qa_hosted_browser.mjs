// Hosted end-to-end browser test against the deployed frontend.
// Real Chrome, real network. Records console errors, failed requests and page state.
import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const BASE = process.env.FE_URL || 'https://jobpilot-pro.vercel.app';
const OUT = process.env.QA_OUT || 'C:/Users/amitk/jobpilot-pro/tmp/hosted_browser';
fs.mkdirSync(OUT, { recursive: true });

const tag = Math.random().toString(36).slice(2, 10);
const email = `qa.web.${tag}@example.com`;
const password = 'Str0ng-QA-Pass-9x!';

const events = [];
const results = [];
const rec = (check, result, detail = '') => {
  results.push({ check, result, detail: String(detail).slice(0, 500) });
  console.log(`${result.padEnd(5)} ${check} :: ${String(detail).slice(0, 200)}`);
};

const browser = await chromium.launch({ channel: 'chrome', headless: true });
const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
const page = await ctx.newPage();

page.on('console', (m) => {
  if (m.type() === 'error') events.push({ kind: 'console', text: m.text().slice(0, 300) });
});
page.on('pageerror', (e) => events.push({ kind: 'pageerror', text: String(e).slice(0, 300) }));
page.on('requestfailed', (r) =>
  events.push({ kind: 'requestfailed', url: r.url().slice(0, 200), err: r.failure()?.errorText }),
);
page.on('response', (r) => {
  if (r.status() >= 400) events.push({ kind: 'http', url: r.url().slice(0, 200), status: r.status() });
});

try {
  // 1. signup page loads
  const resp = await page.goto(`${BASE}/signup`, { waitUntil: 'domcontentloaded', timeout: 60000 });
  rec('signup page HTTP 200', resp?.status() === 200 ? 'PASS' : 'FAIL', `status=${resp?.status()}`);
  await page.waitForSelector('input[type="email"]', { timeout: 30000 });

  // 2. API base wiring visible before submit
  const apiBase = await page.evaluate(() => window.__QA_BASE__ ?? null);

  // 3. fill + submit
  const inputs = page.locator('form input');
  await inputs.nth(0).fill('QA Web Synthetic');
  await inputs.nth(1).fill(email);
  await inputs.nth(2).fill(password);
  await inputs.nth(3).fill(password);
  await page.click('button[type="submit"]');

  await page.waitForTimeout(8000);
  const url = page.url();
  const bodyText = await page.evaluate(() => document.body.innerText.slice(0, 1500));
  rec('signup navigates to /overview', url.includes('/overview') ? 'PASS' : 'FAIL', `url=${url}`);

  const alert = await page.locator('[role="alert"]').first().textContent().catch(() => null);
  if (alert) rec('no signup error banner', 'FAIL', alert.trim());
  else rec('no signup error banner', 'PASS');

  await page.screenshot({ path: path.join(OUT, 'overview.png'), fullPage: true });

  // 4. visit each authenticated page
  for (const route of ['/overview', '/jobs', '/resume', '/applications', '/settings']) {
    const before = events.length;
    const r = await page.goto(`${BASE}${route}`, { waitUntil: 'networkidle', timeout: 60000 }).catch(() => null);
    await page.waitForTimeout(2500);
    const txt = await page.evaluate(() => document.body.innerText.slice(0, 400));
    const newEvents = events.slice(before);
    const bad = newEvents.filter((e) => e.kind !== 'console');
    const hasContent = txt.trim().length > 80;
    rec(`page ${route} renders`, r && r.status() === 200 && hasContent ? 'PASS' : 'FAIL',
        `status=${r?.status()} chars=${txt.trim().length} newErrors=${newEvents.length}`);
    if (bad.length) console.log('   network:', JSON.stringify(bad).slice(0, 600));
    await page.screenshot({ path: path.join(OUT, `${route.replace('/', '')}.png`), fullPage: true });
  }

  // 5. session persists across reload
  await page.goto(`${BASE}/overview`, { waitUntil: 'networkidle', timeout: 60000 });
  const stillAuthed = !page.url().includes('/login');
  rec('session persists across reload', stillAuthed ? 'PASS' : 'FAIL', page.url());

  // 6. logout clears session
  const logout = page.locator('button:has-text("Sign out"), a:has-text("Sign out")').first();
  if (await logout.count()) {
    await logout.click().catch(() => {});
    await page.waitForTimeout(3000);
    rec('logout returns to login', !page.url().includes('/overview') ? 'PASS' : 'FAIL', page.url());
  } else {
    rec('logout control present', 'FAIL', 'no sign-out control found');
  }
} catch (err) {
  rec('browser journey completed', 'FAIL', String(err));
  await page.screenshot({ path: path.join(OUT, 'failure.png'), fullPage: true }).catch(() => {});
}

const summary = {
  base: BASE, email, apiBase: null,
  passed: results.filter((r) => r.result === 'PASS').length,
  failed: results.filter((r) => r.result === 'FAIL').length,
  results, events,
};
fs.writeFileSync(path.join(OUT, 'results.json'), JSON.stringify(summary, null, 2));
console.log(`\n${summary.passed} passed, ${summary.failed} failed -> ${OUT}`);
await browser.close();
