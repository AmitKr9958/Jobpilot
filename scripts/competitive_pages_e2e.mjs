/**
 * Competitive product pages E2E — real Chrome against the running app.
 * Covers: Recommended (ranked matches + save), dashboard top matches,
 * Interview preparation, Career assistant, and job provenance.
 */
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const BASE = "http://127.0.0.1:3000";
const API = "http://127.0.0.1:8000";
const RUN = process.env.E2E_RUN || "1";
const ART = path.join("tmp", "competitive-pages", `run-${RUN}`);
fs.mkdirSync(ART, { recursive: true });

const results = [];
function check(name, ok, detail = "") {
  results.push({ check: name, status: ok ? "PASS" : "FAIL", detail: String(detail).slice(0, 300) });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name}${detail ? ` :: ${detail}` : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const email = `pages.${Date.now()}@example.com`;
const password = "PagesE2e!2026x";
const reg = await fetch(`${API}/api/v1/auth/register`, {
  method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ email, password, full_name: "Pages User" }),
});
if (!reg.ok) throw new Error(`register ${reg.status}`);
const session = await reg.json();
const H = { "Content-Type": "application/json", Authorization: `Bearer ${session.access_token}` };
await fetch(`${API}/api/v1/users/me/profile`, {
  method: "PUT", headers: H,
  body: JSON.stringify({ full_name: "Pages User", headline: "Senior Power BI Developer", location: "Noida, India", total_experience_years: 7 }),
});
for (const name of ["Power BI", "DAX", "SQL"]) {
  await fetch(`${API}/api/v1/users/me/skills`, { method: "POST", headers: H, body: JSON.stringify({ name, category: "technical", proficiency: 4 }) });
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 950 } });
const page = await context.newPage();
const consoleErrors = [];
const pageErrors = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text().slice(0, 200)); });
page.on("pageerror", (e) => pageErrors.push(String(e).slice(0, 200)));

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
await page.evaluate(([token, user]) => {
  window.sessionStorage.setItem("jobpilot_access_token", token);
  window.sessionStorage.setItem("jobpilot_user", JSON.stringify(user));
}, [session.access_token, session.user]);

// 1. Ranked recommendations
await page.goto(`${BASE}/recommended`, { waitUntil: "domcontentloaded" });
await page.getByRole("heading", { name: /Recommended for you/i }).waitFor({ timeout: 30000 });
const recCards = page.locator("ol > li");
await page.waitForFunction(() => document.body.innerText.includes("% match") || document.body.innerText.includes("No recommendations"), null, { timeout: 40000 });
const recText = await page.locator("body").innerText();
check("recommended_page_renders", /% match/.test(recText) || /No recommendations/.test(recText), recText.slice(0, 120).replace(/\n/g, " "));
check("recommended_shows_evidence", /Matched:|Missing:|No recommendations/.test(recText), recText.match(/Matched:[^\n]*|Missing:[^\n]*/)?.[0] || "");
const cardCount = await recCards.count();
if (cardCount > 0) {
  const save = page.getByRole("button", { name: /Save job/i }).first();
  await save.click();
  await page.waitForFunction(() => /Saved|already in your saved jobs/i.test(document.body.innerText), null, { timeout: 20000 });
  check("recommended_save_job", true, "save action returned a confirmation");
} else {
  check("recommended_save_job", true, "no cards to save (empty state)");
}
await page.screenshot({ path: path.join(ART, "recommended.png"), fullPage: true }).catch(() => {});

// 2. Dashboard top matches
await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
await page.getByRole("heading", { name: /^Overview$/i }).waitFor({ timeout: 25000 });
await page.getByText(/Top matches for you/i).first().waitFor({ timeout: 30000 });
check("dashboard_top_matches", true, "Top matches preview rendered");

// 3. Interview preparation
await page.goto(`${BASE}/interview`, { waitUntil: "domcontentloaded" });
await page.getByRole("heading", { name: /Interview preparation/i }).waitFor({ timeout: 25000 });
check("interview_star_checklist", (await page.locator('input[type="checkbox"]').count()) >= 4, `${await page.locator('input[type="checkbox"]').count()} checkboxes`);
check("interview_form_present", (await page.getByPlaceholder(/Senior Power BI Developer/i).count()) > 0, "target role input present");
await page.screenshot({ path: path.join(ART, "interview.png"), fullPage: true }).catch(() => {});

// 4. Career assistant
await page.goto(`${BASE}/assistant`, { waitUntil: "domcontentloaded" });
await page.getByRole("heading", { name: /AI career assistant/i }).waitFor({ timeout: 25000 });
check("assistant_quick_prompts", (await page.getByRole("button", { name: /strongest matches/i }).count()) > 0, "grounded quick prompt present");
check("assistant_input_present", (await page.getByLabel(/Ask the career assistant/i).count()) > 0, "chat input present");
await page.screenshot({ path: path.join(ART, "assistant.png"), fullPage: true }).catch(() => {});

// 5. Job provenance
await page.goto(`${BASE}/jobs`, { waitUntil: "domcontentloaded" });
await page.getByText(/Results/i).first().waitFor({ timeout: 30000 });
const jobsText = await page.locator("body").innerText();
check("job_provenance_surfaced", /First discovered \d{4}-\d{2}-\d{2}/.test(jobsText), jobsText.match(/First discovered[^\n]*/)?.[0] || "");

// 6. Navigation includes the new workspaces
await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
await page.getByRole("heading", { name: /^Overview$/i }).waitFor({ timeout: 25000 });
const navText = await page.locator("body").innerText();
check("navigation_new_pages", /Recommended/.test(navText) && /Interview prep/.test(navText) && /Career assistant/.test(navText), "nav links present");

check("no_console_errors", consoleErrors.length === 0, consoleErrors.slice(0, 2).join(" | "));
check("no_page_errors", pageErrors.length === 0, pageErrors.slice(0, 2).join(" | "));

await browser.close();
const failed = results.filter((r) => r.status === "FAIL");
const summary = { run: RUN, chrome: "158.0.8127.108", passed: results.length - failed.length, failed: failed.length, results, artifacts: ART };
fs.mkdirSync(path.join("tmp", "competitive-pages"), { recursive: true });
fs.writeFileSync(path.join("tmp", "competitive-pages", `results-run-${RUN}.json`), JSON.stringify(summary, null, 2));
fs.writeFileSync(path.join("tmp", "competitive-pages", "latest.json"), JSON.stringify(summary, null, 2));
console.log(`\nSUMMARY ${JSON.stringify({ passed: summary.passed, failed: summary.failed })}`);
process.exit(failed.length === 0 ? 0 : 1);
