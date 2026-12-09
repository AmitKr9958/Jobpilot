/**
 * Targeted re-verification of the two AI defects from the acceptance run:
 *  - cover letter adopted "recent graduate" framing (senior candidate)
 *  - company name omitted for one job
 * Also re-checks tailored-resume factual consistency with correct master facts.
 */
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:8000";
const OUT = path.resolve("tmp", "acceptance-3.4.0");
fs.mkdirSync(OUT, { recursive: true });
const RESUME = path.resolve("tmp", "acceptance-resume.txt");
const evidence = { startedAt: new Date().toISOString(), checks: [] };
let token = "";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function check(name, ok, detail) {
  evidence.checks.push({ name, status: ok ? "PASS" : "FAIL", detail: String(detail).slice(0, 800) });
  console.log(`[${ok ? "PASS" : "FAIL"}] ${name} :: ${String(detail).slice(0, 220)}`);
}

async function api(p, options = {}) {
  const res = await fetch(`${API}${p}`, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, ...(options.headers || {}) },
  });
  const text = await res.text();
  let body = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  return { status: res.status, body };
}

const FORBIDDEN = [
  /\bas a recent graduate\b/i,
  /\bi am a recent graduate\b/i,
  /\bi recently graduated\b/i,
  /\bas a (recent |new )?(college )?student\b/i,
  /\bi am an? (entry[- ]level|aspiring|junior)\b/i,
  /\bas an? (entry[- ]level|aspiring|junior)\b/i,
];
const percent = (t) => [...String(t).matchAll(/\b\d+(?:\.\d+)?\s?%/g)].map((m) => m[0].replace(/\s/g, ""));

