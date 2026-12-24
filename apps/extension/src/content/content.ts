/**
 * Content script for job page detection and data extraction
 *
 * This script runs on all web pages and detects job postings,
 * extracts relevant data, and communicates with the background
 * service worker.
 */

import { detectJobPosting, extractJobMetadata } from "../lib/job-detection";
import { sendMessageToBackground } from "../lib/messaging";
import { detectFormFields, applyFieldMappings } from "../lib/form-fields";
import { scanFields, applyUniversalMappings, inaccessibleFrames, allRoots } from "../lib/form-engine";
import { detectPageContext, watchSPA } from "../lib/page-detector";
import { matchedAdapters } from "../lib/ats-adapters";
import { detectFormSteps, getNextAutofillAction } from "../lib/step-detector";
import { parseResume } from "../lib/resume-parser";
import { isCareerPage, detectCareerPageAndJobs, extractJobListings, runCareerPageWorkflow, showConfirmationDialog } from "../lib/career-page-navigator";

// Register content script entry point with Chrome
console.log("[JobPilot Pro] Content script loaded");

// Track the last reported URL to avoid duplicate detection from the observer.
// Declared before processJobDetection() is first invoked to avoid a TDZ error.
let lastReportedUrl = "";

// Detect job postings on page load
const readyState = document.readyState;
if (readyState === "complete" || readyState === "interactive") {
  processJobDetection();
} else {
  document.addEventListener("DOMContentLoaded", processJobDetection);
}

// Also check for DOM mutations (dynamic content)
let fieldRescanTimer: ReturnType<typeof setTimeout> | null = null;
function scheduleFieldRescan() {
  if (fieldRescanTimer) clearTimeout(fieldRescanTimer);
  fieldRescanTimer = setTimeout(() => {
    try {
      detectFormFields(document);
      scanFields(document); // tag Shadow DOM / iframe fields with stable IDs
    } catch { /* ignore transient DOM states */ }
  }, 350);
}

// SPA navigation: re-run detection when the route changes without a reload.
watchSPA(() => {
  lastReportedUrl = "";
  processJobDetection();
  scheduleFieldRescan();
});

const observer = new MutationObserver((mutations) => {
  const hasRelevantMutation = mutations.some(
    (m) => m.type === "childList" && (m.addedNodes.length > 0 || m.removedNodes.length > 0)
  );
  if (!hasRelevantMutation) return;
  processJobDetection();
  scheduleFieldRescan();
});

if (document.body) {
  observer.observe(document.body, {
    childList: true,
    subtree: true,
  });
}

/**
 * Process job detection on the current page
 */
async function processJobDetection(): Promise<void> {
  try {
    // Report a page at most once — the MutationObserver fires constantly.
    if (window.location.href === lastReportedUrl) return;
    // Check if this is a job page
    const isJobPage = await detectJobPosting();

    if (isJobPage) {
      // Extract job metadata
      const jobMetadata = await extractJobMetadata();

      if (jobMetadata) {
        lastReportedUrl = window.location.href;
        // Send detected job data to background
        await sendMessageToBackground({
          type: "JOB_DETECTED",
          data: {
            ...jobMetadata,
            detectedAt: new Date().toISOString(),
          },
        });

        console.log("[JobPilot Pro] Job detected and sent to background");
      }
    }
  } catch (error) {
    console.error("[JobPilot Pro] Detection error:", error);
  }
}

