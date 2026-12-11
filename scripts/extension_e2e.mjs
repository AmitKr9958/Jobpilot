/**
 * JobPilot Pro â€” Chrome extension end-to-end verification.
 *
 * Loads the *real built extension* into Google Chrome (via CDP
 * Extensions.loadUnpacked), authenticates it against the local backend,
 * detects a local mock job posting, produces an explainable match, autofills a
 * local mock application form under the approval rules, proves that no submit
 * occurs, and verifies persistence across a browser restart.
 *
 * No real employer is contacted; no real application is submitted.
 */
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { spawn, execSync } from "node:child_process";

const REPO = path.resolve(process.cwd());
const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const API = process.env.JOBPILOT_API_URL || "http://127.0.0.1:8000";
const SITE = "http://127.0.0.1:8099";
const EXT_DIST = path.join(REPO, "apps", "extension", "dist");
const RUN = process.env.E2E_RUN || "1";
const PORT = Number(process.env.CDP_PORT || 9334);
const ART = path.join(REPO, "tmp", "extension-e2e", `artifacts-${RUN}`);
const PROFILE = path.join(REPO, "tmp", "extension-e2e", `profile-run-${RUN}`);
fs.mkdirSync(ART, { recursive: true });
fs.rmSync(PROFILE, { recursive: true, force: true });

const results = [];
function check(name, ok, detail = "") {
  results.push({ check: name, status: ok ? "PASS" : "FAIL", detail: String(detail).slice(0, 400) });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name}${detail ? ` :: ${detail}` : ""}`);
  return ok;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function launchChrome() {
  const child = spawn(CHROME, [
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${PROFILE}`,
    "--enable-unsafe-extension-debugging",
    "--no-first-run",
    "--no-default-browser-check",
    "--no-sandbox",
    "--headless=new",
    "about:blank",
  ], { detached: false, stdio: "ignore" });
  return child;
}

async function cdp(wsUrl, method, params = {}) {
  const ws = new WebSocket(wsUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  const id = 1;
  const result = await new Promise((resolve, reject) => {
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id === id) msg.error ? reject(new Error(JSON.stringify(msg.error))) : resolve(msg.result);
    };
    ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => reject(new Error(`timeout ${method}`)), 20000);
  });
  ws.close();
  return result;
}

async function waitForDevtools() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/version`);
      if (r.ok) return await r.json();
    } catch { /* not up */ }
    await sleep(250);
  }
  throw new Error("Chrome DevTools endpoint did not start");
}

async function killChrome(child) {
  try { execSync(`taskkill /PID ${child.pid} /T /F`, { stdio: "ignore" }); } catch { /* ignore */ }
  await sleep(1200);
}

async function boot(profile) {
  fs.mkdirSync(profile, { recursive: true });
  const child = launchChrome();
  const version = await waitForDevtools();
  const loaded = await cdp(version.webSocketDebuggerUrl, "Extensions.loadUnpacked", { path: EXT_DIST });
  const browser = await chromium.connectOverCDP(`http://127.0.0.1:${PORT}`);
  const context = browser.contexts()[0];
  return { child, browser, context, extensionId: loaded.id, chromeVersion: version.Browser };
}

function extSender(page) {
  return async (message) =>
    page.evaluate(
      (msg) => new Promise((resolve) => {
        chrome.runtime.sendMessage(msg, (response) => {
          const err = chrome.runtime.lastError;
          resolve(err ? { __error: err.message } : response);
        });
      }),
      message,
    );
}