(async () => {
  const email = `verify.${Date.now()}@example.com`;
  const password = "Verify!2026x";
  const reg = await api("/api/v1/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, full_name: "Aarav Sharma" }),
  });
  token = reg.body?.access_token;
  const H = { "Content-Type": "application/json" };
  await api("/api/v1/users/me/profile", { method: "PUT", headers: H, body: JSON.stringify({ full_name: "Aarav Sharma", email, phone: "+91 98765 43210", location: "Noida, India", headline: "Senior Power BI Developer", total_experience_years: 7 }) });
  for (const name of ["Power BI", "DAX", "Power Query", "SQL", "Microsoft Fabric"]) {
    await api("/api/v1/users/me/skills", { method: "POST", headers: H, body: JSON.stringify({ name, category: "technical", proficiency: 4 }) });
  }
  await api("/api/v1/users/me/work-experience", { method: "POST", headers: H, body: JSON.stringify({ company: "Contoso Analytics Pvt Ltd", designation: "Senior Power BI Developer", location: "Noida, India", start_date: "2017-01-01", current: true, responsibilities: "Power BI semantic models, DAX, SQL pipelines, Power Query" }) });
  await api("/api/v1/users/me/education", { method: "POST", headers: H, body: JSON.stringify({ school: "Delhi Technological University", degree: "B.Tech", field_of_study: "Computer Science", end_date: "2017-06-01" }) });

  // Upload resume (multipart, same endpoint the UI uses)
  const fd = new FormData();
  fd.append("file", new Blob([fs.readFileSync(RESUME)], { type: "text/plain" }), "acceptance-resume.txt");
  fd.append("title", "Master Resume");
  const upload = await api("/api/v1/resumes/upload", { method: "POST", body: fd });
  check("resume_upload", [200, 201].includes(upload.status), `status=${upload.status}`);
  const resumeId = upload.body?.id;
  let sections = null;
  for (let i = 0; i < 20; i += 1) {
    const r = await api(`/api/v1/resumes/${resumeId}/sections`);
    const items = r.body?.sections || r.body?.items || [];
    if (items.length >= 3) { sections = items; break; }
    await sleep(500);
  }
  check("resume_sections", Boolean(sections && sections.length >= 3), `sections=${sections?.length}`);
  const masterMap = Object.fromEntries((sections || []).map((i) => [i.section_type, i.content]));
  const masterText = JSON.stringify(masterMap);
  const allowedPercents = new Set(percent(masterText));

  const jobA = (await api("/api/v1/jobs/11")).body;
  const jobB = (await api("/api/v1/jobs/3")).body;

  // Tailored resume for job A
  const t0 = Date.now();
  const optimize = await api(`/api/v1/resumes/${resumeId}/optimize`, {
    method: "POST", headers: H,
    body: JSON.stringify({
      job_id: jobA.id, job_title: jobA.title, job_description: jobA.job_description,
      company_summary: jobA.company_name || "", master_sections: masterMap,
      profile: (await api("/api/v1/users/me/profile")).body || {}, hosted_consent: false,
    }),
  });
  const optimizedText = JSON.stringify(optimize.body?.optimized_sections || {});
  const newPercents = percent(optimizedText).filter((n) => !allowedPercents.has(n));
  check("tailored_resume", optimize.status === 200, `latency=${((Date.now() - t0) / 1000).toFixed(1)}s provider=${optimize.body?.provider}`);
  check("tailored_no_new_metrics", newPercents.length === 0, `new=${JSON.stringify(newPercents)} allowed=${JSON.stringify([...allowedPercents])}`);
  const sectionsAfter = await api(`/api/v1/resumes/${resumeId}/sections`);
  const afterItems = sectionsAfter.body?.sections || sectionsAfter.body?.items || [];\n  const afterMap = Object.fromEntries(afterItems.map((i) => [i.section_type, i.content]));
  check("master_resume_unchanged", JSON.stringify(afterMap) === JSON.stringify(masterMap), "sections identical after tailoring");

  // Cover letters for both jobs
  for (const job of [jobA, jobB]) {
    const start = Date.now();
    const letter = await api(`/api/v1/cover-letters/${job.id}/generate`, {
      method: "POST", headers: H,
      body: JSON.stringify({ job_title: job.title, job_description: job.job_description, company_summary: job.company_name || "", profile: (await api("/api/v1/users/me/profile")).body || {}, hosted_consent: false }),
    });
    const content = letter.body?.content || "";
    const violations = FORBIDDEN.filter((re) => re.test(content)).map((re) => re.source);
    const companyToken = String(job.company_name || "").split("_")[0];
    const companyMentioned = companyToken && content.toLowerCase().includes(companyToken.toLowerCase());
    const newPcts = percent(content).filter((n) => !allowedPercents.has(n));
    check(`letter_${job.id}_generated`, letter.status === 200 && content.length > 200, `chars=${content.length} latency=${((Date.now() - start) / 1000).toFixed(1)}s`);
    check(`letter_${job.id}_no_fabricated_seniority`, violations.length === 0, `violations=${JSON.stringify(violations)}`);
    check(`letter_${job.id}_company_mentioned`, Boolean(companyMentioned), `company=${job.company_name} mentioned=${companyMentioned}`);
    check(`letter_${job.id}_no_new_metrics`, newPcts.length === 0, `new=${JSON.stringify(newPcts)}`);
    evidence[`letter_${job.id}`] = { excerpt: content.slice(0, 500), chars: content.length, companyMentioned, violations };
  }

  evidence.finishedAt = new Date().toISOString();
  evidence.failed = evidence.checks.filter((c) => c.status === "FAIL").length;
  evidence.passed = evidence.checks.filter((c) => c.status === "PASS").length;
  fs.writeFileSync(path.join(OUT, "ai-accuracy-evidence.json"), JSON.stringify(evidence, null, 2));
  console.log(`SUMMARY ${JSON.stringify({ passed: evidence.passed, failed: evidence.failed })}`);
  process.exit(evidence.failed === 0 ? 0 : 1);
})().catch((error) => {
  evidence.error = String(error);
  fs.writeFileSync(path.join(OUT, "ai-accuracy-evidence.json"), JSON.stringify(evidence, null, 2));
  console.error("VERIFY_FAILED", error);
  process.exit(1);
});
