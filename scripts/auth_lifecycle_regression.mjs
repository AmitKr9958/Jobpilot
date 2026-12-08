/**
 * Authentication lifecycle regression suite (real Chrome, production build).
 *
 * Covers the deterministic expired-session contract end to end:
 *   expired token, invalid token, concurrent expired requests, refresh,
 *   navigation during expiration, explicit logout, successful re-login,
 *   session cleanup, and two independent tabs.
 *
 * Usage: node scripts/auth_lifecycle_regression.mjs
 * Exit 0 only when every case passes.
 */
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const CHROME = process.env.JOBPILOT_CHROME_PATH || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const BASE = process.env.JOBPILOT_WEB_URL || "http://127.0.0.1:3000";
const API = process.env.JOBPILOT_API_URL || "http://127.0.0.1:8000";
const OUT = path.join("tmp", "remediation");
fs.mkdirSync(OUT, { recursive: true });

const EXPIRED =
  "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5OTk5OTkiLCJleHAiOjE2MDAwMDAwMDB9.invalidsignature";
const FUTURE_WRONG_SIG =
  "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5OTk5OTkiLCJleHAiOjQxMDI0NDQ4MDB9.invalidsignature";

const email = `lifecycle.${Date.now()}@example.com`;
const password = "Lifecycle!2026x";

const reg = await fetch(`${API}/api/v1/auth/register`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ email, password, full_name: "Lifecycle Audit" }),
});
if (!reg.ok) throw new Error(`register failed ${reg.status}`);
const session = await reg.json();

