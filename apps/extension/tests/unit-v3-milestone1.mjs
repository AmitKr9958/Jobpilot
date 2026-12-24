/**
 * Milestone 1 unit tests — v3 unified job model + matching profile.
 * Pure/offline: esbuild bundles the TS, no browser required.
 */
import assert from "node:assert/strict";
import fs from "fs";
import path from "path";
import os from "os";
import { fileURLToPath, pathToFileURL } from "url";
import { build } from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, "..");
const results = [];
const test = async (name, fn) => {
  try { await fn(); results.push({ name, passed: true }); console.log("PASS  " + name); }
  catch (e) { results.push({ name, passed: false, detail: e.message }); console.log("FAIL  " + name + " — " + e.message); }
};

const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "jobpilot-v3-"));
async function bundle(entry) {
  const out = path.join(outDir, entry.replace(/\//g, "_").replace(/\.ts$/, ".mjs"));
  await build({ entryPoints: [path.join(root, "src/lib", entry)], outfile: out, bundle: true, format: "esm", platform: "node", target: "es2021" });
  return import(pathToFileURL(out).href);
}

const store = await bundle("job-store-v3.ts");
const matching = await bundle("matching-v3.ts");
const existing = await bundle("job-matching.ts");

// ── job model / normalization ────────────────────────────────────────────────
await test("toJobRecord: preserves v2 fields and adds v3 fields", () => {
  const r = store.toJobRecord({
    title: "Senior Power BI Developer", company: "Acme Analytics", url: "https://acme.example/j/1?utm_source=x",
    description: "Power BI, DAX", location: "Delhi NCR", source: "user-assisted-import",
    workMode: "remote", requiredSkills: ["Power BI", "DAX"], postedAt: "2026-11-01",
  });
  assert.ok(r);
  assert.equal(r.title, "Senior Power BI Developer");
  assert.equal(r.source, "user-assisted-import");
  assert.equal(r.titleNormalized, "senior power bi developer");
  assert.equal(r.workMode, "remote");
  assert.deepEqual(r.requiredSkills, ["Power BI", "DAX"]);
  assert.ok(r.dedupeKey.startsWith("v3_"));
  assert.ok(!r.canonicalUrl.includes("utm_source"));
  assert.equal(r.status, "discovered");
});

await test("toJobRecord: missing fields stay unknown, never invented", () => {
  const r = store.toJobRecord({ title: "Analyst", company: "X" });
  assert.ok(r);
  assert.equal(r.salaryMin, undefined);
  assert.equal(r.salaryMax, undefined);
  assert.equal(r.experienceRequired, undefined);
  assert.equal(r.postedAt, undefined);
  assert.equal(r.dedupeKey.startsWith("v3_"), true);
});

await test("toJobRecord: rejects empty input", () => {
  assert.equal(store.toJobRecord({}), null);
  assert.equal(store.toJobRecord(null), null);
});

await test("toJobRecord: numeric salary only from explicit fields", () => {
  const r = store.toJobRecord({ title: "BI Lead", company: "Y", salary: "competitive", salaryMin: 1200000, salaryMax: 1800000, salaryCurrency: "INR" });
  assert.equal(r.salary, "competitive");
  assert.equal(r.salaryMin, 1200000);
  assert.equal(r.salaryMax, 1800000);
  assert.equal(r.salaryCurrency, "INR");
});

// ── dedupe / merge ───────────────────────────────────────────────────────────
await test("upsertJobsV3: dedupes same job across imports", async () => {
  store.__resetJobStore();
  const a = { title: "BI Lead", company: "Acme", url: "https://a.example/1", location: "Delhi" };
  const b = { title: "bi lead", company: "acme", url: "https://a.example/1#x", location: "delhi" };
  const first = await store.upsertJobsV3([a]);
  const second = await store.upsertJobsV3([b]);
  assert.equal(first.added, 1);
  assert.equal(second.added, 0);
  const all = await store.getJobsV3();
  assert.equal(all.length, 1);
});

await test("upsertJobsV3: merge fills gaps without overwriting user status", async () => {
  store.__resetJobStore();
  await store.upsertJobsV3([{ title: "BI Lead", company: "Acme", url: "https://a.example/2" }]);
  await store.setJobStatusV3((await store.getJobsV3())[0].dedupeKey, "saved");
  await store.upsertJobsV3([{ title: "BI Lead", company: "Acme", url: "https://a.example/2", requiredSkills: ["Power BI"], status: "applied" }]);
  const j = (await store.getJobsV3())[0];
  assert.equal(j.status, "saved");
  assert.deepEqual(j.requiredSkills, ["Power BI"]);
});

await test("setJobStatusV3: sets savedAt/appliedAt only once", async () => {
  store.__resetJobStore();
  const r = (await store.upsertJobsV3([{ title: "Dev", company: "C", url: "https://c.example/1" }])).jobs[0];
  const saved = await store.setJobStatusV3(r.dedupeKey, "saved");
  assert.ok(saved.savedAt);
  const saved2 = await store.setJobStatusV3(r.dedupeKey, "saved");
  assert.equal(saved2.savedAt, saved.savedAt);
});

// ── v3 weights ───────────────────────────────────────────────────────────────
await test("DEFAULT_V3_WEIGHTS match the spec and sum to 1", () => {
  const w = matching.DEFAULT_V3_WEIGHTS;
  const sum = Object.values(w).reduce((a, b) => a + b, 0);
  assert.equal(w.technicalSkills, 0.25);
  assert.equal(w.relevantExperience, 0.20);
  assert.equal(Math.round(sum * 100) / 100, 1);
});

await test("normalizeV3Weights: clamps and renormalizes custom weights", () => {
  const w = matching.normalizeV3Weights({ technicalSkills: 1, relevantExperience: 1, titleSimilarity: -5 });
  const sum = Object.values(w).reduce((a, b) => a + b, 0);
  assert.ok(Math.abs(sum - 1) < 1e-9);
  assert.equal(w.titleSimilarity, 0);
  assert.ok(w.technicalSkills > w.seniority);
});

await test("toV2Weights maps 8 spec factors onto 12 engine factors", () => {
  const w = matching.toV2Weights(matching.DEFAULT_V3_WEIGHTS);
  const sum = Object.values(w).reduce((a, b) => a + b, 0);
  assert.ok(Math.abs(sum - 1) < 1e-9);
  assert.ok(w.technical > 0);
  assert.ok(w.experience > 0);
  assert.ok(w.title > 0);
  assert.ok(w.requiredSkills > 0);
});

// ── matching ─────────────────────────────────────────────────────────────────
const profile = {
  fullName: "Amit Kumar", skills: ["Power BI", "DAX", "SQL", "Microsoft Fabric"],
  experience: [{ title: "Senior Power BI Developer", years: 7 }],
  totalExperience: 11, relevantExperience: 7, location: "Delhi NCR",
  preferences: { targetRoles: ["Power BI Lead"], targetLocations: ["Delhi NCR"], remotePreference: "hybrid", minSalary: 1500000 },
};

await test("scoreJobV3: strong match scores higher than weak match", () => {
  const strong = matching.scoreJobV3({
    title: "Senior Power BI Developer", company: "Acme", description: "Power BI DAX SQL Microsoft Fabric",
    requiredSkills: ["Power BI", "DAX", "SQL"], location: "Delhi NCR", workMode: "hybrid", seniority: "senior",
  }, profile);
  const weak = matching.scoreJobV3({
    title: "Registered Nurse", company: "Clinic", description: "Patient care, nursing license",
    requiredSkills: ["Nursing", "Patient Care"], location: "Mumbai", workMode: "onsite",
  }, profile);
  assert.ok(strong.score > weak.score, `${strong.score} should exceed ${weak.score}`);
  assert.ok(["excellent", "strong", "possible", "low"].includes(strong.category));
});

await test("scoreJobV3: explanation is grounded and names factors", () => {
  const r = matching.scoreJobV3({ title: "Power BI Lead", description: "Power BI DAX", requiredSkills: ["Power BI"] }, profile);
  const ex = matching.explainMatchV3(r);
  assert.ok(ex.includes("Overall match:"));
  assert.ok(ex.includes(r.score + "/100"));
  assert.ok(ex.includes("Matching skills") || ex.includes("Missing skills"));
  assert.equal(r.factors.length, 12);
});

await test("scoreJobV3: missing data is neutral, never NaN", () => {
  const r = matching.scoreJobV3({ title: "Unknown Role" }, {});
  assert.ok(Number.isFinite(r.score));
  assert.ok(r.score >= 0 && r.score <= 100);
  assert.ok(r.factors.every((f) => Number.isFinite(f.score) && Number.isFinite(f.weighted)));
});

await test("rankJobsV3 sorts descending and respects custom weights", () => {
  const jobs = [
    { title: "Nurse", description: "nursing", requiredSkills: ["Nursing"] },
    { title: "Power BI Lead", description: "Power BI DAX SQL", requiredSkills: ["Power BI", "DAX"] },
  ];
  const ranked = matching.rankJobsV3(jobs, profile);
  assert.equal(ranked.length, 2);
  assert.ok(ranked[0].match.score >= ranked[1].match.score);
  const custom = matching.rankJobsV3(jobs, profile, { technicalSkills: 2, relevantExperience: 0.01 });
  assert.equal(custom.length, 2);
});

// ── filtering ────────────────────────────────────────────────────────────────
await test("filterJobsV3 + sortJobsV3 work with unknown fields", () => {
  store.__resetJobStore();
  const jobs = [
    store.toJobRecord({ title: "BI Lead", company: "Acme", url: "https://a.example/f", location: "Delhi NCR", workMode: "remote", requiredSkills: ["Power BI"], salaryMax: 2000000, postedAt: "2026-12-01" }),
    store.toJobRecord({ title: "Nurse", company: "Clinic", url: "https://b.example/f", location: "Mumbai", workMode: "onsite", postedAt: "2020-01-01" }),
  ].filter(Boolean);
  const remote = store.filterJobsV3(jobs, { workMode: "remote" });
  assert.equal(remote.length, 1);
  const skill = store.filterJobsV3(jobs, { skills: ["Power BI"] });
  assert.equal(skill.length, 1);
  const recent = store.filterJobsV3(jobs, { postedWithinDays: 30 });
  assert.equal(recent.length, 1);
  const bySalary = store.sortJobsV3(jobs, "salary");
  assert.equal(bySalary[0].title, "BI Lead");
  const byScore = store.sortJobsV3(jobs, "match", { [jobs[0].dedupeKey]: 90, [jobs[1].dedupeKey]: 20 });
  assert.equal(byScore[0].title, "BI Lead");
  const minScore = store.filterJobsV3(jobs, { minScore: 80 }, { [jobs[0].dedupeKey]: 90 });
  assert.equal(minScore.length, 1);
});

const passed = results.filter((r) => r.passed).length;
fs.mkdirSync(path.join(__dirname, "results"), { recursive: true });
fs.writeFileSync(path.join(__dirname, "results/unit-v3-milestone1.json"), JSON.stringify(results, null, 2));
console.log(`\n${passed}/${results.length} checks passed`);
process.exit(passed === results.length ? 0 : 1);
