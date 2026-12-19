/** Unit tests for AI configuration control: custom providers + backups. */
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
const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "jp-ai-config-"));
async function bundle(entry) {
  const out = path.join(outDir, entry.replace(/\//g, "_").replace(/\.ts$/, ".mjs"));
  await build({ entryPoints: [path.join(root, "src/lib", entry)], outfile: out, bundle: true, format: "esm", platform: "node", target: "es2021" });
  return import(pathToFileURL(out).href);
}
const cp = await bundle("custom-providers.ts");
const bk = await bundle("ai-config-backup.ts");

const valid = {
  id: "my-gateway", label: "My Gateway", baseUrl: "https://gw.example.com/v1",
  chatPath: "/chat/completions", modelsPath: "/models", auth: "bearer", chatStyle: "openai",
  requiresKey: true, supportsDiscovery: true, defaultModel: "model-1", timeoutMs: 30000,
};

await test("validateCustomProvider accepts a valid descriptor", () => {
  const p = cp.validateCustomProvider(valid);
  assert.equal(p.id, "my-gateway");
  assert.equal(p.baseUrl, "https://gw.example.com/v1");
  assert.equal(p.timeoutMs, 30000);
  assert.ok(p.createdAt && p.updatedAt);
});

await test("validateCustomProvider rejects reserved built-in IDs", () => {
  assert.throws(() => cp.validateCustomProvider({ ...valid, id: "openai" }), /reserved/);
});

await test("validateCustomProvider rejects invalid IDs and URLs", () => {
  assert.throws(() => cp.validateCustomProvider({ ...valid, id: "bad id!" }), /Provider ID/);
  assert.throws(() => cp.validateCustomProvider({ ...valid, baseUrl: "not-a-url" }), /Base URL/);
  assert.throws(() => cp.validateCustomProvider({ ...valid, baseUrl: "ftp://x.example" }), /HTTPS/i);
});

await test("validateCustomProvider rejects secret-looking custom headers", () => {
  assert.throws(() => cp.validateCustomProvider({ ...valid, customHeaders: { Authorization: "Bearer token" } }), /credential/);
  assert.throws(() => cp.validateCustomProvider({ ...valid, customHeaders: { "X-Key": ('sk' + '-' + 'abcdefghijklmnop') } }), /credential/);
  assert.throws(() => cp.validateCustomProvider({ ...valid, customHeaders: { "X Bad Header": "v" } }), /Invalid header/);
});

await test("validateCustomProvider keeps safe custom headers", () => {
  const p = cp.validateCustomProvider({ ...valid, customHeaders: { "X-Project": "team-a" } });
  assert.equal(p.customHeaders["X-Project"], "team-a");
});

await test("custom provider registry add/remove", () => {
  cp.setCustomProviderRegistry([cp.validateCustomProvider(valid)]);
  assert.ok(cp.findCustomProvider("my-gateway"));
  assert.equal(cp.isBuiltinProvider("openai"), true);
  assert.equal(cp.isBuiltinProvider("my-gateway"), false);
  cp.setCustomProviderRegistry([]);
  assert.equal(cp.findCustomProvider("my-gateway"), null);
});

const config = {
  version: 2, activeProvider: "openrouter", fallbackProvider: "ollama", mode: "balanced",
  taskModels: { job_matching: { provider: "openrouter", model: "m1" } },
  providers: { openrouter: { id: "openrouter", enabled: true, baseUrl: "https://openrouter.ai/api/v1", selectedModel: "m1", apiKey: "SHOULD_NOT_EXPORT" } },
  temperature: 0.3, maxTokens: 1024, timeoutMs: 30000,
};

await test("createBackup excludes secrets from config and headers", () => {
  const backup = bk.createBackup(config, [cp.validateCustomProvider({ ...valid, customHeaders: { "X-Project": "team-a" } })]);
  assert.equal(backup.format, "jobpilot-ai-config");
  assert.equal(JSON.stringify(backup).includes("SHOULD_NOT_EXPORT"), false);
  assert.equal(JSON.stringify(backup).includes("apiKey"), false);
  assert.equal(backup.customProviders[0].customHeaders["X-Project"], "team-a");
});

await test("parseBackup validates and strips credentials", () => {
  const backup = bk.createBackup(config, []);
  const text = JSON.stringify(backup).replace('"activeProvider":"openrouter"', '"activeProvider":"openrouter","apiKey":"LEAK"');
  const parsed = bk.parseBackup(text);
  assert.equal(parsed.config.activeProvider, "openrouter");
  assert.equal(parsed.config.apiKey, undefined);
});

await test("parseBackup rejects malformed/unsupported input", () => {
  assert.throws(() => bk.parseBackup("not json"), /JSON/);
  assert.throws(() => bk.parseBackup('{"format":"wrong","version":1}'), /format/);
  assert.throws(() => bk.parseBackup(JSON.stringify({ format: "jobpilot-ai-config", version: 1, config: { version: 1 } })), /version/);
});

await test("parseBackup strips provider-level api keys", () => {
  const backup = bk.createBackup(config, []);
  backup.config.providers.openrouter.apiKey = "LEAK2";
  const parsed = bk.parseBackup(JSON.stringify(backup));
  assert.equal(parsed.config.providers.openrouter.apiKey, undefined);
});

const passed = results.filter((r) => r.passed).length;
fs.mkdirSync(path.join(__dirname, "results"), { recursive: true });
fs.writeFileSync(path.join(__dirname, "results/unit-ai-config.json"), JSON.stringify(results, null, 2));
console.log(`\n${passed}/${results.length} checks passed`);
process.exit(passed === results.length ? 0 : 1);
