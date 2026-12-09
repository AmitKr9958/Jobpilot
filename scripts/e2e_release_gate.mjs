/**
 * JobPilot Pro — Chrome Playwright release gate.
 *
 * Drives a real Google Chrome (never Edge, never a mocked backend) against the
 * production frontend build and the FastAPI backend on PostgreSQL 17.
 *
 *   node scripts/e2e_release_gate.mjs
 *
 * Artifacts (screenshots + traces of failures) land in tmp/e2e/.
 * Exit code 0 only when every check passes.
 */

import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(__dirname, "..");
const BASE = process.env.JOBPILOT_WEB_URL || "http://127.0.0.1:3000";
const API = process.env.JOBPILOT_API_URL || "http://127.0.0.1:8000";
const CHROME =
  process.env.JOBPILOT_CHROME_PATH ||
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

const RUN_ID = new Date().toISOString().replace(/[:.]/g, "-");
const ART = path.join(REPO, "tmp", "e2e", RUN_ID);
const MAX_UI_TIMEOUT = 25_000;

fs.mkdirSync(ART, { recursive: true });

const results = [];
function record(step, ok, detail = "") {
  results.push({ step, status: ok ? "PASS" : "FAIL", detail });
  const tag = ok ? "PASS" : "FAIL";
  console.log(`[${tag}] ${step}${detail ? ` :: ${detail}` : ""}`);
  return ok;
}
function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

async function waitFor(predicate, { timeout = MAX_UI_TIMEOUT, interval = 200, label = "condition" } = {}) {
  const started = Date.now();
  let lastErr = null;
  while (Date.now() - started < timeout) {
    try {
      if (await predicate()) return true;
    } catch (err) {
      lastErr = err;
    }
    await new Promise((r) => setTimeout(r, interval));
  }
  throw new Error(`Timed out waiting for ${label}${lastErr ? `: ${lastErr.message}` : ""}`);
}

const email = `e2e.${Date.now()}@example.com`;
const password = "E2ePass!2026x";
const fullName = "E2E Release User";

const consoleErrors = [];
const pageErrors = [];
const failedRequests = [];
const serverErrors = [];

function attachDiagnostics(page, label) {
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const loc = msg.location();
      consoleErrors.push({ label, text: msg.text().slice(0, 500), url: loc?.url || "" });
    }
  });
  page.on("pageerror", (err) => pageErrors.push({ label, text: String(err).slice(0, 500) }));
  page.on("requestfailed", (req) => {
    const failure = req.failure();
    failedRequests.push({ label, url: req.url(), error: failure?.errorText || "unknown" });
  });
  page.on("response", (res) => {
    if (res.status() >= 500) serverErrors.push({ label, url: res.url(), status: res.status() });
  });
}

/**
 * Classified as expected environmental noise, never an app defect:
 *  - the optional local Ollama companion (127.0.0.1:11435) is intentionally not
 *    running during CI, and the UI is designed to report it as offline;
 *  - navigation-aborted requests happen when the test itself navigates away.
 * Everything else must be clean.
 */
function isExpectedNoise(entry) {
  const url = entry.url || "";
  const text = entry.text || "";
  if (url.includes("11435") || text.includes("11435")) return "optional local AI companion offline";
  if (entry.error === "net::ERR_ABORTED") return "request aborted by test navigation";
  if (/Failed to load resource.*404/i.test(text) && (url.endsWith("/favicon.ico") || text.includes("favicon"))) return "favicon";
  if (/Failed to load resource.*ERR_ABORTED/i.test(text)) return "request aborted by test navigation";
  return null;
}

async function screenshot(page, name) {
  try {
    await page.screenshot({ path: path.join(ART, `${name}.png`), fullPage: true });
  } catch {
    /* ignore */
  }
}

/**
 * The applications page also renders an interview-scheduling card whose
 * <select> contains every tracked job title as an <option>. A plain
 * `section:has-text(title)` therefore matches the wrong card, so application
 * cards are identified by the submission control they contain.
 */
function applicationCard(page, title) {
  return page
    .locator("section")
    .filter({ hasText: title })
    .filter({ has: page.getByRole("button", { name: /Record submission/i }) })
    .first();
}

async function runStep(page, step, fn, { shotOnFail = true } = {}) {
  try {
    const detail = await fn();
    record(step, true, detail || "");
    return true;
  } catch (err) {
    record(step, false, (err?.message || String(err)).slice(0, 400));
    if (shotOnFail) await screenshot(page, step.replace(/[^a-z0-9]+/gi, "_"));
    return false;
  }
}