const results = [];
function record(name, ok, detail = "") {
  results.push({ case: name, status: ok ? "PASS" : "FAIL", detail });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name}${detail ? ` :: ${detail}` : ""}`);
}
async function waitFor(pred, timeout = 15000, label = "condition") {
  const t0 = Date.now();
  while (Date.now() - t0 < timeout) {
    if (await pred()) return true;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`timeout: ${label}`);
}
const storage = (page) =>
  page.evaluate(() => ({
    token: window.sessionStorage.getItem("jobpilot_access_token"),
    user: window.sessionStorage.getItem("jobpilot_user"),
    expired: window.sessionStorage.getItem("jobpilot_session_expired"),
  }));

async function seedExpired(page) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.evaluate(
    ([t, u]) => {
      window.sessionStorage.setItem("jobpilot_access_token", t);
      window.sessionStorage.setItem("jobpilot_user", JSON.stringify(u));
    },
    [EXPIRED, { id: 999999, email: "ghost@example.com", role: "user" }],
  );
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const newCtx = () => browser.newContext({ viewport: { width: 1366, height: 900 } });

// 1. Expired token
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await seedExpired(page);
  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("reason=expired"), 20000, "reason=expired");
  const s = await storage(page);
  const notice = await page.locator('[role="status"]').filter({ hasText: /session expired/i }).count();
  record("expired_token", s.token === null && s.expired === "1" && notice > 0, `url=${page.url().replace(BASE, "")} tokenCleared=${s.token === null} notice=${notice}`);
  await ctx.close();
}

// 2. Invalid (structurally broken) token is treated as expired, never as a valid session
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.evaluate(() => {
    window.sessionStorage.setItem("jobpilot_access_token", "not-a-jwt");
    window.sessionStorage.setItem("jobpilot_user", JSON.stringify({ id: 1, email: "x@example.com", role: "user" }));
  });
  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("/login?reason=expired"), 20000, "invalid token redirect");
  const s = await storage(page);
  record("invalid_token", s.token === null, `url=${page.url().replace(BASE, "")}`);
  await ctx.close();
}

// 3. Well-formed but unverifiable token (future exp, bad signature) → rejected by the API and cleared
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.evaluate((t) => {
    window.sessionStorage.setItem("jobpilot_access_token", t);
    window.sessionStorage.setItem("jobpilot_user", JSON.stringify({ id: 1, email: "x@example.com", role: "user" }));
  }, FUTURE_WRONG_SIG);
  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("/login"), 20000, "bad-signature redirect");
  const s = await storage(page);
  record("unverifiable_token_rejected", s.token === null, `url=${page.url().replace(BASE, "")}`);
  await ctx.close();
}

// 4. Concurrent expired API requests cannot overwrite the reason
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await seedExpired(page);
  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("reason=expired"), 20000, "concurrent reason");
  await page.waitForTimeout(3000);
  const finalUrl = page.url();
  const s = await storage(page);
  record("concurrent_401s_keep_reason", finalUrl.includes("reason=expired") && s.expired === "1", `url=${finalUrl.replace(BASE, "")}`);
  await ctx.close();
}

// 5. Refresh on the expired login page does not loop and keeps the message
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await seedExpired(page);
  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("reason=expired"), 20000, "expired first");
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.reload({ waitUntil: "domcontentloaded" });
  const url = page.url();
  const notice = await page.locator('[role="status"]').filter({ hasText: /session expired/i }).count();
  record("login_refresh_no_loop", url.includes("/login") && notice > 0, `url=${url.replace(BASE, "")} notice=${notice}`);
  await ctx.close();
}

// 6. Navigating to a different protected page while expired
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await seedExpired(page);
  await page.goto(`${BASE}/jobs`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("reason=expired"), 20000, "jobs navigation reason");
  record("navigation_during_expiration", page.url().includes("reason=expired"), `url=${page.url().replace(BASE, "")}`);
  await ctx.close();
}

// 7. Explicit logout is distinguishable and clears every marker
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.getByLabel(/^Email$/i).fill(email);
  await page.getByLabel(/^Password$/i).fill(password);
  await page.getByRole("button", { name: /^Sign in$/i }).click();
  await waitFor(async () => !page.url().includes("/login"), 20000, "login");
  await page.getByRole("button", { name: /Sign out/i }).first().click();
  await waitFor(async () => page.url().includes("/login"), 20000, "logout");
  const s = await storage(page);
  const expiredNotice = await page.locator('[role="status"]').filter({ hasText: /session expired/i }).count();
  record("explicit_logout", s.token === null && s.user === null && s.expired === null && expiredNotice === 0 && !page.url().includes("reason=expired"), `url=${page.url().replace(BASE, "")} expiredMarker=${s.expired}`);
  await ctx.close();
}

// 8. Successful re-login clears the expiration state and survives a refresh
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await seedExpired(page);
  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("reason=expired"), 20000, "expired before login");
  await page.getByLabel(/^Email$/i).fill(email);
  await page.getByLabel(/^Password$/i).fill(password);
  await page.getByRole("button", { name: /^Sign in$/i }).click();
  await waitFor(async () => !page.url().includes("/login"), 20000, "re-login");
  await page.waitForTimeout(1000);
  const s = await storage(page);
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1500);
  const afterReload = page.url();
  record("relogin_clears_expiration", Boolean(s.token) && s.expired === null && !afterReload.includes("/login"), `url=${afterReload.replace(BASE, "")} marker=${s.expired}`);
  await ctx.close();
}

// 9. Session cleanup after expiry keeps only the marker, and no stale user survives
{
  const ctx = await newCtx();
  const page = await ctx.newPage();
  await seedExpired(page);
  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => page.url().includes("reason=expired"), 20000, "cleanup");
  const s = await storage(page);
  record("session_cleanup", s.token === null && s.user === null && s.expired === "1", `token=${s.token} user=${s.user} marker=${s.expired}`);
  await ctx.close();
}

// 10. Two independent tabs both expire (sessionStorage is per tab)
{
  const ctx = await newCtx();
  const a = await ctx.newPage();
  const b = await ctx.newPage();
  await seedExpired(a);
  await seedExpired(b);
  await a.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await b.goto(`${BASE}/jobs`, { waitUntil: "domcontentloaded" });
  await waitFor(async () => a.url().includes("reason=expired"), 20000, "tab A");
  await waitFor(async () => b.url().includes("reason=expired"), 20000, "tab B");
  record("multiple_tabs", a.url().includes("reason=expired") && b.url().includes("reason=expired"), `A=${a.url().replace(BASE, "")} B=${b.url().replace(BASE, "")}`);
  await ctx.close();
}

await browser.close();
const failed = results.filter((r) => r.status === "FAIL");
const summary = { generatedAt: new Date().toISOString(), passed: results.length - failed.length, failed: failed.length, results };
fs.writeFileSync(path.join(OUT, "auth_lifecycle.json"), JSON.stringify(summary, null, 2));
console.log(`\nSUMMARY ${JSON.stringify({ passed: summary.passed, failed: summary.failed })}`);
process.exit(failed.length === 0 ? 0 : 1);
