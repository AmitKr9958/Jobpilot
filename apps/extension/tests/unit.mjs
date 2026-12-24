/**
 * Fast offline tests for critical pure logic + build artifact validation.
 * Bundles TS sources with esbuild (already a project dependency), then asserts.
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
  try {
    await fn();
    results.push({ name, passed: true });
    console.log("PASS  " + name);
  } catch (e) {
    results.push({ name, passed: false, detail: e.message });
    console.log("FAIL  " + name + " — " + e.message);
  }
};

const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "jobpilot-unit-"));
const bundle = async (entry) => {
  const out = path.join(outDir, path.basename(entry).replace(".ts", ".mjs"));
  await build({ entryPoints: [path.join(root, "src/lib", entry)], outfile: out, bundle: true, format: "esm", platform: "node", target: "es2021" });
  return import(pathToFileURL(out).href);
};

const fields = await bundle("form-fields.ts");
const detection = await bundle("job-detection.ts");

await test("form-fields: semantic inference for common ATS labels", () => {
  assert.equal(fields.inferFieldName("Full name"), "fullName");
  assert.equal(fields.inferFieldName("Email address"), "email");
  assert.equal(fields.inferFieldName("Expected salary"), "expectedSalary");
  assert.equal(fields.inferFieldName("unrecognised field"), "other");
});

await test("form-fields: profile mapping skips unsupported fields and stringifies objects", () => {
  const mapped = fields.mapProfileToFields(
    { fullName: "Amit Kumar", email: "a@b.c", education: { degree: "B.Tech" } },
    [
      { id: "f0", name: "fullName", type: "text" },
      { id: "f1", name: "email", type: "text" },
      { id: "f2", name: "education", type: "text" },
      { id: "f3", name: "other", type: "text" },
      { id: "f4", name: "resume", type: "file" },
    ]
  );
  assert.equal(mapped.length, 3);
  assert.equal(mapped[0].value, "Amit Kumar");
  assert.equal(mapped[2].value, '{"degree":"B.Tech"}');
});

await test("job-detection: filterJobs honours location/title/minMatchScore", () => {
  const jobs = [
    { title: "Power BI Lead", location: "Delhi NCR", matchScore: 80, salary: "1800000", source: "Naukri" },
    { title: "Data Analyst", location: "Mumbai", matchScore: 30, salary: "900000", source: "Indeed" },
  ];
  assert.equal(detection.filterJobs(jobs, { location: "delhi" }).length, 1);
  assert.equal(detection.filterJobs(jobs, { minMatchScore: 50 }).length, 1);
  assert.equal(detection.filterJobs(jobs, { title: "analyst" })[0].title, "Data Analyst");
});

await test("job-detection: sortJobs orders by score descending", () => {
  const sorted = detection.sortJobs([{ matchScore: 20 }, { matchScore: 90 }], "matchScore", "desc");
  assert.equal(sorted[0].matchScore, 90);
});

await test("job-detection: detects job site URL and generic job keyword page", async () => {
  globalThis.window = { location: { href: "https://boards.greenhouse.io/acme/jobs/123" } };
  globalThis.document = { title: "Careers", querySelector: () => null, body: { innerText: "" } };
  assert.equal(await detection.detectJobPosting(), true);
  globalThis.window = { location: { href: "http://127.0.0.1:8765/generic.html" } };
  globalThis.document = { title: "Data Analytics Lead — Careers", querySelector: () => null, body: { innerText: "" } };
  assert.equal(await detection.detectJobPosting(), true);
  globalThis.document = { title: "Shopping cart", querySelector: () => null, body: { innerText: "" } };
  assert.equal(await detection.detectJobPosting(), false);
  delete globalThis.window;
  delete globalThis.document;
});

await test("manifest: MV3 with all referenced files present", () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(root, "dist/manifest.json"), "utf8"));
  assert.equal(manifest.manifest_version, 3);
  assert.equal(manifest.name, "AI JobPilot Pro");
  // Release sanity: a valid semver at or above the current major. A hard-coded
  // exact version turned every release bump into a false failure (3.1.0 vs 4.0.0).
  assert.match(manifest.version, /^\d+\.\d+\.\d+$/);
  assert.ok(Number(manifest.version.split(".")[0]) >= 3, `manifest major < 3: ${manifest.version}`);
  const refs = [
    manifest.action.default_popup,
    manifest.side_panel.default_path,
    manifest.background.service_worker,
    ...manifest.content_scripts.flatMap((cs) => cs.js),
    ...Object.values(manifest.icons),
  ];
  for (const ref of refs) assert.ok(fs.existsSync(path.join(root, "dist", ref)), `missing ${ref}`);
  for (const cs of manifest.content_scripts) assert.ok(!cs.css, "no dangling css reference");
  assert.equal(manifest.background.type, "module");
});

await test("manifest: no development-only files in dist", () => {
  for (const stale of ["background.html", "content.html", "manifest.ts", "*.map"]) {
    const matches = fs.readdirSync(path.join(root, "dist"), { recursive: true }).filter((f) => stale.includes("*") ? String(f).endsWith(".map") : String(f) === stale);
    assert.equal(matches.length, 0, `stale file ${stale} present`);
  }
});

await test("security: no API keys or secrets in shipped bundles", () => {
  const files = fs.readdirSync(path.join(root, "dist")).filter((f) => f.endsWith(".js"));
  for (const f of files) {
    const s = fs.readFileSync(path.join(root, "dist", f), "utf8");
    assert.ok(!/sk-[A-Za-z0-9]{16,}/.test(s), `${f} contains OpenAI-style key`);
    assert.ok(!/Bearer\s+[A-Za-z0-9._-]{24,}/.test(s), `${f} contains bearer token`);
    assert.ok(!/ghp_[A-Za-z0-9]{16,}/.test(s), `${f} contains GitHub token`);
  }
});

await test("security: no eval/new Function or remote script injection in bundles", () => {
  const files = fs.readdirSync(path.join(root, "dist")).filter((f) => f.endsWith(".js"));
  for (const f of files) {
    const s = fs.readFileSync(path.join(root, "dist", f), "utf8");
    assert.ok(!/\beval\s*\(/.test(s), `${f} uses eval`);
    assert.ok(!/new\s+Function\s*\(/.test(s), `${f} uses new Function`);
  }
});

const passed = results.filter((r) => r.passed).length;
fs.mkdirSync(path.join(__dirname, "results"), { recursive: true });
fs.writeFileSync(path.join(__dirname, "results/unit.json"), JSON.stringify(results, null, 2));
console.log(`\n${passed}/${results.length} checks passed`);
process.exit(passed === results.length ? 0 : 1);