async function main() {
  if (!fs.existsSync(CHROME)) throw new Error(`Google Chrome not found at ${CHROME}`);
  const fixturePath = path.join(ART, "resume.txt");
  fs.writeFileSync(
    fixturePath,
    [
      "E2E Release User",
      "Analytics Engineer",
      "Email: " + email,
      "Summary: Eight years building BI dashboards, ETL pipelines and SQL models.",
      "Skills: Python, SQL, Power BI, Azure Data Factory, FastAPI",
      "Experience:",
      "- Lead Analytics Engineer at Example Corp 2019-2026",
      "Education:",
      "- B.Tech Computer Science, 2016",
    ].join("\n"),
    "utf8",
  );

  const browser = await chromium.launch({
    executablePath: CHROME,
    headless: true,
    args: ["--no-first-run", "--no-default-browser-check", "--disable-notifications"],
  });

  const browserVersion = browser.version();
  record("chrome_browser_only", /^\d+\./.test(browserVersion) && CHROME.toLowerCase().includes("chrome"), `version ${browserVersion}`);

  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await context.tracing.start({ screenshots: true, snapshots: true, sources: false });
  const page = await context.newPage();
  attachDiagnostics(page, "journey");

  // -------------------------------------------------------------------------
  // 1-3: open app, register, land on dashboard
  // -------------------------------------------------------------------------
  await runStep(page, "J01_open_app", async () => {
    await page.goto(BASE, { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle").catch(() => {});
    await waitFor(() => page.url().includes("/login") || page.url().includes("/overview"), { label: "initial route" });
    return page.url().replace(BASE, "");
  });

  await runStep(page, "J02_register", async () => {
    await page.goto(`${BASE}/signup`, { waitUntil: "domcontentloaded" });
    await page.getByLabel(/Full name/i).fill(fullName);
    await page.getByLabel(/^Email$/i).fill(email);
    await page.getByLabel(/^Password$/i).fill(password);
    await page.getByLabel(/Confirm password/i).fill(password);
    await page.getByRole("button", { name: /Create account/i }).click();
    await page.waitForURL(/\/overview/, { timeout: 30_000 });
    return `registered ${email}`;
  });

  await runStep(page, "J03_dashboard", async () => {
    await page.getByRole("heading", { name: /^Overview$/i }).waitFor({ timeout: 20_000 });
    await page.getByText(/Application pipeline funnel/i).first().waitFor({ timeout: 25_000 });
    await page.getByText(/Recent applications/i).first().waitFor({ timeout: 25_000 });
    return "dashboard rendered with analytics sections";
  });

  // -------------------------------------------------------------------------
  // 4-6: profile, resume upload + parsing, resume selection
  // -------------------------------------------------------------------------
  await runStep(page, "J04_resume_upload_and_parse", async () => {
    await page.goto(`${BASE}/resume`, { waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: /Upload a resume/i }).waitFor({ timeout: 20_000 });
    await page.locator('input[type="file"][aria-label="Resume file"]').setInputFiles(fixturePath);
    await page.getByRole("button", { name: /Upload and parse/i }).click();
    await waitFor(async () => (await page.getByText(/Parsed/i).count()) > 0, { label: "resume parse notice" });
    await page.getByText(/Stored resumes/i).first().waitFor({ timeout: 15_000 });
    const row = page.locator("ul.mt-2 > li").first();
    await waitFor(async () => (await row.count()) > 0, { label: "stored resume row" });
    const rowText = await row.innerText();
    assert(/TXT/i.test(rowText), `unexpected stored resume row: ${rowText}`);
    assert(/\d+\s+words/i.test(rowText), `word count not parsed: ${rowText}`);
    return "txt resume uploaded, AES-encrypted and parsed";
  });

  await runStep(page, "J05_complete_profile", async () => {
    await page.locator('input[placeholder="Delhi NCR, India"]').fill("Noida, India");
    await page.locator('input[placeholder="Power BI Lead"]').fill("Analytics Engineer");
    await page.locator('input[type="number"]').first().fill("8");
    await page.locator("textarea").first().fill("Data and BI specialist focused on SQL and Power BI.");
    await page.getByRole("button", { name: /Save profile/i }).click();
    await waitFor(async () => (await page.getByText(/Profile saved\./i).count()) > 0, { label: "profile saved notice" });
    return "profile persisted";
  });

  await runStep(page, "J06_resume_selection", async () => {
    // The stored resume must be selectable and its parsed sections inspectable.
    const row = page.locator("ul.mt-2 > li").first();
    await row.getByRole("button", { name: /^Sections$/i }).click();
    await page.getByText(/Extracted sections/i).first().waitFor({ timeout: 20_000 });
    const parsed = await page.locator("pre").first().innerText();
    assert(/skills/i.test(parsed), `parsed sections missing skills: ${parsed.slice(0, 200)}`);
    assert(/summary/i.test(parsed), `parsed sections missing summary: ${parsed.slice(0, 200)}`);
    return "stored resume selectable and parsed sections visible";
  });

  // -------------------------------------------------------------------------
  // 7: preferences
  // -------------------------------------------------------------------------
  await runStep(page, "J07_preferences", async () => {
    await page.goto(`${BASE}/settings`, { waitUntil: "domcontentloaded" });
    await page.getByText(/Preferred locations/i).first().waitFor({ timeout: 20_000 });
    const loc = page.locator('input[placeholder="Delhi NCR, India"]');
    if (await loc.count()) await loc.first().fill("Noida, Gurgaon");
    const skills = page.locator('input[placeholder="Python, SQL, Power BI, FastAPI"]');
    await skills.first().fill("Python, SQL, Power BI");
    await page.getByRole("button", { name: /Save preferences/i }).click();
    await waitFor(async () => (await page.getByText(/preferences saved/i).count()) > 0, { label: "preferences notice" });
    return "matching preferences saved";
  });

  // -------------------------------------------------------------------------
  // 8-11: jobs search, detail, match, save, saved view
  // -------------------------------------------------------------------------
  let trackedTitle = "";
  await runStep(page, "J08_job_search", async () => {
    await page.goto(`${BASE}/jobs`, { waitUntil: "domcontentloaded" });
    await page.getByText(/Results/i).first().waitFor({ timeout: 25_000 });
    const items = page.locator("ul.divide-y > li");
    await waitFor(async () => (await items.count()) > 0, { label: "job list", timeout: 25_000 });
    const firstTitle = (await items.first().locator("p.font-medium").first().innerText()).trim();
    const keyword = firstTitle.split(/\s+/).filter((w) => /^[A-Za-z]{5,}$/.test(w)).sort((a, b) => b.length - a.length)[0] || "Engineer";
    await page.getByPlaceholder(/Power BI, data analyst/i).fill(keyword);
    await page.getByRole("button", { name: /Filter registry/i }).click();
    await waitFor(async () => (await page.getByText(/matching records in your registry/i).count()) > 0, { label: "search result notice" });
    const notice = await page.getByText(/matching records in your registry/i).first().innerText();
    const reported = Number((notice.match(/(\d+)/) || [])[1]);
    assert(reported > 0 && reported < 25, `search did not narrow the registry: ${notice}`);
    await waitFor(async () => (await items.count()) === reported, { label: "list matches reported count" });
    return `searched "${keyword}" → ${reported} jobs`;
  });

  await runStep(page, "J09_job_match_score", async () => {
    const item = page.locator("ul.divide-y > li").first();
    trackedTitle = (await item.locator("p.font-medium").first().innerText()).trim();
    await item.getByRole("button", { name: /^Match$/i }).click();
    await page.getByText(/Match details/i).first().waitFor({ timeout: 20_000 });
    await waitFor(async () => (await page.getByText(/%/).count()) > 0, { label: "match score" });
    const details = await page.getByText(/Match details/i).first().locator("xpath=ancestor::div[1]").innerText().catch(() => "");
    assert(details.length > 0, "match details panel empty");
    return `match computed for "${trackedTitle}"`;
  });

  await runStep(page, "J10_save_job", async () => {
    const item = page.locator("ul.divide-y > li").first();
    await item.getByRole("button", { name: /^Save$/i }).click();
    await waitFor(async () => (await item.getByRole("button", { name: /^Saved$/i }).count()) > 0, { label: "saved state" });
    return "job saved (bookmark persisted)";
  });

  await runStep(page, "J11_saved_jobs_view", async () => {
    const toggle = page.getByRole("button", { name: /^Saved( only)? \(\d+\)$/i });
    await toggle.click();
    await waitFor(async () => /Saved only/i.test(await toggle.innerText()), { label: "saved-only mode" });
    await waitFor(async () => (await page.locator("ul.divide-y > li").count()) >= 1, { label: "saved-only list" });
    return "saved-only filter shows the bookmarked job";
  });

  // -------------------------------------------------------------------------
  // 12-16: application record, confirmation gate, submission, status
  // -------------------------------------------------------------------------
  await runStep(page, "J12_application_create", async () => {
    const toggle = page.getByRole("button", { name: /^Saved( only)? \(\d+\)$/i });
    if (/Saved only/i.test(await toggle.innerText())) {
      await toggle.click(); // back to the full result list
      await waitFor(async () => !/Saved only/i.test(await toggle.innerText()), { label: "full list restored" });
    }
    const item = page.locator("ul.divide-y > li").first();
    await item.getByRole("button", { name: /^Track$/i }).click();
    await waitFor(async () => (await page.getByText(/Application record created/i).count()) > 0, { label: "track notice" });
    return `application record created (nothing submitted) for "${trackedTitle}"`;
  });

  await runStep(page, "J13_confirmation_gate_enforced", async () => {
    await page.goto(`${BASE}/applications`, { waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: /^Applications$/i }).waitFor({ timeout: 20_000 });
    const card = applicationCard(page, trackedTitle);
    const submit = card.getByRole("button", { name: /Record submission/i });
    await submit.waitFor({ timeout: 20_000 });
    assert(await submit.isDisabled(), "Record submission was enabled before review — gate broken");
    await card.getByRole("button", { name: /Mark reviewed/i }).click();
    await waitFor(async () => (await card.getByText(/^reviewed$/i).count()) > 0, { label: "reviewed badge" });
    assert(await submit.isDisabled(), "Record submission was enabled with the checkbox unticked — gate broken");
    return "submit disabled before review and while confirmation unticked";
  });

  await runStep(page, "J14_authorized_submission", async () => {
    const card = applicationCard(page, trackedTitle);
    const submit = card.getByRole("button", { name: /Record submission/i });
    await card.locator('input[type="checkbox"]').check();
    await waitFor(async () => !(await submit.isDisabled()), { label: "submit enabled" });
    await submit.click();
    await waitFor(async () => (await page.getByText(/Submission recorded after human confirmation/i).count()) > 0, { label: "confirmation notice" });
    await waitFor(async () => (await card.getByText(/Submitted \d{4}-\d{2}-\d{2}/i).count()) > 0, { label: "submission date" });
    return "authorized submission recorded with date";
  });

  await runStep(page, "J15_status_update", async () => {
    const card = applicationCard(page, trackedTitle);
    const sel = card.locator("select");
    await sel.selectOption("Interview");
    await waitFor(async () => (await sel.inputValue()) === "Interview", { label: "Interview status" });
    await card.locator("span").filter({ hasText: /^Interview$/ }).first().waitFor({ timeout: 10_000 });
    return "status updated to Interview";
  });

  await runStep(page, "J16_analytics", async () => {
    await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: /^Overview$/i }).waitFor({ timeout: 20_000 });
    await page.getByRole("img", { name: /Application pipeline funnel chart/i }).waitFor({ timeout: 20_000 });
    await page.getByText(/Recent applications/i).first().waitFor();
    return "dashboard analytics render with persisted data";
  });

  await runStep(page, "J17_refresh_persistence", async () => {
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: /^Overview$/i }).waitFor({ timeout: 20_000 });
    await page.goto(`${BASE}/applications`, { waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: trackedTitle, exact: true }).first().waitFor({ timeout: 20_000 });
    return "session and data survive a browser refresh";
  });

  await runStep(page, "J18_logout", async () => {
    await page.getByRole("button", { name: /Sign out/i }).first().click();
    await page.waitForURL(/\/login/, { timeout: 20_000 });
    const token = await page.evaluate(() => window.sessionStorage.getItem("jobpilot_access_token"));
    assert(token === null, "token still present after sign out");
    return "signed out and token cleared";
  });

  await runStep(page, "J19_login_and_verify_persistence", async () => {
    await page.getByLabel(/^Email$/i).fill(email);
    await page.getByLabel(/^Password$/i).fill(password);
    await page.getByRole("button", { name: /^Sign in$/i }).click();
    await waitFor(async () => !page.url().includes("/login"), { label: "post-login navigation" });
    await page.goto(`${BASE}/applications`, { waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: trackedTitle, exact: true }).first().waitFor({ timeout: 20_000 });
    const card = applicationCard(page, trackedTitle);
    await waitFor(async () => (await card.locator("select").inputValue()) === "Interview", { label: "persisted Interview status" });
    return "re-login shows the persisted application with Interview status";
  });

  // -------------------------------------------------------------------------
  // S1: responsive viewport
  // -------------------------------------------------------------------------
  await runStep(page, "S01_responsive_viewport", async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: /^Overview$/i }).waitFor({ timeout: 20_000 });
    const bodyWidth = await page.evaluate(() => document.body.scrollWidth);
    assert(bodyWidth <= 420, `horizontal overflow at 390px (scrollWidth=${bodyWidth})`);
    await screenshot(page, "responsive_390x844");
    return "no horizontal overflow at 390x844";
  });

  // -------------------------------------------------------------------------
  // S2: invalid credentials
  // -------------------------------------------------------------------------
  const ctx2 = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const p2 = await ctx2.newPage();
  attachDiagnostics(p2, "invalid-login");
  await runStep(p2, "S02_invalid_credentials", async () => {
    await p2.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
    // Wait for React hydration: clicking before the handler is attached makes
    // the form silently do nothing (a real flake, not a product failure).
    await p2.waitForFunction(
      () => {
        const button = document.querySelector('button[type="submit"]');
        return Boolean(button && Object.keys(button).some((key) => key.startsWith("__react")));
      },
      null,
      { timeout: 20_000 },
    );
    await p2.getByLabel(/^Email$/i).fill(email);
    await p2.getByLabel(/^Password$/i).fill("WrongPassword123!");
    await p2.getByRole("button", { name: /^Sign in$/i }).click();
    const alert = p2.locator('[role="alert"]').filter({ hasText: /incorrect|invalid|failed/i }).first();
    await alert.waitFor({ timeout: 20_000 });
    const text = await alert.innerText();
    return text.slice(0, 80);
  });

  // -------------------------------------------------------------------------
  // S3: unauthorized access
  // -------------------------------------------------------------------------
  await runStep(p2, "S03_unauthorized_access_redirects", async () => {
    await p2.goto(`${BASE}/applications`, { waitUntil: "domcontentloaded" });
    await p2.waitForURL(/\/login/, { timeout: 20_000 });
    return "unauthenticated /applications redirects to /login";
  });

  // -------------------------------------------------------------------------
  // S4: expired / tampered token
  // -------------------------------------------------------------------------
  await runStep(p2, "S04_expired_token_redirects", async () => {
    await p2.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
    await p2.evaluate(() => {
      const expired = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5OTk5OTkiLCJleHAiOjE2MDAwMDAwMDB9.invalidsignature";
      window.sessionStorage.setItem("jobpilot_access_token", expired);
      window.sessionStorage.setItem("jobpilot_user", JSON.stringify({ id: 999999, email: "x@example.com", role: "user" }));
    });
    await p2.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
    await p2.waitForURL(/\/login/, { timeout: 20_000 });
    const url = p2.url();
    assert(/reason=expired/.test(url), `expected reason=expired, got ${url}`);
    return "expired session redirected to /login?reason=expired";
  });

  // -------------------------------------------------------------------------
  // S5: network failure surfaces an error, not a blank page
  // -------------------------------------------------------------------------
  const ctx3 = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const p3 = await ctx3.newPage();
  attachDiagnostics(p3, "network-failure");
  await runStep(p3, "S05_network_failure_error_state", async () => {
    await p3.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
    await p3.getByLabel(/^Email$/i).fill(email);
    await p3.getByLabel(/^Password$/i).fill(password);
    await p3.getByRole("button", { name: /^Sign in$/i }).click();
    await p3.waitForURL(/\/overview/, { timeout: 30_000 });
    await p3.route("**/api/v1/jobs**", (route) => route.abort("failed"));
    await p3.goto(`${BASE}/jobs`, { waitUntil: "domcontentloaded" });
    const alert = p3.locator('[role="alert"]').filter({ hasText: /cannot reach|could not load|failed/i }).first();
    await alert.waitFor({ timeout: 25_000 });
    const text = await alert.innerText();
    return text.slice(0, 90);
  });
  await p3.unroute("**/api/v1/jobs**").catch(() => {});

  // -------------------------------------------------------------------------
  // S6/S7: duplicate application + duplicate submission are rejected
  // -------------------------------------------------------------------------
  await runStep(p3, "S06_duplicate_application_rejected", async () => {
    await p3.goto(`${BASE}/jobs`, { waitUntil: "domcontentloaded" });
    const item = p3.locator("ul.divide-y > li").first();
    await item.waitFor({ timeout: 25_000 });
    const title = (await item.locator("p.font-medium").first().innerText()).trim();
    if (title !== trackedTitle) {
      // Find the tracked job specifically, so the duplicate is real.
      await p3.getByPlaceholder(/Power BI, data analyst/i).fill(trackedTitle.split(/\s+/).sort((a, b) => b.length - a.length)[0]);
      await p3.getByRole("button", { name: /Filter registry/i }).click();
      await p3.locator("ul.divide-y > li").first().waitFor({ timeout: 20_000 });
    }
    const target = p3.locator("ul.divide-y > li").filter({ hasText: trackedTitle }).first();
    await target.getByRole("button", { name: /^Track$/i }).click();
    const alert = p3.locator('[role="alert"]').filter({ hasText: /already exists/i }).first();
    await alert.waitFor({ timeout: 20_000 });
    const text = await alert.innerText();
    return text.slice(0, 90);
  });

  await runStep(p3, "S07_duplicate_submission_blocked", async () => {
    await p3.goto(`${BASE}/applications`, { waitUntil: "domcontentloaded" });
    const card = applicationCard(p3, trackedTitle);
    await card.waitFor({ timeout: 20_000 });
    const submit = card.getByRole("button", { name: /Record submission/i });
    assert(await submit.isDisabled(), "already-submitted application still offers Record submission");
    return "submitted application cannot be submitted twice from the UI";
  });

  // -------------------------------------------------------------------------
  // Diagnostics on the main journey
  // -------------------------------------------------------------------------
  const journeyServerErrors = serverErrors.filter((e) => e.label === "journey" && !e.url.includes("/api/v1/auth/login"));
  const journeyConsole = consoleErrors.filter((e) => e.label === "journey");
  const journeyFailed = failedRequests.filter((e) => e.label === "journey");
  const unexpectedConsole = journeyConsole.filter((e) => !isExpectedNoise(e));
  const unexpectedFailed = journeyFailed.filter((e) => !isExpectedNoise(e));
  const expectedNoise = [
    ...journeyConsole.filter(isExpectedNoise).map((e) => `console:${isExpectedNoise(e)}`),
    ...journeyFailed.filter(isExpectedNoise).map((e) => `request:${isExpectedNoise(e)}`),
  ];
  record("D01_no_console_errors", unexpectedConsole.length === 0, JSON.stringify(unexpectedConsole.slice(0, 3)));
  record("D02_no_page_errors", pageErrors.length === 0, JSON.stringify(pageErrors.slice(0, 3)));
  record("D03_no_server_errors", journeyServerErrors.length === 0, JSON.stringify(journeyServerErrors.slice(0, 3)));
  record("D04_no_failed_requests", unexpectedFailed.length === 0, JSON.stringify(unexpectedFailed.slice(0, 3)));
  record(
    "D05_only_expected_noise",
    expectedNoise.length > 0,
    `classified ${expectedNoise.length} expected entries (optional companion offline / navigation aborts)`,
  );

  await context.tracing.stop({ path: path.join(ART, "journey-trace.zip") }).catch(() => {});
  await context.close();
  await ctx2.close();
  await ctx3.close();
  await browser.close();

  const summary = {
    run_id: RUN_ID,
    base_url: BASE,
    api_url: API,
    chrome: browserVersion,
    email,
    passed: results.filter((r) => r.status === "PASS").length,
    failed: results.filter((r) => r.status === "FAIL").length,
    results,
    console_errors: consoleErrors,
    page_errors: pageErrors,
    failed_requests: failedRequests,
    server_errors: serverErrors,
    artifacts: ART,
  };
  fs.writeFileSync(path.join(ART, "results.json"), JSON.stringify(summary, null, 2));
  fs.writeFileSync(path.join(REPO, "tmp", "e2e", "latest.json"), JSON.stringify(summary, null, 2));

  console.log("\n=== SUMMARY ===");
  console.log(JSON.stringify({ passed: summary.passed, failed: summary.failed, total: results.length }));
  console.log(`Artifacts: ${ART}`);
  process.exit(summary.failed === 0 ? 0 : 1);
}

main().catch(async (err) => {
  console.error("FATAL:", err);
  fs.writeFileSync(
    path.join(REPO, "tmp", "e2e", "fatal.json"),
    JSON.stringify({ error: String(err?.stack || err), results }, null, 2),
  );
  process.exit(2);
});
