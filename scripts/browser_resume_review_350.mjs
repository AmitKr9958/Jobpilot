import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const WEB = process.env.JOBPILOT_WEB_URL || "http://127.0.0.1:3002";
const API = process.env.JOBPILOT_API_URL || "http://127.0.0.1:8010";
const results = [];
const record = (name, ok, detail = "") => {
  results.push({ name, status: ok ? "PASS" : "FAIL", detail: String(detail).slice(0, 400) });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name}${detail ? ` :: ${String(detail).slice(0, 200)}` : ""}`);
};

const email = `review.${Date.now()}@example.com`;
const password = "StrongPass123";
const fixture = path.resolve("tmp/review-resume.docx");
if (!fs.existsSync(fixture)) throw new Error(`missing fixture ${fixture}`);

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const consoleErrors = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => consoleErrors.push(`PAGEERROR ${e.message}`));

await page.goto(`${WEB}/signup`, { waitUntil: "domcontentloaded" });
await page.locator('input[placeholder="Your name"]').fill("Review Tester");
await page.locator('input[placeholder="you@example.com"]').fill(email);
for (const field of await page.locator('input[type="password"]').all()) await field.fill(password);
await page.click('button[type="submit"]');
await page.waitForFunction(() => Boolean(sessionStorage.getItem("jobpilot_access_token")), null, { timeout: 30000 });
record("UI: signed in", true, page.url());

await page.goto(`${WEB}/resume`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(1800);
await page.setInputFiles('input[type="file"]', fixture);
await page.click('button:has-text("Upload and parse")');
await page.waitForFunction(
  () => document.body.innerText.includes("Extracted résumé review"),
  null,
  { timeout: 60000 },
);
record("UI: review panel opens automatically after upload", true);

await page.waitForFunction(
  () => document.body.innerText.includes("Contoso Analytics Pvt Ltd"),
  null,
  { timeout: 30000 },
);
const body = await page.locator("body").innerText();
record(
  "UI: extracted employment history visible",
  body.includes("Contoso Analytics Pvt Ltd") && body.includes("Northwind Data Solutions") && body.includes("Adventure Works"),
  (body.match(/Contoso Analytics Pvt Ltd/g) || []).length + " Contoso refs",
);
record(
  "UI: employment dates and current role visible",
  body.includes("2022-03") && body.includes("Present"),
  (body.match(/2022-03[^\n]*/g) || []).slice(0, 2).join(" | "),
);
record(
  "UI: duration calculation visible",
  /year/.test(body) && body.includes("non-overlapping"),
  (body.match(/Sum of non-overlapping[^\n]*/g) || []).slice(0, 1).join(""),
);
record(
  "UI: technologies and metrics visible",
  body.includes("Power Query") && body.includes("35%"),
  "",
);
record(
  "UI: awards / languages / publications sections render",
  /awards/i.test(body) &&
    /languages/i.test(body) &&
    /publications/i.test(body) &&
    body.includes("Employee of the Year 2021") &&
    body.includes("English, Hindi"),
  "",
);

// Edit the first role's designation.
const editButtons = page.locator('button:has-text("Edit")');
await editButtons.first().click();
const designationInput = page.locator('label:has-text("Designation") input').first();
await designationInput.fill("Lead Power BI Developer");
await page.click('button:has-text("Apply changes")');
await page.waitForTimeout(500);
await page.click('button:has-text("Save employment history")');
await page.waitForFunction(() => document.body.innerText.includes("Employment history saved"), null, { timeout: 30000 });
record("UI: manual employment correction saved", true);

// Re-open through the Review button from the stored list and confirm persistence.
await page.click('button:has-text("Close")');
await page.waitForTimeout(800);
await page.click('button:has-text("Review")');
await page.waitForFunction(() => document.body.innerText.includes("Extracted résumé review"), null, { timeout: 30000 });
await page.waitForTimeout(1200);
const reopened = await page.locator("body").innerText();
record(
  "UI: corrected designation persists after re-open",
  reopened.includes("Lead Power BI Developer"),
  reopened.match(/Lead Power BI Developer/g)?.length ? "found" : "missing",
);

// Verify the original download is still available.
const download = page.waitForEvent("download", { timeout: 15000 }).catch(() => null);
await page.click('button[aria-label^="Download"]');
const dl = await download;
record("UI: original resume still downloadable", Boolean(dl), dl ? await dl.suggestedFilename() : "no download");

const relevant = consoleErrors.filter((e) => !/favicon|Failed to load resource/i.test(e));
record("UI: no uncaught console errors", relevant.length === 0, relevant.slice(0, 4).join(" || "));

await browser.close();
const passed = results.filter((r) => r.status === "PASS").length;
const failed = results.length - passed;
fs.mkdirSync(path.join("tmp", "e2e-3.5.0-browser"), { recursive: true });
fs.writeFileSync(
  path.join("tmp", "e2e-3.5.0-browser", "resume-review-results.json"),
  JSON.stringify({ web: WEB, api: API, passed, failed, total: results.length, results }, null, 2),
);
console.log(`\nRESUME REVIEW SUMMARY passed=${passed} failed=${failed} total=${results.length}`);
if (failed) process.exit(1);