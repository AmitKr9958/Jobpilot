/**
 * Real-world local acceptance for JobPilot Pro 3.4.0.
 * UI: register, resume upload/parse, search, match, save, application.
 * AI: tailored resume + two job-specific cover letters (local Ollama only).
 * Validates factual consistency and that the master resume is never modified.
 */
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const BASE = "http://127.0.0.1:3000";
const API = "http://127.0.0.1:8000";
const OUT = path.resolve("tmp", "acceptance-3.4.0");
fs.mkdirSync(OUT, { recursive: true });
const RESUME = path.resolve("tmp", "acceptance-resume.txt");

const evidence = { startedAt: new Date().toISOString(), steps: [], screenshots: [] };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let token = "";

function step(name, ok, detail) {
  evidence.steps.push({ name, status: ok ? "PASS" : "FAIL", detail: String(detail).slice(0, 700) });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name} :: ${String(detail).slice(0, 200)}`);
}

async function api(pathName, options = {}) {
  const res = await fetch(`${API}${pathName}`, {
    ...options,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...(options.headers || {}) },
  });
  const text = await res.text();
  let body = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  return { status: res.status, body };
}

function numericClaims(text) {
  return [...String(text).matchAll(/\b\d+(?:\.\d+)?\s?%/g)].map((m) => m[0].replace(/\s/g, ""));
}
function companiesLike(text) {
  return [...String(text).matchAll(/\b([A-Z][A-Za-z0-9&.'-]+(?:\s+[A-Z][A-Za-z0-9&.'-]+){0,3}\s+(?:Analytics|Technologies|Solutions|Systems|Consulting|Inc|Ltd|LLC|Corp|Corporation|Pvt))\b/g)].map((m) => m[1]);
}

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 950 } });
  const page = await context.newPage();
  const consoleErrors = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text().slice(0, 200)); });
  const email = `accept.${Date.now()}@example.com`;
  const password = "Acceptance!2026x";

  // 1. Register through the UI
  await page.goto(`${BASE}/signup`, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => Boolean(document.querySelector('button[type="submit"]') && Object.keys(document.querySelector('button[type="submit"]')).some((k) => k.startsWith("__react"))), null, { timeout: 20000 });
  await page.getByLabel(/Full name/i).fill("Aarav Sharma");
  await page.getByLabel(/^Email$/i).fill(email);
  await page.getByLabel(/^Password$/i).fill(password);
  await page.getByLabel(/Confirm password/i).fill(password);
  await page.getByRole("button", { name: /Create account/i }).click();
  await page.waitForURL(/\/overview/, { timeout: 30000 });
  await sleep(1500);
  token = await page.evaluate(() => window.sessionStorage.getItem("jobpilot_access_token") || "");
  step("ui_registration", Boolean(token), `url=${page.url()}`);
  if (!token) { await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" }); }

  // 2. Profile + skills (API used by the same UI pages)
  await api("/api/v1/users/me/profile", { method: "PUT", body: JSON.stringify({ full_name: "Aarav Sharma", email, phone: "+91 98765 43210", location: "Noida, India", headline: "Senior Power BI Developer", total_experience_years: 7, linkedin_url: "https://linkedin.com/in/aarav-sharma-bi" }) });
  for (const name of ["Power BI", "DAX", "Power Query", "SQL", "Microsoft Fabric"]) {
    await api("/api/v1/users/me/skills", { method: "POST", body: JSON.stringify({ name, category: "technical", proficiency: 4 }) });
  }

  // 3. Resume upload through the UI
  await page.goto(`${BASE}/resume`, { waitUntil: "domcontentloaded" });
  await page.getByRole("heading", { name: /Upload a resume/i }).waitFor({ timeout: 25000 });
  await page.locator('input[type="file"][aria-label="Resume file"]').setInputFiles(RESUME);
  await page.getByRole("button", { name: /Upload and parse/i }).click();
  await page.getByText(/Parsed/i).first().waitFor({ timeout: 30000 });
  step("ui_resume_upload_parse", true, "uploaded synthetic TXT resume and parsed");
  await page.screenshot({ path: path.join(OUT, "resume.png"), fullPage: true }).catch(() => {});
  evidence.screenshots.push("resume.png");

  // 4. Sections and master snapshot
  const resumes = await api("/api/v1/resumes");
  const resumeId = resumes.body?.items?.[0]?.id;
  const sectionsBefore = await api(`/api/v1/resumes/${resumeId}/sections`);
  const sectionsMap = {};
  for (const item of sectionsBefore.body?.sections || sectionsBefore.body?.items || []) sectionsMap[item.section_type] = item.content;
  const masterText = JSON.stringify(sectionsMap);
  step("resume_sections_extracted", Object.keys(sectionsMap).length >= 3, Object.keys(sectionsMap).join(","));

  // 5. Job search through UI
  await page.goto(`${BASE}/jobs`, { waitUntil: "domcontentloaded" });
  await page.getByText(/Results/i).first().waitFor({ timeout: 25000 });
  const allJobs = await api("/api/v1/jobs?page=1&page_size=60");
  const jobs = (allJobs.body?.items || []).filter((j) => (j.job_description || "").length > 80);
  const jobA = jobs.find((j) => /power bi|analytics|data/i.test(`${j.title} ${j.job_description}`)) || jobs[0];
  const jobB = jobs.find((j) => j.id !== jobA?.id && j.company_name && j.company_name !== jobA?.company_name) || jobs.find((j) => j.id !== jobA?.id);
  step("job_discovery", Boolean(jobA), `jobs=${jobs.length} A=${jobA?.title} @ ${jobA?.company_name}`);
  await page.screenshot({ path: path.join(OUT, "jobs.png"), fullPage: true }).catch(() => {});

  // 6. Match + save + application
  const match = await api(`/api/v1/jobs/${jobA.id}/match/recompute`, { method: "POST" });
  step("job_match_explainable", match.status === 200 && typeof match.body?.match_percent === "number", `score=${match.body?.match_percent} subscores=${Object.keys(match.body?.subscores || {}).length}`);
  const save = await api("/api/v1/saved-jobs", { method: "POST", body: JSON.stringify({ job_id: jobA.id }) });
  step("save_job", [201, 409].includes(save.status), `status=${save.status}`);
  const app = await api("/api/v1/applications", { method: "POST", body: JSON.stringify({ job_id: jobA.id, status: "Saved", notes: "acceptance run" }) });
  step("application_tracking", [201, 409].includes(app.status), `status=${app.status}`);

  // 7. AI tailored resume (local Ollama; master must stay untouched)
  const profile = await api("/api/v1/users/me/profile");
  const t0 = Date.now();
  const optimize = await api(`/api/v1/resumes/${resumeId}/optimize`, {
    method: "POST",
    body: JSON.stringify({
      job_id: jobA.id,
      job_title: jobA.title,
      job_description: jobA.job_description,
      company_summary: jobA.company_name || "",
      master_sections: sectionsMap,
      profile: profile.body || {},
      hosted_consent: false,
    }),
  });
  const optimizeMs = Date.now() - t0;
  const optimizedText = JSON.stringify(optimize.body?.optimized_sections || {});
  const sectionsAfter = await api(`/api/v1/resumes/${resumeId}/sections`);
  const afterItems = sectionsAfter.body?.sections || sectionsAfter.body?.items || [];\n  const masterUnchanged = afterItems.length > 0 &&
    JSON.stringify(sectionsMap) === JSON.stringify(Object.fromEntries(afterItems.map((i) => [i.section_type, i.content])));
  const allowedPercents = new Set(numericClaims(masterText));
  const newPercents = numericClaims(optimizedText).filter((n) => !allowedPercents.has(n));
  const masterCompanies = new Set(companiesLike(masterText));
  const newCompanies = companiesLike(optimizedText).filter((c) => !masterCompanies.has(c));
  step("ai_tailored_resume_generated", optimize.status === 200, `status=${optimize.status} latency=${(optimizeMs / 1000).toFixed(1)}s provider=${optimize.body?.provider} model=${optimize.body?.model}`);
  step("master_resume_not_overwritten", masterUnchanged, `unchanged=${masterUnchanged}`);
  step("tailoring_no_new_percent_claims", newPercents.length === 0, `new=${JSON.stringify(newPercents)} allowed=${JSON.stringify([...allowedPercents])}`);
  step("tailoring_no_new_employers", newCompanies.length === 0, `new=${JSON.stringify(newCompanies)}`);

  // 8. Cover letters for two different jobs
  const letters = [];
  for (const job of [jobA, jobB].filter(Boolean)) {
    const start = Date.now();
    const letter = await api(`/api/v1/cover-letters/${job.id}/generate`, {
      method: "POST",
      body: JSON.stringify({ job_title: job.title, job_description: job.job_description, company_summary: job.company_name || "", profile: profile.body || {}, hosted_consent: false }),
    });
    const content = letter.body?.content || "";
    const otherJob = job.id === jobA?.id ? jobB : jobA;
    const wrongCompany = otherJob?.company_name && otherJob.company_name !== job.company_name && content.includes(otherJob.company_name);
    const letterPercents = numericClaims(content).filter((n) => !allowedPercents.has(n));
    letters.push({ jobId: job.id, title: job.title, company: job.company_name, status: letter.status, latency: ((Date.now() - start) / 1000).toFixed(1), chars: content.length, companyMentioned: content.toLowerCase().includes(String(job.company_name || "").toLowerCase()), roleMentioned: content.toLowerCase().includes(String(job.title || "").toLowerCase()), wrongCompany, newPercents: letterPercents, content });
    step(`cover_letter_job_${job.id}`, letter.status === 200 && content.length > 200, `company=${job.company_name} chars=${content.length} latency=${letters.at(-1).latency}s`);
    step(`cover_letter_job_${job.id}_correct_company`, !wrongCompany && (content.toLowerCase().includes(String(job.company_name || "").toLowerCase()) || !job.company_name), `companyMentioned=${letters.at(-1).companyMentioned} wrongCompany=${wrongCompany}`);
    step(`cover_letter_job_${job.id}_no_invented_metrics`, letterPercents.length === 0, `newPercents=${JSON.stringify(letterPercents)}`);
  }
  evidence.letters = letters.map(({ content, ...rest }) => ({ ...rest, excerpt: String(content).slice(0, 400) }));

  // 9. Mock interview + assistant (fast deterministic paths)
  const mock = await api("/api/v1/interviews/mock/start", { method: "POST", body: JSON.stringify({ job_title: jobA.title, job_description: jobA.job_description, difficulty: "medium", interview_type: "mixed" }) });
  const mockId = mock.body?.id;
  if (mockId) {
    await api(`/api/v1/interviews/mock/${mockId}/answer`, { method: "POST", body: JSON.stringify({ question_index: 0, answer: "Situation: finance dashboards were slow. Task: I owned the semantic model. Action: I rewrote DAX and moved datasets to Fabric. Result: load time dropped 35%." }) });
  }
  const complete = mockId ? await api(`/api/v1/interviews/mock/${mockId}/complete`, { method: "POST" }) : { status: 0 };
  step("mock_interview", mock.status === 201 && complete.status === 200, `score=${complete.body?.report?.overall_score}`);

  await page.goto(`${BASE}/overview`, { waitUntil: "domcontentloaded" });
  await sleep(2500);
  await page.screenshot({ path: path.join(OUT, "overview.png"), fullPage: true }).catch(() => {});
  evidence.screenshots.push("overview.png");
  await page.goto(`${BASE}/recommended`, { waitUntil: "domcontentloaded" });
  await sleep(3000);
  await page.screenshot({ path: path.join(OUT, "recommended.png"), fullPage: true }).catch(() => {});

  evidence.consoleErrors = consoleErrors.slice(0, 10);
  evidence.failed = evidence.steps.filter((s) => s.status === "FAIL").length;
  evidence.passed = evidence.steps.filter((s) => s.status === "PASS").length;
  evidence.finishedAt = new Date().toISOString();
  fs.writeFileSync(path.join(OUT, "evidence.json"), JSON.stringify(evidence, null, 2));
  console.log(`SUMMARY ${JSON.stringify({ passed: evidence.passed, failed: evidence.failed })}`);
  await browser.close();
  process.exit(evidence.failed === 0 ? 0 : 1);
})().catch((error) => {
  evidence.error = String(error);
  fs.writeFileSync(path.join(OUT, "evidence.json"), JSON.stringify(evidence, null, 2));
  console.error("ACCEPTANCE_FAILED", error);
  process.exit(1);
});
