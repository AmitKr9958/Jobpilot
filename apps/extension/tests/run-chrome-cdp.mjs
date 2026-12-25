#!/usr/bin/env node
/**
 * Cross-platform runner for Chrome MV3 extension CDP E2E verification.
 * Serves synthetic ATS fixtures on :8765, launches the Playwright Chromium binary
 * (or CHROME_BIN when explicitly set) with --load-extension=dist, executes
 * tests/playwright-functional.mjs over CDP (:9224), and cleans up processes.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const extRoot = path.resolve(__dirname, "..");
const distDir = path.resolve(process.env.EXTENSION_DIR || path.join(extRoot, "dist"));
const fixturesDir = path.join(__dirname, "fixtures");
const port = Number(process.env.FIXTURE_PORT || 8765);
const cdpPort = Number(process.env.CDP_PORT || 9224);

function findChromeBinary() {
  if (process.env.CHROME_BIN && fs.existsSync(process.env.CHROME_BIN)) {
    return process.env.CHROME_BIN;
  }
  try {
    const pwExec = chromium.executablePath();
    if (pwExec && fs.existsSync(pwExec)) return pwExec;
  } catch { /* fall back to system Chrome */ }
  const candidates =
    process.platform === "win32"
      ? [
          "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
          "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
          path.join(os.homedir(), "AppData\\Local\\Google\\Chrome\\Application\\chrome.exe"),
        ]
      : [
          "/usr/bin/google-chrome",
          "/usr/bin/google-chrome-stable",
          "/usr/bin/chromium",
          "/usr/bin/chromium-browser",
        ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return null;
}

const chromeBin = findChromeBinary();
if (!chromeBin) {
  console.error("Google Chrome binary not found. Set CHROME_BIN.");
  process.exit(1);
}
if (!fs.existsSync(path.join(distDir, "manifest.json"))) {
  console.error(`Missing built extension manifest: ${path.join(distDir, "manifest.json")}`);
  process.exit(1);
}

const server = http.createServer((req, res) => {
  const urlPath = (req.url || "/").split("?")[0];
  const rel = urlPath === "/" ? "blank.html" : urlPath.replace(/^\/+/, "");
  const filePath = path.resolve(fixturesDir, rel);
  if (!filePath.startsWith(fixturesDir) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    res.writeHead(404);
    res.end("Not found");
    return;
  }
  res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  fs.createReadStream(filePath).pipe(res);
});

await new Promise((resolve) => server.listen(port, "127.0.0.1", resolve));
const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "jobpilot-chrome-prof-"));
const logPath = path.join(os.tmpdir(), `jobpilot-chrome-${Date.now()}.log`);
const reportPath = path.join(__dirname, "results", "playwright-functional.json");

const chromeArgs = [
  "--headless=new",
  "--no-sandbox",
  "--disable-dev-shm-usage",
  "--disable-gpu",
  "--disable-features=DisableLoadExtensionCommandLineSwitch",
  `--remote-debugging-port=${cdpPort}`,
  "--remote-allow-origins=*",
  `--user-data-dir=${profileDir}`,
  `--load-extension=${distDir}`,
  `--disable-extensions-except=${distDir}`,
  "--no-first-run",
  "--no-default-browser-check",
  "--enable-logging=stderr",
  "--v=0",
  `http://127.0.0.1:${port}/blank.html`,
];

const logFd = fs.openSync(logPath, "w");
const chromeProc = spawn(chromeBin, chromeArgs, { stdio: ["ignore", logFd, logFd], detached: false });

async function waitForCdp(timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const resp = await fetch(`http://127.0.0.1:${cdpPort}/json/version`);
      if (resp.ok) return true;
    } catch { /* wait */ }
    await new Promise((r) => setTimeout(r, 400));
  }
  return false;
}

let exitCode = 1;
const browserLabel = process.env.CHROME_BIN
  ? 'Explicit CHROME_BIN browser (see CHROME_BIN)'
  : 'Playwright bundled Chromium (Chrome-compatible)';
try {
  const ready = await waitForCdp();
  if (!ready) {
    console.error("Chrome CDP failed to start. Log:");
    console.error(fs.readFileSync(logPath, "utf8"));
  } else {
    exitCode = await new Promise((resolve) => {
      const child = spawn(process.execPath, [path.join(__dirname, "playwright-functional.mjs")], {
        cwd: extRoot,
        stdio: "inherit",
        env: {
          ...process.env,
          CHROME_FIXTURE_URL: `http://127.0.0.1:${port}`,
          CHROME_CDP_URL: `http://127.0.0.1:${cdpPort}`,
          CHROME_LAUNCH_LOG: logPath,
          CHROME_E2E_REPORT: reportPath,
          JOBPILOT_E2E_ENV: `${browserLabel} / MV3 extension / CDP-attached Playwright / fixture server :${port}`,
        },
      });
      child.on("exit", (code) => resolve(code ?? 1));
    });
  }
} finally {
  try { chromeProc.kill("SIGTERM"); } catch { /* ignore */ }
  fs.closeSync(logFd);
  await new Promise((r) => setTimeout(r, 400));
  try { server.close(); } catch { /* ignore */ }
  try { fs.rmSync(profileDir, { recursive: true, force: true }); } catch { /* ignore */ }
}

process.exit(exitCode);