// Listen for messages from the background service worker
chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.type === "JOBPILOT_DETECT") {
    detectJobPosting()
      .then(async (isJobPage: boolean) => {
        if (!isJobPage) return { type: "JOB_DETECTED", data: null, detected: false };
        const data = await extractJobMetadata();
        return { type: "JOB_DETECTED", data, detected: !!data };
      })
      .then((result: any) => {
        sendResponse({ ...result, success: result.detected });
      })
      .catch((error: any) => {
        console.error("[JobPilot Pro] Detection error:", error);
        sendResponse({
          type: "ERROR",
          error: error.message,
          detected: false,
          success: false,
        });
      });
    return true;
  }

  if (message.type === "JOBPILOT_DETECT_FIELDS") {
    try {
      const fields = detectFormFields(document);
      sendResponse({ type: "FIELDS_DETECTED", data: fields, success: true });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "JOBPILOT_AUTOFILL") {
    try {
      const result = applyFieldMappings(message.mappings || [], document);
      sendResponse({ type: "AUTOFILL_COMPLETE", ...result });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "JOBPILOT_PAGE_CONTEXT") {
    try {
      const detection = detectPageContext(document, location.href);
      const adapters = matchedAdapters({
        url: location.href,
        title: document.title,
        bodyText: document.body?.innerText || "",
      }).map((a) => ({
        id: a.id,
        label: a.label,
        supportLevel: a.supportLevel,
        limitations: a.limitations,
      }));
      const primaryAdapter = adapters.find((a) => a.id !== "generic") || adapters[0] || null;
      const fields = scanFields(document);
      sendResponse({
        type: "PAGE_CONTEXT",
        success: true,
        data: {
          ...detection,
          adapter: primaryAdapter,
          adapters,
          inaccessibleFrames: inaccessibleFrames(document),
          stepInfo: detectFormSteps(document),
          fieldCount: fields.length,
          needsReview: fields.filter((f) => f.needsApproval).length,
          highConfidence: fields.filter((f) => f.confidence >= 0.8).length,
        },
      });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "JOBPILOT_SCAN_FIELDS") {
    try {
      const fields = scanFields(document);
      sendResponse({
        type: "FIELDS_SCANNED",
        success: true,
        data: fields,
        fields,
        inaccessibleFrames: inaccessibleFrames(document),
      });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "JOBPILOT_UNIVERSAL_AUTOFILL") {
    try {
      const result = applyUniversalMappings(message.mappings || [], {
        overwrite: message.overwrite === true,
        allowSensitive: message.allowSensitive === true,
        allowSensitiveFields: Array.isArray(message.allowSensitiveFields)
          ? message.allowSensitiveFields
          : undefined,
      });
      sendResponse({ type: "UNIVERSAL_AUTOFILL_COMPLETE", ...result });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "JOBPILOT_GET_PROFILE") {
    // Fetch profile from local storage only (no cross-device sync of PII)
    chrome.storage.local.get(["profile"], (result) => {
      sendResponse({
        type: "PROFILE_FETCHED",
        profile: result.profile || null,
      });
    });
    return true;
  }

  if (message.type === "STEP_DETECT_INTERNAL") {
    try {
      scanFields(document);
      const stepResult = detectFormSteps(document);
      sendResponse({ type: "STEP_DETECT_RESULT", success: true, data: stepResult });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "STEP_ADVANCE_INTERNAL") {
    try {
      const stepResult = detectFormSteps(document);
      const nextAction = getNextAutofillAction(stepResult);
      const nextSel = nextAction.step?.nextSelectors?.[0];
      if (!nextSel || nextAction.action !== "next") {
        sendResponse({
          type: "STEP_ADVANCE_RESULT",
          success: false,
          reason: nextAction.action === "submit"
            ? "Final submit requires deliberate human review and click."
            : nextAction.action === "fill" && nextAction.missingRequired.length > 0
              ? `${nextAction.missingRequired.length} required field(s) remain unfilled on this step.`
              : "No safe Next/Continue button detected.",
        });
        return true;
      }
      let btn: HTMLElement | null = null;
      for (const { node } of allRoots(document)) {
        const candidate = node.querySelector(nextSel) as HTMLElement | null;
        if (candidate) {
          btn = candidate;
          break;
        }
      }
      if (!btn) {
        sendResponse({ type: "STEP_ADVANCE_RESULT", success: false, reason: "Next button no longer in DOM." });
        return true;
      }
      const btnSignal = [
        btn.textContent || "",
        btn.getAttribute("value") || "",
        btn.getAttribute("aria-label") || "",
        btn.getAttribute("data-testid") || "",
        btn.getAttribute("data-automation-id") || "",
      ].join(" ");
      if (/\b(submit|apply\s+now|send\s+application|complete\s+application)\b/i.test(btnSignal)) {
        sendResponse({
          type: "STEP_ADVANCE_RESULT",
          success: false,
          reason: "Blocked clicking submit button automatically.",
        });
        return true;
      }
      btn.click();
      sendResponse({ type: "STEP_ADVANCE_RESULT", success: true, selector: nextSel });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "RESUME_PARSE_INTERNAL") {
    try {
      const rawText = typeof message.fileData === "string"
        ? message.fileData
        : String(message.fileData?.text || "");
      const parsed = parseResume(rawText);
      sendResponse({ type: "RESUME_PARSED", success: true, data: parsed });
    } catch (error: any) {
      sendResponse({ type: "ERROR", error: error.message, success: false });
    }
    return true;
  }

  if (message.type === "JOBPILOT_GET_RESUMES") {
    chrome.storage.local.get(["resumes"], (result) => {
      sendResponse({
        type: "RESUMES_FETCHED",
        resumes: result.resumes || [],
      });
    });
    return true;
  }

  if (message.type === "JOBPILOT_DETECT_CAREER_PAGE") {
    detectCareerPageAndJobs()
      .then((result: any) => {
        sendResponse({ type: "CAREER_PAGE_DETECTED", success: true, data: result });
      })
      .catch((error: any) => {
        sendResponse({ type: "ERROR", error: error.message, success: false });
      });
    return true;
  }

  if (message.type === "JOBPILOT_EXTRACT_JOBS") {
    extractJobListings()
      .then((result: any) => {
        sendResponse({ type: "JOBS_EXTRACTED", success: true, data: result });
      })
      .catch((error: any) => {
        sendResponse({ type: "ERROR", error: error.message, success: false });
      });
    return true;
  }

  if (message.type === "JOBPILOT_RUN_WORKFLOW") {
    console.log("[JobPilot Pro] Content: Received JOBPILOT_RUN_WORKFLOW message");
    runCareerPageWorkflow(message.config)
      .then((result: any) => {
        console.log("[JobPilot Pro] Content: runCareerPageWorkflow completed:", result);
        sendResponse({ type: "WORKFLOW_COMPLETE", success: true, data: result });
      })
      .catch((error: any) => {
        console.error("[JobPilot Pro] Content: runCareerPageWorkflow error:", error);
        sendResponse({ type: "ERROR", error: error.message, success: false });
      });
    return true;
  }

  return false;
});

// ── Secure Frontend <-> Extension Bridge (exact origin allowlisting) ─────────
const DEFAULT_BRIDGE_ORIGINS = [
  "http://localhost:3000",
  "http://127.0.0.1:3000",
  "http://127.0.0.1:8765",
  "http://localhost:8765",
];

async function isBridgeOriginAllowed(origin: string): Promise<boolean> {
  if (!origin) return false;
  const norm = origin.replace(/\/+$/, "");
  if (DEFAULT_BRIDGE_ORIGINS.includes(norm)) return true;
  const stored: any = await new Promise((resolve) =>
    chrome.storage.local.get(["bridge_allowed_origins"], resolve),
  );
  const custom: string[] = Array.isArray(stored?.bridge_allowed_origins)
    ? stored.bridge_allowed_origins
    : [];
  return custom.map((o) => String(o).replace(/\/+$/, "")).includes(norm);
}

window.addEventListener("message", async (event: MessageEvent) => {
  if (event.source !== window) return;
  const data = event.data;
  if (!data || typeof data !== "object" || data.channel !== "JOBPILOT_EXTENSION_BRIDGE") return;
  if (data.direction !== "page_to_extension" || typeof data.requestId !== "string") return;
  const allowed = await isBridgeOriginAllowed(event.origin);
  if (!allowed) {
    console.log("[JobPilot Pro] Bridge: origin not allowed:", event.origin);
    return;
  }

  const action = String(data.action || "");
  console.log("[JobPilot Pro] Bridge: received action:", action, "requestId:", data.requestId, "origin:", event.origin);
  if (!["PING", "AI_STATUS", "AI_CHAT", "RUN_WORKFLOW"].includes(action)) {
    window.postMessage(
      {
        channel: "JOBPILOT_EXTENSION_BRIDGE",
        direction: "extension_to_page",
        requestId: data.requestId,
        ok: false,
        error: "Unsupported bridge action",
      },
      event.origin,
    );
    return;
  }

  try {
    const resp: any = await sendMessageToBackground({
      type: `JOBPILOT_BRIDGE_${action}`,
      payload: data.payload || {},
      pageOrigin: event.origin,
    });
    window.postMessage(
      {
        channel: "JOBPILOT_EXTENSION_BRIDGE",
        direction: "extension_to_page",
        requestId: data.requestId,
        ok: !!resp?.success,
        data: resp?.data ?? null,
        error: resp?.error ?? null,
      },
      event.origin,
    );
  } catch (err: any) {
    window.postMessage(
      {
        channel: "JOBPILOT_EXTENSION_BRIDGE",
        direction: "extension_to_page",
        requestId: data.requestId,
        ok: false,
        error: err?.message || "Extension bridge failed",
      },
      event.origin,
    );
  }
});

// Expose helpers for popup/side panel
// These are also exposed on window so they can be called from page context
// (e.g., for functional verification), since chrome.runtime is not available
// in the page context when using browser.newContext() for MV3 extensions.
(window as any).processJobDetection = processJobDetection;
(window as any).detectJobPosting = detectJobPosting;
(window as any).extractJobMetadata = extractJobMetadata;
(window as any).detectFormFields = detectFormFields;
(window as any).applyFieldMappings = applyFieldMappings;
(window as any).scanFields = scanFields;
(window as any).applyUniversalMappings = applyUniversalMappings;
(window as any).detectPageContext = detectPageContext;
(window as any).isCareerPage = isCareerPage;
(window as any).detectCareerPageAndJobs = detectCareerPageAndJobs;
(window as any).extractJobListings = extractJobListings;
(window as any).runCareerPageWorkflow = runCareerPageWorkflow;
(window as any).showConfirmationDialog = showConfirmationDialog;


export {
  processJobDetection,
  detectJobPosting,
  extractJobMetadata,
  detectFormFields,
  applyFieldMappings,
  scanFields,
  applyUniversalMappings,
  detectPageContext,
  isCareerPage,
  detectCareerPageAndJobs,
  extractJobListings,
  runCareerPageWorkflow,
  showConfirmationDialog,
};
