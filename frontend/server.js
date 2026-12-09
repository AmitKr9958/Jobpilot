/* eslint-disable @typescript-eslint/no-require-imports */
/**
 * Production server for the statically prerendered app.
 *
 * Next's `headers()` are serialised at build time and middleware runs on the
 * Edge runtime (no filesystem), so the only reliable way to use build-time
 * script hashes is to set the CSP header here, after the post-build hash
 * generation step wrote `.next/csp-script-hashes.json`.
 *
 * No `'unsafe-inline'` for scripts, no `'unsafe-eval'`, no nonces.
 */
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const next = require("next");

const dir = __dirname;
const port = Number(process.env.PORT || 3000);
const hostname = process.env.HOSTNAME || "127.0.0.1";

function buildCsp() {
  let scriptHashes = [];
  try {
    const payload = JSON.parse(fs.readFileSync(path.join(dir, ".next", "csp-script-hashes.json"), "utf8"));
    scriptHashes = Array.isArray(payload.scriptHashes) ? payload.scriptHashes : [];
  } catch {
    console.warn("[csp] hash file missing; scripts will be blocked (run the build first)");
  }
  const apiOrigin = (
    process.env.NEXT_PUBLIC_API_URL ||
    (process.env.NODE_ENV !== "production" ? "http://127.0.0.1:8000" : "")
  )
    .trim()
    .replace(/\/+$/, "");
  const connect = [
    "'self'",
    apiOrigin,
    "http://127.0.0.1:11435",
    "http://localhost:11435",
  ]
    .filter(Boolean)
    .join(" ");
  return [
    "default-src 'self'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "object-src 'none'",
    "img-src 'self' data:",
    "font-src 'self' data:",
    "style-src 'self' 'unsafe-inline'",
    `script-src 'self' ${scriptHashes.join(" ")}`.trim(),
    `connect-src ${connect}`,
    "worker-src 'self' blob:",
  ].join("; ");
}

const csp = buildCsp();
const app = next({ dev: false, dir });
const handle = app.getRequestHandler();

app.prepare().then(() => {
  http
    .createServer((req, res) => {
      res.setHeader("Content-Security-Policy", csp);
      handle(req, res);
    })
    .listen(port, hostname, () => {
      console.log(`> Ready on http://${hostname}:${port} (script-src hashes: ${(csp.match(/sha256-/g) || []).length})`);
    });
});
