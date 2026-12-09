/**
 * Slim re-check of tailored-resume factual consistency after fixing the
 * sections response shape (targeted at the prior acceptance harness defect).
 */
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:8000";
const OUT = path.resolve("tmp", "acceptance-3.4.0");
const RESUME = path.resolve("tmp", "acceptance-resume.txt");
const evidence = { startedAt: new Date().toISOString(), steps: [] };
let token = "";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function step(name, ok, detail) {
  evidence.steps.push({ name, status: ok ? "PASS" : "FAIL", detail: String(detail).slice(0, 800) });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name} :: ${String(detail).slice(0, 220)}`);
}
async function api(p, options = {}) {
  const res = await fetch(`${API}${p}`, { ...options, headers: { Authorization: `Bearer ${token}`, ...(options.headers || {}) } });
  const text = await res.text();
  let body = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  return { status: res.status, body };
}
const percent = (t) => [...String(t).matchAll(/\b\d+(?:\.\d+)?\s?%/g)].map((m) => m[0].replace(/\s/g, ""));

(async () => {
  const email = `tailor.${Date.now()}@example.com`;
  const reg = await api("/api/v1/auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password: "Tailor!2026x", full_name: "Aarav Sharma" }) });
  token = reg.body.access_token;
  const H = { "Content-Type": "application/json" };
  await api("/api/v1/users/me/profile", { method: "PUT", headers: H, body: JSON.stringify({ full_name: "Aarav Sharma", email, location: "Noida, India", headline: "Senior Power BI Developer", total_experience_years: 7 }) });
  for (const name of ["Power BI", "DAX", "Power Query", "SQL", "Microsoft Fabric"]) {
    await api("/api/v1/users/me/skills", { method: "POST", headers: H, body: JSON.stringify({ name, category: "technical", proficiency: 4 }) });
  }
  await api("/api/v1/users/me/work-experience", { method: "POST", headers: H, body: JSON.stringify({ company: "Contoso Analytics Pvt Ltd", designation: "Senior Power BI Developer", location: "Noida, India", start_date: "2017-01-01", current: true }) });
  await api("/api/v1/users/me/education", { method: "POST", headers: H, body: JSON.stringify({ school: "Delhi Technological University", degree: "B.Tech", field_of_study: "Computer Science", end_date: "2017-06-01" }) });

  const fd = new FormData();
  fd.append("file", new Blob([fs.readFileSync(RESUME)], { type: "text/plain" }), "acceptance-resume.txt");
  fd.append("title", "Master Resume");
  const upload = await api("/api/v1/resumes/upload", { method: "POST", body: fd });
  const resumeId = upload.body?.id;

  let sections = [];
  for (let i = 0; i < 20; i += 1) {
    const r = await api(`/api/v1/resumes/${resumeId}/sections`);
    sections = r.body?.sections || r.body?.items || [];
    if (sections.length >= 3) break;
    await sleep(500);
  }
  const masterMap = Object.fromEntries(sections.map((i) => [i.section_type, i.content]));
  const masterText = JSON.stringify(masterMap);
  const allowed = new Set(percent(masterText));
  step("resume_sections_extracted", sections.length >= 3, `sections=${sections.map((s) => s.section_type).join(",")} allowedPercents=${JSON.stringify([...allowed])}`);

  const job = (await api("/api/v1/jobs/11")).body;
  const t0 = Date.now();
  const optimize = await api(`/api/v1/resumes/${resumeId}/optimize`, {
    method: "POST", headers: H,
    body: JSON.stringify({ job_id: job.id, job_title: job.title, job_description: job.job_description, company_summary: job.company_name || "", master_sections: masterMap, profile: (await api("/api/v1/users/me/profile")).body || {}, hosted_consent: false }),
  });
  const optimizedText = JSON.stringify(optimize.body?.optimized_sections || {});
  const newPercents = percent(optimizedText).filter((n) => !allowed.has(n));
  step("ai_tailored_resume_generated", optimize.status === 200, `latency=${((Date.now() - t0) / 1000).toFixed(1)}s provider=${optimize.body?.provider}`);
  step("tailoring_no_new_metrics", newPercents.length === 0, `new=${JSON.stringify(newPercents)} allowed=${JSON.stringify([...allowed])}`);
  const after = await api(`/api/v1/resumes/${resumeId}/sections`);
  const afterItems = after.body?.sections || after.body?.items || [];
  const afterMap = Object.fromEntries(afterItems.map((i) => [i.section_type, i.content]));
  step("master_resume_unchanged", JSON.stringify(afterMap) === JSON.stringify(masterMap), "sections identical after tailoring");

  evidence.finishedAt = new Date().toISOString();
  evidence.failed = evidence.steps.filter((s) => s.status === "FAIL").length;
  evidence.passed = evidence.steps.filter((s) => s.status === "PASS").length;
  fs.writeFileSync(path.join(OUT, "tailoring-evidence.json"), JSON.stringify(evidence, null, 2));
  console.log(`SUMMARY ${JSON.stringify({ passed: evidence.passed, failed: evidence.failed })}`);
  process.exit(evidence.failed === 0 ? 0 : 1);
})().catch((e) => { evidence.error = String(e); fs.writeFileSync(path.join(OUT, "tailoring-evidence.json"), JSON.stringify(evidence, null, 2)); console.error(e); process.exit(1); });
