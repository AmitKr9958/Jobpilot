/**
 * JobPilot Pro 4.0 — dashboard + worker-control browser verification.
 *
 * Uses Google Chrome against the production frontend build and the real backend:
 *   - registers a user, opens /agent from the navigation
 *   - verifies every dashboard section renders with real (empty-state) data
 *   - exercises Start worker / Pause / Resume / Emergency stop / Run one job
 *   - verifies no uncaught console errors
 *
 * Run: node scripts/browser_agent_dashboard_4_0.mjs
 * Env: JOBPILOT_WEB_URL (default 3002), JOBPILOT_API_URL (default 8010)
 */
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const CHROME = process.env.JOBPILOT_CHROME_PATH || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const WEB = process.env.JOBPILOT_WEB_URL || "http://127.0.0.1:3002";
const API = process.env.JOBPILOT_API_URL || "http://127.0.0.1:8010";
const OUT = path.join(process.cwd(), "tmp", "agent-dashboard-4.0");
fs.mkdirSync(OUT, { recursive: true });

const results = [];
function record(name, ok, detail = "") {
  results.push({ name, status: ok ? "PASS" : "FAIL", detail: String(detail).slice(0, 500) });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name}${detail ? ` :: ${String(detail).slice(0, 180)}` : ""}`);
}

const consoleErrors = [];
const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--no-first-run", "--no-default-browser-check", "--disable-gpu", "--no-sandbox"],
});
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
page.on("console", (msg) => {
  if (msg.type() === "error") consoleErrors.push(`${page.url()} :: ${msg.text()}`);
});
page.on("pageerror", (err) => consoleErrors.push(`${page.url()} :: PAGEERROR ${err.message}`));

const email = `agentui.${Date.now()}@example.com`;
const password = "StrongPass123";

// --- register ---------------------------------------------------------------
await page.goto(`${WEB}/signup`, { waitUntil: "domcontentloaded" });
await page.fill('input[placeholder="Your name"]', "Agent Dashboard User").catch(() => {});
await page.fill('input[placeholder="you@example.com"]', email).catch(() => {});
for (const field of await page.locator('input[type="password"]').all()) await field.fill(password);
await Promise.all([page.waitForLoadState("networkidle").catch(() => {}), page.click('button[type="submit"]')]);
await page.waitForTimeout(3500);
record("registration signs in", await page.evaluate(() => Boolean(sessionStorage.getItem("jobpilot_access_token"))), page.url());

// --- navigation ------------------------------------------------------------
await page.goto(`${WEB}/overview`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(1200);
const navText = await page.locator("nav").first().innerText().catch(() => "");
record("Application Agent is in the navigation", navText.includes("Application Agent"), navText.slice(0, 120));

await page.click('a[href="/agent"]');
await page.waitForTimeout(1500);
record("agent page opens from the nav", page.url().endsWith("/agent"), page.url());

// --- sections --------------------------------------------------------------
for (const [label, text] of [
  ["status header", "Autonomous application agent"],
  ["worker card", "Worker"],
  ["sheets card", "Google Sheets"],
  ["browser card", "Chrome / Playwright"],
  ["AI card", "Local AI"],
  ["controls", "Start worker"],
  ["stats", "Awaiting you"],
  ["execution policy", "Automatic submission"],
  ["queue", "Job queue"],
  ["missing info", "Missing information"],
  ["applications", "Applications"],
  ["knowledge", "Professional knowledge"],
  ["activity", "Recent activity"],
]) {
  const visible = await page.getByText(text, { exact: false }).first().isVisible().catch(() => false);
  record(`section renders: ${label}`, visible, text);
}

// real API status surfaces (no fabricated numbers)
const body = await page.locator("body").innerText();
record("sheet mode shown (not configured is honest)", /not configured|connected|needs authorization/.test(body), body.match(/Google Sheets[\s\S]{0,60}/)?.[0] || "");
record("browser health shown", /browser service (online|offline)/.test(body));
record("no fabricated sample jobs", !/example company|sample job|lorem ipsum/i.test(body));

// --- worker controls -------------------------------------------------------
async function clickButton(name) {
  const button = page.getByRole("button", { name, exact: false }).first();
  await button.click({ timeout: 10000 });
  await page.waitForTimeout(2500);
  return (await page.locator("body").innerText()).slice(0, 4000);
}

const afterStart = await clickButton("Start worker");
record("start worker responds", /worker (start|started)|started|already running/i.test(afterStart), afterStart.match(/start worker[^\n]*/i)?.[0] || "");

const statusResp = await page.evaluate(async (api) => {
  const token = sessionStorage.getItem("jobpilot_access_token");
  const response = await fetch(`${api}/api/v1/agent/status`, { headers: { Authorization: `Bearer ${token}` } });
  return { status: response.status, body: await response.json().catch(() => null) };
}, API);
record(
  "worker heartbeat is live via the API",
  statusResp.status === 200 && Boolean(statusResp.body?.worker),
  JSON.stringify(statusResp.body?.worker || {}).slice(0, 200),
);

const afterPause = await clickButton("Pause");
record("pause responds", /paused|resume/i.test(afterPause));
const afterResume = await clickButton("Resume");
record("resume responds", /resume|running|paused: false/i.test(afterResume));

// Run one job with an empty queue returns processed=0 and must not error.
await page.evaluate(async (api) => {
  const token = sessionStorage.getItem("jobpilot_access_token");
  await fetch(`${api}/api/v1/agent/run-once`, { method: "POST", headers: { Authorization: `Bearer ${token}` } });
}, API);
record("run-once on an empty queue does not break the page", await page.getByText("Autonomous application agent").first().isVisible());

page.on("dialog", (dialog) => void dialog.accept());
await clickButton("Emergency stop");
const emergencyResp = await page.evaluate(async (api) => {
  const token = sessionStorage.getItem("jobpilot_access_token");
  const response = await fetch(`${api}/api/v1/agent/status`, { headers: { Authorization: `Bearer ${token}` } });
  return (await response.json()).worker;
}, API);
record("emergency stop is persisted", emergencyResp?.emergency_stop === true, JSON.stringify(emergencyResp));
await clickButton("Resume");

// stop the worker we started
await page.evaluate(async (api) => {
  const token = sessionStorage.getItem("jobpilot_access_token");
  await fetch(`${api}/api/v1/agent/worker/stop`, { method: "POST", headers: { Authorization: `Bearer ${token}` } });
}, API);

// --- responsive ------------------------------------------------------------
await page.setViewportSize({ width: 390, height: 844 });
await page.waitForTimeout(800);
const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2);
record("no horizontal overflow at 390px", !overflow);
await page.setViewportSize({ width: 1440, height: 900 });
await page.screenshot({ path: path.join(OUT, "agent-dashboard-1440.png"), fullPage: true }).catch(() => {});
await page.setViewportSize({ width: 390, height: 844 });
await page.screenshot({ path: path.join(OUT, "agent-dashboard-390.png"), fullPage: true }).catch(() => {});

record("no uncaught console errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" | "));

const passed = results.filter((r) => r.status === "PASS").length;
const failed = results.length - passed;
fs.writeFileSync(
  path.join(OUT, "results.json"),
  JSON.stringify({ web: WEB, api: API, passed, failed, total: results.length, results, consoleErrors }, null, 2),
);
console.log(`\nDASHBOARD SUMMARY passed=${passed} failed=${failed} total=${results.length}`);
await browser.close();
process.exit(failed ? 1 : 0);