async function main() {
  const stamp = Date.now();
  const email = `ext.e2e.${stamp}@example.com`;
  const password = "ExtE2e!2026x";
  const fullName = "Aarav Sharma";

  // â”€â”€ Test account + profile + resume + application (real backend) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const reg = await fetch(`${API}/api/v1/auth/register`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, full_name: fullName }),
  });
  if (!reg.ok) throw new Error(`register failed ${reg.status}`);
  const session = await reg.json();
  const token = session.access_token;
  const H = { "Content-Type": "application/json", Authorization: `Bearer ${token}` };

  await fetch(`${API}/api/v1/users/me/profile`, {
    method: "PUT", headers: H,
    body: JSON.stringify({
      full_name: fullName, email, phone: "+91 98765 43210", location: "Noida, India",
      linkedin_url: "https://www.linkedin.com/in/aarav-sharma-bi",
      portfolio_url: "https://aarav-portfolio.example.com",
      headline: "Senior Power BI Developer", total_experience_years: 7,
      bio_summary: "BI lead with 7 years in Power BI, DAX, SQL and Microsoft Fabric.",
    }),
  });
  // Structured profile entities used by the web app; the extension sync must
  // import these so both products match against identical facts.
  for (const name of ["Power BI", "DAX", "SQL", "Microsoft Fabric"]) {
    await fetch(`${API}/api/v1/users/me/skills`, {
      method: "POST", headers: H,
      body: JSON.stringify({ name, category: "technical", proficiency: 4, is_core: true }),
    });
  }
  await fetch(`${API}/api/v1/users/me/work-experience`, {
    method: "POST", headers: H,
    body: JSON.stringify({
      company: "Northwind Analytics", designation: "Senior Power BI Developer",
      location: "Noida, India", start_date: "2019-04-01", current: true,
      responsibilities: "Owned Power BI semantic models, DAX measures and SQL pipelines.",
      achievements: "Cut dashboard load time by 40%.",
    }),
  });
  await fetch(`${API}/api/v1/users/me/education`, {
    method: "POST", headers: H,
    body: JSON.stringify({ school: "Delhi Technological University", degree: "B.Tech", field_of_study: "Computer Science", end_date: "2016-06-01" }),
  });
  const resumeTxt = "Aarav Sharma\nSenior Power BI Developer\nSkills: Power BI, DAX, SQL, Microsoft Fabric, Azure Data Factory\n7 years experience\n";
  const fd = new FormData();
  fd.append("file", new Blob([resumeTxt], { type: "text/plain" }), "aarav_resume.txt");
  fd.append("title", "Aarav Sharma Resume");
  const up = await fetch(`${API}/api/v1/resumes/upload`, { method: "POST", headers: { Authorization: `Bearer ${token}` }, body: fd });
  check("backend_account_and_resume_ready", reg.status === 201 && up.status === 201, `register=${reg.status} resume=${up.status}`);

  const jobsRes = await fetch(`${API}/api/v1/jobs?page=1&page_size=5`, { headers: H });
  const jobsBody = await jobsRes.json();
  const backendJobId = jobsBody.items?.[0]?.id;
  let appId = null;
  if (backendJobId) {
    const appRes = await fetch(`${API}/api/v1/applications`, {
      method: "POST", headers: H,
      body: JSON.stringify({ job_id: backendJobId, status: "Review Required", reviewed: false }),
    });
    if (appRes.status === 201) appId = (await appRes.json()).id;
  }
  check("backend_application_record_created", Boolean(appId), `app_id=${appId}`);

  // â”€â”€ Boot Chrome + load the built extension â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  let env = await boot(PROFILE);
  check("extension_loaded", Boolean(env.extensionId), `id=${env.extensionId} chrome=${env.chromeVersion}`);

  const consoleErrors = [];
  const pageErrors = [];
  const watch = (page, label) => {
    page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(`${label}: ${m.text().slice(0, 200)}`); });
    page.on("pageerror", (e) => pageErrors.push(`${label}: ${String(e).slice(0, 200)}`));
  };

  const ext = await env.context.newPage();
  watch(ext, "extension");
  await ext.goto(`chrome-extension://${env.extensionId}/ai-settings.html`, { waitUntil: "domcontentloaded" });
  await sleep(800);
  const send = extSender(ext);

  const cred = await send({ type: "AI_SET_CREDENTIAL", providerId: "backend_session", apiKey: token });
  check("extension_credential_saved", cred?.success === true, JSON.stringify(cred).slice(0, 160));

  const sync = await send({ type: "JOBPILOT_SYNC_WITH_BACKEND", backendUrl: API });
  check(
    "extension_backend_sync",
    sync?.success === true && Number(sync.jobsSynced) > 0 && sync.profileSynced === true,
    `jobs=${sync?.jobsSynced} profile=${sync?.profileSynced} apps=${sync?.applicationsSynced}`,
  );
  check(
    "extension_integrated_profile_sync",
    Number(sync?.skillsSynced) >= 4 && Number(sync?.experienceSynced) >= 1 && Number(sync?.educationSynced) >= 1,
    `skills=${sync?.skillsSynced} experience=${sync?.experienceSynced} education=${sync?.educationSynced}`,
  );
  check("extension_application_sync", Number(sync?.applicationsSynced) >= 1, `applications=${sync?.applicationsSynced}`);

  const storedProfile = await ext.evaluate(() => new Promise((r) => chrome.storage.local.get(["profile"], r)));
  check(
    "synced_profile_visible_to_extension",
    storedProfile?.profile?.email === email && String(storedProfile?.profile?.fullName || "").includes("Aarav"),
    JSON.stringify(storedProfile?.profile || {}).slice(0, 200),
  );

  // â”€â”€ Detection on the mock job page â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const jobPage = await env.context.newPage();
  watch(jobPage, "job-page");
  await jobPage.goto(`${SITE}/job.html`, { waitUntil: "domcontentloaded" });
  await jobPage.bringToFront();
  await sleep(2500);

  // Detection is asynchronous (content script -> storage); poll instead of
  // relying on a single fixed sleep.
  let allJobs = null;
  let jobList = [];
  let detected = null;
  for (let attempt = 0; attempt < 20; attempt += 1) {
    allJobs = await send({ type: "JOBPILOT_GET_ALL_JOBS" });
    jobList = Array.isArray(allJobs?.jobs) ? allJobs.jobs : Array.isArray(allJobs?.data) ? allJobs.data : [];
    detected = jobList.find((j) => String(j.url || "").includes("/job.html"));
    if (detected) break;
    await sleep(500);
  }
  check("job_detected_and_stored", Boolean(detected), `jobs=${jobList.length} responseType=${allJobs?.type}`);
  if (detected) {
    check(
      "job_metadata_extracted",
      String(detected.title || "").includes("Power BI") && String(detected.company || "").length > 0,
      `title=${detected.title} company=${detected.company} location=${detected.location}`,
    );
    await jobPage.screenshot({ path: path.join(ART, "job-page.png") }).catch(() => {});
  }

  // â”€â”€ Explainable deterministic match (no AI required) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const match = await send({ type: "MATCH_SCORE", job: detected || { title: "Senior Power BI Developer", description: "Power BI DAX SQL Fabric" } });
  const mr = match?.data || match;
  check(
    "explainable_match_available",
    typeof mr?.score === "number" &&
      Array.isArray(mr?.factors) &&
      mr.factors.length > 0 &&
      Array.isArray(mr?.matchingSkills) &&
      Array.isArray(mr?.missingSkills) &&
      (Array.isArray(mr?.reasonsToApply) || Array.isArray(mr?.reasonsToAvoid)),
    `score=${mr?.score} category=${mr?.category} factors=${mr?.factors?.length} missing=${mr?.missingSkills?.length} matching=${mr?.matchingSkills?.length}`,
  );
  check(
    "match_uses_synced_profile_skills",
    Array.isArray(mr?.matchingSkills) && mr.matchingSkills.length > 0,
    `matchingSkills=${JSON.stringify((mr?.matchingSkills || []).slice(0, 6))}`,
  );

  // â”€â”€ Autofill on the mock application form â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const applyPage = await env.context.newPage();
  watch(applyPage, "apply-page");
  await applyPage.goto(`${SITE}/apply.html`, { waitUntil: "domcontentloaded" });
  await applyPage.bringToFront();
  await sleep(1200);
  const fill = await send({ type: "JOBPILOT_AUTOFILL_REQUEST" });
  check("autofill_completed", fill?.success === true, JSON.stringify(fill).slice(0, 240));

  const values = await applyPage.evaluate(() => {
    const v = (id) => (document.getElementById(id) || {}).value || "";
    return {
      firstName: v("firstName"), lastName: v("lastName"), email: v("email"), phone: v("phone"),
      location: v("location"), linkedin: v("linkedin"), portfolio: v("portfolio"),
      workAuthorization: v("workAuthorization"), expectedSalary: v("expectedSalary"),
      submitCount: window.__submitCount, submitted: window.__submitted,
    };
  });
  check("autofill_identity_fields", values.email === email && String(values.firstName).includes("Aarav"), JSON.stringify(values).slice(0, 240));
  check("autofill_profile_links", String(values.linkedin).startsWith("http") && String(values.portfolio).startsWith("http"), `linkedin='${values.linkedin}' portfolio='${values.portfolio}'`);
  const skipped = Array.isArray(fill?.skipped) ? fill.skipped : [];
  check(
    "ambiguous_or_sensitive_fields_withheld",
    values.workAuthorization === "" &&
      values.expectedSalary === "" &&
      (values.location === "" || skipped.some((s) => /not-approved|needs/i.test(String(s.reason || "")))) &&
      (Number(fill?.needsReview) >= 0),
    `workAuth='${values.workAuthorization}' salary='${values.expectedSalary}' skipped=${JSON.stringify(skipped).slice(0, 160)}`,
  );
  check("no_automatic_submission", values.submitCount === 0 && values.submitted === false, `submitCount=${values.submitCount}`);
  await applyPage.screenshot({ path: path.join(ART, "apply-filled.png"), fullPage: true }).catch(() => {});

  // â”€â”€ Explicit authorization path never submits by itself â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const denied = await send({ type: "JOBPILOT_WORKFLOW_AUTHORIZE_SUBMIT", authorized: false });
  check("submit_authorization_denied_without_approval", denied?.success === false || denied?.authorized === false, JSON.stringify(denied).slice(0, 200));
  const authorized = await send({ type: "JOBPILOT_WORKFLOW_AUTHORIZE_SUBMIT", authorized: true });
  const afterAuth = await applyPage.evaluate(() => ({ submitCount: window.__submitCount, submitted: window.__submitted }));
  check(
    "authorization_does_not_submit_form",
    afterAuth.submitCount === 0 && afterAuth.submitted === false,
    `authorized=${authorized?.success} submitCount=${afterAuth.submitCount}`,
  );

  // â”€â”€ Popup renders without runtime errors â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const popup = await env.context.newPage();
  watch(popup, "popup");
  await popup.goto(`chrome-extension://${env.extensionId}/popup.html`, { waitUntil: "domcontentloaded" });
  await sleep(1500);
  const popupText = (await popup.locator("body").innerText().catch(() => "")) || "";
  check("popup_renders", popupText.trim().length > 40, `text=${popupText.slice(0, 120).replace(/\n/g, " ")}`);
  await popup.screenshot({ path: path.join(ART, "popup.png") }).catch(() => {});

  check("no_extension_page_errors", pageErrors.length === 0, pageErrors.slice(0, 2).join(" | "));

  // â”€â”€ Persistence across a full Chrome restart â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const jobsBeforeRestart = jobList.length;
  await env.browser.close().catch(() => {});
  await killChrome(env.child);
  env = await boot(PROFILE);
  check("extension_reload_after_chrome_restart", Boolean(env.extensionId), `id=${env.extensionId}`);
  const ext2 = await env.context.newPage();
  await ext2.goto(`chrome-extension://${env.extensionId}/ai-settings.html`, { waitUntil: "domcontentloaded" });
  await sleep(700);
  const afterRestart = await ext2.evaluate(() => new Promise((r) => chrome.storage.local.get(["jobs", "profile"], r)));
  const jobsAfter = Array.isArray(afterRestart.jobs) ? afterRestart.jobs.length : 0;
  const stillDetected = (afterRestart.jobs || []).some((j) => String(j.url || "").includes("/job.html"));
  check("storage_persists_after_restart", jobsAfter >= jobsBeforeRestart && stillDetected, `before=${jobsBeforeRestart} after=${jobsAfter}`);

  await env.browser.close().catch(() => {});
  await killChrome(env.child);

  // â”€â”€ Summary â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
  const passed = results.filter((r) => r.status === "PASS").length;
  const failed = results.filter((r) => r.status === "FAIL").length;
  const summary = {
    run: RUN, generatedAt: new Date().toISOString(), chrome: env.chromeVersion,
    extension: "3.1.0", extensionId: env.extensionId, backend: "3.1.1",
    passed, failed, total: results.length,
    consoleErrors: consoleErrors.slice(0, 10), pageErrors: pageErrors.slice(0, 10),
    results, artifacts: ART,
  };
  fs.mkdirSync(path.join(REPO, "tmp", "extension-e2e"), { recursive: true });
  fs.writeFileSync(path.join(REPO, "tmp", "extension-e2e", `results-run-${RUN}.json`), JSON.stringify(summary, null, 2));
  fs.writeFileSync(path.join(REPO, "tmp", "extension-e2e", "latest.json"), JSON.stringify(summary, null, 2));
  console.log(`\nSUMMARY ${JSON.stringify({ passed, failed, total: results.length })}`);
  process.exit(failed === 0 ? 0 : 1);
}

main().catch(async (err) => {
  console.error("FATAL", err);
  fs.writeFileSync(path.join(REPO, "tmp", "extension-e2e", "fatal.json"), JSON.stringify({ error: String(err?.stack || err), results }, null, 2));
  process.exit(2);
});

