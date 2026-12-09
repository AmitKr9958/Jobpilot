/**
 * Post-build step: collect SHA-256 hashes of every inline <script> in the
 * prerendered HTML so the CSP can allow exactly those scripts without
 * `'unsafe-inline'` (and without a per-request nonce, which static pages
 * cannot carry).
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const appDir = path.join(root, ".next", "server", "app");

function walk(dir, out) {
  if (!fs.existsSync(dir)) return;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (entry.name.endsWith(".html")) out.push(full);
  }
}

const files = [];
walk(appDir, files);

const hashes = new Set();
const scriptPattern = /<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi;
for (const file of files) {
  const html = fs.readFileSync(file, "utf8");
  let match;
  while ((match = scriptPattern.exec(html)) !== null) {
    const content = match[1];
    if (!content || !content.trim()) continue;
    hashes.add(`'sha256-${crypto.createHash("sha256").update(content, "utf8").digest("base64")}'`);
  }
}

const payload = {
  generatedAt: new Date().toISOString(),
  htmlFiles: files.length,
  scriptHashes: [...hashes].sort(),
};
fs.writeFileSync(path.join(root, ".next", "csp-script-hashes.json"), JSON.stringify(payload, null, 2));
console.log(`csp hashes: ${payload.scriptHashes.length} inline script(s) across ${files.length} html file(s)`);
