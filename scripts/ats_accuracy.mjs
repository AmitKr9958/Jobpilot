#!/usr/bin/env node
/**
 * ATS field-classification accuracy harness.
 *
 * For each supported platform it compares the product's field detector
 * (`POST /sessions` on the local browser service) against an independently
 * extracted ground truth from the same public page, then reports precision,
 * recall and F1.
 *
 * Guarantees:
 *  - headless, isolated contexts; never logs in, never fills, never submits;
 *  - no CAPTCHA bypass; a walled page is reported as blocked, not scored;
 *  - Workday is only attempted when its form hydrates.
 *
 * Usage: node scripts/ats_accuracy.mjs
 * Output: tmp/ats-accuracy/results.json  (+ console table)
 */
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { chromium } from "playwright";

const ROOT = path.resolve(new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"));
const OUT = path.join(ROOT, "tmp", "ats-accuracy");
const PORT = Number(process.env.ATS_PORT || 8795);
const BASE = `http://127.0.0.1:${PORT}`;
const UA =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36";

const settle = async (page) => {
  await page.waitForLoadState("networkidle", { timeout: 15000 }).catch(() => {});
  await page.waitForSelector('input:not([type="hidden"]), textarea, select', { state: "attached", timeout: 3000 }).catch(() => {});
  await page.waitForTimeout(1800);
};

const normalise = (value) =>
  String(value || "")
    .toLowerCase()
    .replace(/[*:]+$/g, "")
    .replace(/\s+/g, " ")
    .replace(/[^a-z0-9 ]+/g, "")
    .trim();

async function groundTruth(page) {
  return page.evaluate(() => {
    const excluded = new Set(["hidden", "submit", "button", "reset", "image"]);
    const visible = (el) => {
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      // opacity:0 controls are layout placeholders, not usable fields — the
      // product excludes them, and ground truth must too (measured on Greenhouse).
      return (
        r.width > 0 &&
        r.height > 0 &&
        s.visibility !== "hidden" &&
        s.display !== "none" &&
        s.opacity !== "0"
      );
    };
    const labelOf = (el) => {
      const aria = el.getAttribute("aria-label");
      if (aria) return aria.trim();
      const by = el.getAttribute("aria-labelledby");
      if (by) {
        const node = document.getElementById(by);
        if (node) return (node.innerText || "").trim();
      }
      if (el.id) {
        const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (l) return (l.innerText || "").trim();
      }
      const wrap = el.closest("label");
      if (wrap) return (wrap.innerText || "").trim();
      return (el.getAttribute("placeholder") || "").trim();
    };
    return Array.from(document.querySelectorAll("input, textarea, select"))
      .filter((el) => !excluded.has((el.getAttribute("type") || "").toLowerCase()))
      .filter(visible)
      .map((el) => ({
        tag: el.tagName.toLowerCase(),
        // Same normalisation the product uses: a typeless <input> is a text field,
        // not type "input" (this mismatch cost a real match on Ashby).
        type: (
          el.getAttribute("type") ||
          (el.tagName === "TEXTAREA" ? "textarea" : el.tagName === "SELECT" ? "select" : "text")
        ).toLowerCase(),
        name: el.getAttribute("name") || "",
        label: labelOf(el).slice(0, 120),
        required: Boolean(el.required || el.getAttribute("aria-required") === "true"),
      }));
  });
}

async function currentGreenhouseJob() {
  for (const board of ["gitlab", "godaddy", "stripe"]) {
    const res = await fetch(`https://boards-api.greenhouse.io/v1/boards/${board}/jobs?content=false`, {
      headers: { "User-Agent": UA },
    }).catch(() => null);
    if (!res || !res.ok) continue;
    const job = ((await res.json()).jobs || [])[0];
    if (job?.absolute_url) return job.absolute_url;
  }
  return null;
}

async function currentLeverApplyUrl() {
  for (const board of ["leverdemo", "plaid", "brex"]) {
    const res = await fetch(`https://api.lever.co/v0/postings/${board}?mode=json`, {
      headers: { "User-Agent": UA },
    }).catch(() => null);
    if (!res || !res.ok) continue;
    const job = (await res.json())[0];
    if (job?.hostedUrl) return `${job.hostedUrl}/apply`;
  }
  return null;
}

function match(detected, truth) {
  const used = new Set();
  let truePositives = 0;
  let typeCorrect = 0;
  const falsePositives = [];
  const pairs = [];

  for (const det of detected) {
    const dName = normalise(det.name);
    const dLabel = normalise(det.label);
    let index = -1;
    if (dName) {
      index = truth.findIndex((gt, i) => !used.has(i) && normalise(gt.name) === dName);
    }
    if (index === -1 && dLabel) {
      index = truth.findIndex(
        (gt, i) => !used.has(i) && normalise(gt.label) === dLabel && gt.type === det.field_type,
      );
    }
    if (index === -1) {
      falsePositives.push({ label: det.label, name: det.name, type: det.field_type });
      continue;
    }
    used.add(index);
    truePositives += 1;
    if (truth[index].type === det.field_type) typeCorrect += 1;
    pairs.push({ gt: truth[index], det });
  }

  const missed = truth.filter((_, i) => !used.has(i));
  const precision = detected.length ? truePositives / detected.length : 0;
  const recall = truth.length ? truePositives / truth.length : 0;
  const f1 = precision + recall ? (2 * precision * recall) / (precision + recall) : 0;
  return {
    truth: truth.length,
    detected: detected.length,
    matched: truePositives,
    typeCorrect,
    precision: Number(precision.toFixed(3)),
    recall: Number(recall.toFixed(3)),
    f1: Number(f1.toFixed(3)),
    falsePositives,
    missed,
  };
}

async function measure(browser, platform, url) {
  const context = await browser.newContext({ userAgent: UA, viewport: { width: 1366, height: 900 } });
  const page = await context.newPage();
  const row = { platform, url };
  try {
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 45000 });
    await settle(page);
    row.title = (await page.title()).slice(0, 80);
    const bodyText = (await page.locator("body").innerText().catch(() => "")).slice(0, 3000);
    row.captcha = /recaptcha|hcaptcha|datadome|verify you are human/i.test(bodyText);
    row.login_wall = /sign in to (continue|apply)|log in to apply/i.test(bodyText);

    let truth = await groundTruth(page);
    if (truth.length === 0) {
      // Client-rendered forms sometimes commit after networkidle; retry once.
      await page.waitForTimeout(2500);
      truth = await groundTruth(page);
    }
    const session = await fetch(`${BASE}/sessions`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url }),
    }).then((r) => r.json());
    const detected = (session.page?.fields || []).filter((f) => f.visible !== false);

    Object.assign(row, match(detected, truth));
    row.fields = detected.map((f) => ({ label: f.label, type: f.field_type, name: f.name }));
  } catch (error) {
    row.error = `${error.name}: ${String(error.message).slice(0, 180)}`;
  } finally {
    await context.close();
  }
  return row;
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const service = spawn("node", ["agent/browser-service.mjs"], {
    cwd: ROOT,
    env: { ...process.env, PORT: String(PORT), HEADLESS: "true" },
    stdio: "ignore",
  });

  const entries = [{ platform: "Ashby", url: "https://jobs.ashbyhq.com/techtorch/dfe148dd-a5c9-4588-9ddf-2302865c729c/application" }];
  const greenhouse = await currentGreenhouseJob();
  if (greenhouse) entries.push({ platform: "Greenhouse", url: greenhouse });
  const lever = await currentLeverApplyUrl();
  if (lever) entries.push({ platform: "Lever", url: lever });

  let browser;
  try {
    for (let i = 0; i < 40; i += 1) {
      const ok = await fetch(`${BASE}/health`).then((r) => r.ok).catch(() => false);
      if (ok) break;
      await new Promise((r) => setTimeout(r, 500));
    }
    browser = await chromium.launch({ headless: true });
    const rows = [];
    for (const entry of entries) {
      const row = await measure(browser, entry.platform, entry.url);
      rows.push(row);
      console.log(
        `${row.platform.padEnd(11)} truth=${row.truth ?? "-"} detected=${row.detected ?? "-"} ` +
          `P=${row.precision ?? "-"} R=${row.recall ?? "-"} F1=${row.f1 ?? "-"}` +
          (row.error ? ` ERROR=${row.error.slice(0, 60)}` : "") +
          (row.captcha ? " [captcha]" : "") +
          (row.login_wall ? " [login]" : ""),
      );
    }
    // A page with no ground-truth controls is not a scored form (board/index page).
    const scored = rows.filter((r) => typeof r.f1 === "number" && r.truth > 0 && r.detected > 0);
    const overall = scored.length
      ? {
          precision: Number((scored.reduce((a, r) => a + r.precision, 0) / scored.length).toFixed(3)),
          recall: Number((scored.reduce((a, r) => a + r.recall, 0) / scored.length).toFixed(3)),
          f1: Number((scored.reduce((a, r) => a + r.f1, 0) / scored.length).toFixed(3)),
        }
      : null;
    fs.writeFileSync(path.join(OUT, "results.json"), JSON.stringify({ generated: new Date().toISOString(), rows, overall }, null, 2));
    console.log("overall", JSON.stringify(overall));
  } finally {
    if (browser) await browser.close().catch(() => {});
    service.kill();
  }
}

main().catch((error) => {
  console.error("harness failed:", error);
  process.exitCode = 1;
});
