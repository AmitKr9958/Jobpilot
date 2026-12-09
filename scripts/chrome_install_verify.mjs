/**
 * Install the built MV3 extension into a dedicated Chrome profile and verify
 * it end-to-end in Google Chrome (never Edge).
 *
 * Chrome stable does not allow programmatic installation into an existing
 * profile (remote debugging is blocked on the default profile), so this uses a
 * dedicated profile under tmp/chrome-install-profile. The same dist/ folder can
 * be loaded manually into the user's normal profile via chrome://extensions.
 */
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const PROFILE = path.resolve("tmp", "chrome-install-profile");
const PORT = 9444;
const OUT = path.resolve("tmp", "chrome-install");
const DIST = path.resolve("apps", "extension", "dist");
fs.mkdirSync(OUT, { recursive: true });
fs.rmSync(PROFILE, { recursive: true, force: true });
fs.mkdirSync(PROFILE, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const evidence = { startedAt: new Date().toISOString() };
let child;

function launch() {
  const args = [
    `--user-data-dir=${PROFILE}`,
    `--remote-debugging-port=${PORT}`,
    "--enable-unsafe-extension-debugging",
    "--no-first-run",
    "--no-default-browser-check",
    "--headless=new",
    "--disable-gpu",
    "about:blank",
  ];
  return spawn(CHROME, args, { stdio: "ignore", detached: false });
}

async function waitForDevtools(timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${PORT}/json/version`);
      if (res.ok) return true;
    } catch {}
    await sleep(300);
  }
  throw new Error("Chrome DevTools endpoint did not start");
}

async function main() {
  child = launch();
  await waitForDevtools();
  const browser = await chromium.connectOverCDP(`http://127.0.0.1:${PORT}`);
  const context = browser.contexts()[0];
  const page = context.pages()[0] || (await context.newPage());

  // Extensions.loadUnpacked is a browser-level command; use the raw DevTools
  // WebSocket (Playwright page sessions reject it).
  const versionInfo = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json();
  const loaded = await new Promise((resolve, reject) => {
    const ws = new WebSocket(versionInfo.webSocketDebuggerUrl);
    const timer = setTimeout(() => reject(new Error("loadUnpacked timeout")), 20000);
    ws.onopen = () => ws.send(JSON.stringify({ id: 1, method: "Extensions.loadUnpacked", params: { path: DIST } }));
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.id === 1) {
        clearTimeout(timer);
        ws.close();
        if (message.error) reject(new Error(JSON.stringify(message.error)));
        else resolve(message.result);
      }
    };
    ws.onerror = (event) => reject(new Error(String(event)));
  });
  evidence.extensionId = loaded.id;
  evidence.manifestVersion = JSON.parse(fs.readFileSync(path.join(DIST, "manifest.json"), "utf8")).version;
  await sleep(1500);

  const extPage = await context.newPage();
  await extPage.goto(`chrome-extension://${loaded.id}/popup.html`, { waitUntil: "domcontentloaded" });
  await sleep(1200);
  evidence.popupText = (await extPage.locator("body").innerText().catch(() => "")).slice(0, 400);
  evidence.popupOk = /JobPilot/i.test(evidence.popupText);
  evidence.popupVersionOk = evidence.popupText.includes(evidence.manifestVersion);

  const targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  evidence.serviceWorker = targets.some((t) => t.type === "service_worker" && String(t.url).includes(loaded.id));

  // Backend connectivity from the extension's background context.
  evidence.backendHealth = await extPage
    .evaluate(async () => {
      try {
        const r = await fetch("http://127.0.0.1:8000/api/v1/health");
        return { status: r.status, body: await r.json() };
      } catch (error) {
        return { error: String(error) };
      }
    })
    .catch((error) => ({ error: String(error) }));

  // Open the actual application in Chrome.
  const app = await context.newPage();
  const response = await app.goto("http://127.0.0.1:3000/login", { waitUntil: "domcontentloaded", timeout: 30000 });
  evidence.appUrl = app.url();
  evidence.appStatus = response ? response.status() : 0;
  evidence.appTitle = await app.title();
  await app.screenshot({ path: path.join(OUT, "app-login.png") }).catch(() => {});

  await browser.close();
  child.kill();
  evidence.finishedAt = new Date().toISOString();
  evidence.verdict =
    evidence.popupOk && evidence.serviceWorker && evidence.backendHealth?.status === 200 && evidence.appStatus === 200
      ? "INSTALLED_AND_VERIFIED"
      : "FAILED";
  fs.writeFileSync(path.join(OUT, "evidence.json"), JSON.stringify(evidence, null, 2));
  console.log(JSON.stringify(evidence, null, 2));
  process.exit(evidence.verdict === "INSTALLED_AND_VERIFIED" ? 0 : 1);
}

main().catch((error) => {
  evidence.error = String(error);
  fs.writeFileSync(path.join(OUT, "evidence.json"), JSON.stringify(evidence, null, 2));
  console.error("INSTALL_FAILED", error);
  if (child) child.kill();
  process.exit(1);
});
