/**
 * Background Service Worker for AI JobPilot Pro
 *
 * Handles:
 * - Message routing between popup, side panel, and content scripts
 * - Job detection coordination
 * - AI answer generation
 * - Backend communication
 * - Context menu management
 */

import { generateAIAnswer } from "../lib/ai-client";
import { storeJob, storeApplication, getJobById, exportLocalUserData, clearStorage } from "../lib/storage";
import { FormField, FieldMapping } from "../lib/form-fields";
import { sendMessageToContent } from "../lib/messaging";
import {
  PROVIDERS, discoverModels, getProvider, friendlyError, classifyAIError,
} from "../lib/providers";
import {
  defaultConfig, getAIConfig, saveAIConfig, getUsage, summarizeUsage, generateWithRouter,
  resolveTarget, TASKS, type Task, type AIConfig,
} from "../lib/ai-router";
import { listCredentialMeta, putCredential, deleteCredential, getCredential, redactSecrets, getAllCredentialsForRedaction } from "../lib/credentials";
import { valueForProfile, validateValue, classifyField } from "../lib/field-classifier";
import { getWorkflow, saveWorkflow, authorizeFinalSubmit, resetWorkflow, newWorkflow } from "../lib/workflow";
import { parseResume, parseResumeFile } from "../lib/resume-parser";
import { getProfile as getProfileManager, saveProfile as saveProfileManager, updateProfileSection, addExperience, updateExperience, removeExperience, addEducation, addSkill, addCertification, addProject, addAchievement, addApprovedAnswer, findApprovedAnswer, incrementAnswerUsage, addResumeMetadata, updateResumeMetadata, getMasterResume, getProfileForAutofill } from "../lib/profile-manager";
import { upsertAnswer, findAnswer, getSuggestedAnswer, editAnswer, deleteAnswer, getAnswerLibrary, getAnswersByCategory, exportAnswerLibrary, importAnswerLibrary, getAnswerStats } from "../lib/answer-library";
import { createApplication, isDuplicateApplication, updateApplicationStatus, addApplicationNote, addFollowUp, completeFollowUp, addInterviewRound, updateInterviewRound, setOfferDetails, getApplication, getApplications, getApplicationsByStatus, getUpcomingFollowUps, getApplicationStats, exportApplications, importApplications, deleteApplication } from "../lib/application-tracker";
import { detectFormSteps, getNextAutofillAction } from "../lib/step-detector";
import { isV2Message, handleV2Message } from "./v2-handlers";
import { isAIConfigMessage, handleAIConfigMessage, hydrateCustomProviders } from "./ai-config-handlers";

console.log("[JobPilot Pro] Background service worker loaded");

// Load user-defined AI providers before any generation request is routed.
hydrateCustomProviders().catch(() => {});

function isExtensionUiSender(sender: chrome.runtime.MessageSender): boolean {
  return sender?.url?.startsWith(`chrome-extension://${chrome.runtime.id}/`) === true;
}

function assertSafeBackendUrl(rawUrl: string): string {
  const cleaned = String(rawUrl || "").trim().replace(/\/+$/, "");
  const parsed = new URL(cleaned);
  if (parsed.username || parsed.password) {
    throw new Error("Endpoint URL must not embed credentials.");
  }
  const host = parsed.hostname.toLowerCase();
  const isLoopback = ["localhost", "127.0.0.1", "::1", "[::1]"].includes(host);
  if (parsed.protocol !== "https:" && !(parsed.protocol === "http:" && isLoopback)) {
    throw new Error("Backend URL must use HTTPS (plain HTTP is allowed only for localhost).");
  }
  return cleaned;
}

const PRIVILEGED_V2_UI_TYPES = new Set(["V3_JOB_CLEAR", "V3_JOB_DELETE"]);

// ─── Message Handler ───
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  console.log("[JobPilot Pro] Message received:", message.type);

  // User-controlled AI configuration — privileged to extension UI origins only.
  if (isAIConfigMessage(message.type)) {
    if (!isExtensionUiSender(sender)) {
      sendResponse({ ok: false, success: false, error: "Forbidden: AI configuration requires extension UI origin." });
      return true;
    }
    handleAIConfigMessage(message, sendResponse);
    return true;
  }

  // v2.0 Command Center engines — additive, no v1 behaviour changed.
  if (isV2Message(message.type)) {
    if (PRIVILEGED_V2_UI_TYPES.has(message.type) && !isExtensionUiSender(sender)) {
      sendResponse({ type: "ERROR", success: false, error: "Forbidden: privileged storage action requires extension UI origin." });
      return true;
    }
    handleV2Message(message, sendResponse);
    return true;
  }

  switch (message.type) {
    case "JOBPILOT_DETECT":
      handleDetectJob(message, sender, sendResponse);
      return true; // Async response

    case "JOBPILOT_ANSWER_QUESTION":
      handleAnswerQuestion(message, sendResponse);
      return true; // Async response

    case "JOB_DETECTED":
      // Content script auto-detection result — persist it.
      handleContentDetectedJob(message, sendResponse);
      return true;

    case "JOBPILOT_DETECT_FIELDS":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_AUTOFILL":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_AUTOFILL_REQUEST":
      handleAutoFillRequest(message, sendResponse);
      return true;

    case "JOBPILOT_SET_JOB":
      handleSetJob(message, sendResponse);
      return true;

    case "JOBPILOT_SET_FIELD_MAPPINGS":
      handleSetFieldMappings(message, sendResponse);
      return true;

    case "JOBPILOT_GET_JOB":
      handleGetJob(message, sendResponse);
      return true; // async handler

    case "JOBPILOT_GET_ALL_JOBS":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: requires extension UI origin." });
        return true;
      }
      handleGetAllJobs(message, sendResponse);
      return true; // async handler

    case "JOBPILOT_GET_APPLICATIONS":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: requires extension UI origin." });
        return true;
      }
      handleGetApplications(message, sendResponse);
      return true; // async handler

    case "JOBPILOT_STORE_JOB":
      handleStoreJob(message, sendResponse);
      return true; // async handler

    case "JOBPILOT_STORE_APPLICATION":
      handleStoreApplication(message, sendResponse);
      return true; // async handler

    // ── Universal detection / autofill ────────────────────────────────────
    case "JOBPILOT_PAGE_CONTEXT":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_SCAN_FIELDS":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_UNIVERSAL_AUTOFILL":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_MAP_FIELDS":
      handleMapFields(message, sendResponse);
      return true;

    case "JOBPILOT_DETECT_CAREER_PAGE":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_EXTRACT_JOBS":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_RUN_WORKFLOW":
      forwardToContent(message, sendResponse);
      return true;

    case "JOBPILOT_WORKFLOW_GET":
      handleWorkflowGet(sendResponse);
      return true;

    case "JOBPILOT_WORKFLOW_SAVE":
      handleWorkflowSave(message, sendResponse);
      return true;

    case "JOBPILOT_WORKFLOW_AUTHORIZE_SUBMIT":
      handleAuthorizeSubmit(message, sender, sendResponse);
      return true;

    case "JOBPILOT_DATA_EXPORT":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: data export requires extension UI origin." });
        return true;
      }
      exportLocalUserData()
        .then((data) => sendResponse({ type: "DATA_EXPORTED", success: true, data }))
        .catch((error) => sendResponse({ type: "ERROR", success: false, error: String(error) }));
      return true;

    case "JOBPILOT_DATA_DELETE":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: data delete requires extension UI origin." });
        return true;
      }
      clearStorage()
        .then(() => sendResponse({ type: "DATA_DELETED", success: true }))
        .catch((error) => sendResponse({ type: "ERROR", success: false, error: String(error) }));
      return true;

    // ── AI Model Manager ──────────────────────────────────────────────────
    case "AI_GET_STATE":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: AI state requires extension UI origin." });
        return true;
      }
      handleAIGetState(message, sendResponse);
      return true;

    case "AI_SAVE_CONFIG":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: AI config changes require extension UI origin." });
        return true;
      }
      handleAISaveConfig(message, sendResponse);
      return true;

    case "AI_SET_CREDENTIAL":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: credential writes require extension UI origin." });
        return true;
      }
      handleAISetCredential(message, sendResponse);
      return true;

    case "AI_DELETE_CREDENTIAL":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: credential deletes require extension UI origin." });
        return true;
      }
      handleAIDeleteCredential(message, sendResponse);
      return true;

    case "AI_DISCOVER_MODELS":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: model discovery requires extension UI origin." });
        return true;
      }
      handleAIDiscoverModels(message, sendResponse);
      return true;

    case "AI_TEST_CONNECTION":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: connection tests require extension UI origin." });
        return true;
      }
      handleAITestConnection(message, sendResponse);
      return true;

    case "AI_GENERATE":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: direct AI generation requires extension UI origin." });
        return true;
      }
      handleAIGenerate(message, sendResponse);
      return true;

    case "AI_GET_USAGE":
      handleAIUsage(sendResponse);
      return true;

    case "JOBPILOT_SYNC_WITH_BACKEND":
      if (!isExtensionUiSender(sender)) {
        sendResponse({ type: "ERROR", success: false, error: "Forbidden: backend sync requires extension UI origin." });
        return true;
      }
      handleSyncWithBackend(message, sendResponse);
      return true; // Async response

    case "JOBPILOT_BRIDGE_PING":
      sendResponse({ success: true, data: { extensionId: chrome.runtime.id, version: chrome.runtime.getManifest().version } });
      return true;

    case "JOBPILOT_BRIDGE_AI_STATUS":
      handleBridgeAIStatus(sendResponse);
      return true;

    case "JOBPILOT_BRIDGE_AI_CHAT":
      handleBridgeAIChat(message, sendResponse);
      return true;

    case "JOBPILOT_BRIDGE_RUN_WORKFLOW":
      handleBridgeRunWorkflow(message, sendResponse);
      return true;

        // ── Resume Intelligence ────────────────────────────────────────────────
        case "RESUME_PARSE":
          handleResumeParse(message, sendResponse);
          return true;

        case "RESUME_GENERATE":
          handleResumeGenerate(message, sendResponse);
          return true;

        case "RESUME_EXPORT":
          handleResumeExport(message, sendResponse);
          return true;

        // ── Profile Manager ────────────────────────────────────────────────────
        case "PROFILE_GET":
          handleProfileGet(sendResponse);
          return true;

        case "PROFILE_UPDATE":
          handleProfileUpdate(message, sendResponse);
          return true;

        case "PROFILE_ADD_EXPERIENCE":
          handleProfileAddExperience(message, sendResponse);
          return true;

        case "PROFILE_UPDATE_EXPERIENCE":
          handleProfileUpdateExperience(message, sendResponse);
          return true;

        case "PROFILE_REMOVE_EXPERIENCE":
          handleProfileRemoveExperience(message, sendResponse);
          return true;

        case "PROFILE_ADD_EDUCATION":
          handleProfileAddEducation(message, sendResponse);
          return true;

        case "PROFILE_ADD_SKILL":
          handleProfileAddSkill(message, sendResponse);
          return true;

        case "PROFILE_ADD_CERTIFICATION":
          handleProfileAddCertification(message, sendResponse);
          return true;

        case "PROFILE_ADD_PROJECT":
          handleProfileAddProject(message, sendResponse);
          return true;

        case "PROFILE_ADD_ACHIEVEMENT":
          handleProfileAddAchievement(message, sendResponse);
          return true;

        case "PROFILE_GET_AUTOFILL":
          handleProfileGetAutofill(sendResponse);
          return true;

        case "PROFILE_EXPORT":
          if (!isExtensionUiSender(sender)) {
            sendResponse({ type: "ERROR", success: false, error: "Forbidden: export requires extension UI origin." });
            return true;
          }
          handleProfileExport(sendResponse);
          return true;

        case "PROFILE_IMPORT":
          if (!isExtensionUiSender(sender)) {
            sendResponse({ type: "ERROR", success: false, error: "Forbidden: import requires extension UI origin." });
            return true;
          }
          handleProfileImport(message, sendResponse);
          return true;

        // ── Answer Library ─────────────────────────────────────────────────────
        case "ANSWER_LIBRARY_GET":
          handleAnswerLibraryGet(message, sendResponse);
          return true;

        case "ANSWER_LIBRARY_UPSERT":
          handleAnswerLibraryUpsert(message, sendResponse);
          return true;

        case "ANSWER_LIBRARY_FIND":
          handleAnswerLibraryFind(message, sendResponse);
          return true;

        case "ANSWER_LIBRARY_SUGGEST":
          handleAnswerLibrarySuggest(message, sendResponse);
          return true;

        case "ANSWER_LIBRARY_EDIT":
          handleAnswerLibraryEdit(message, sendResponse);
          return true;

        case "ANSWER_LIBRARY_DELETE":
          handleAnswerLibraryDelete(message, sendResponse);
          return true;

        case "ANSWER_LIBRARY_EXPORT":
          if (!isExtensionUiSender(sender)) {
            sendResponse({ type: "ERROR", success: false, error: "Forbidden: export requires extension UI origin." });
            return true;
          }
          handleAnswerLibraryExport(sendResponse);
          return true;

        case "ANSWER_LIBRARY_IMPORT":
          if (!isExtensionUiSender(sender)) {
            sendResponse({ type: "ERROR", success: false, error: "Forbidden: import requires extension UI origin." });
            return true;
          }
          handleAnswerLibraryImport(message, sendResponse);
          return true;

        case "ANSWER_LIBRARY_STATS":
          handleAnswerLibraryStats(sendResponse);
          return true;

        // ── Application Tracker ────────────────────────────────────────────────
        case "APPLICATION_CREATE":
          handleApplicationCreate(message, sendResponse);
          return true;

        case "APPLICATION_GET":
          handleApplicationGet(message, sendResponse);
          return true;

        case "APPLICATION_LIST":
          handleApplicationList(message, sendResponse);
          return true;

        case "APPLICATION_UPDATE_STATUS":
          handleApplicationUpdateStatus(message, sendResponse);
          return true;

        case "APPLICATION_ADD_NOTE":
          handleApplicationAddNote(message, sendResponse);
          return true;

        case "APPLICATION_ADD_FOLLOWUP":
          handleApplicationAddFollowUp(message, sendResponse);
          return true;

        case "APPLICATION_COMPLETE_FOLLOWUP":
          handleApplicationCompleteFollowUp(message, sendResponse);
          return true;

        case "APPLICATION_ADD_INTERVIEW":
          handleApplicationAddInterview(message, sendResponse);
          return true;

        case "APPLICATION_UPDATE_INTERVIEW":
          handleApplicationUpdateInterview(message, sendResponse);
          return true;

        case "APPLICATION_SET_OFFER":
          handleApplicationSetOffer(message, sendResponse);
          return true;

        case "APPLICATION_GET_STATS":
          handleApplicationGetStats(sendResponse);
          return true;

        case "APPLICATION_GET_UPCOMING":
          handleApplicationGetUpcoming(message, sendResponse);
          return true;

        case "APPLICATION_EXPORT":
          if (!isExtensionUiSender(sender)) {
            sendResponse({ type: "ERROR", success: false, error: "Forbidden: export requires extension UI origin." });
            return true;
          }
          handleApplicationExport(sendResponse);
          return true;

        case "APPLICATION_IMPORT":
          if (!isExtensionUiSender(sender)) {
            sendResponse({ type: "ERROR", success: false, error: "Forbidden: import requires extension UI origin." });
            return true;
          }
          handleApplicationImport(message, sendResponse);
          return true;

        case "APPLICATION_DELETE":
          handleApplicationDelete(message, sendResponse);
          return true;

        // ── Step Detection ─────────────────────────────────────────────────────
        case "STEP_DETECT":
          handleStepDetect(message, sendResponse);
          return true;

        case "STEP_NEXT_ACTION":
          handleStepNextAction(message, sendResponse);
          return true;

        case "STEP_ADVANCE":
          if (!isExtensionUiSender(sender)) {
            sendResponse({ type: "ERROR", success: false, error: "Forbidden: step advance requires extension UI origin." });
            return true;
          }
          sendMessageToContent({ type: "STEP_ADVANCE_INTERNAL" })
            .then((res) => sendResponse(res))
            .catch((err) => sendResponse({ type: "ERROR", success: false, error: String(err) }));
          return true;

        default:
      console.warn("[JobPilot Pro] Unknown message type:", message.type);
      sendResponse({ type: "ERROR", error: "Unknown message type" });
      return false;
  }
});

// ─── Handlers ───

async function handleDetectJob(
  message: any,
  _sender: chrome.runtime.MessageSender,
  sendResponse: (response: any) => void
) {
  try {
    // DOM-based detection must run in the content script, not in a service worker.
    const response = await sendMessageToContent({ type: "JOBPILOT_DETECT", url: message?.url }, message?.tabId);
    if (!response || response.type === "NO_CONTENT_SCRIPT" || !response.success || !response.data) {
      sendResponse({
        type: "JOB_DETECTED",
        data: null,
        success: false,
        message: "No job posting detected on this page",
      });
      return;
    }

    const jobData = response.data;
    const matchScore = await generateJobMatchScore(jobData);
    const enriched: any = { ...jobData, detectedAt: new Date().toISOString() };
    // Never fabricate a neutral score when the AI provider is unavailable.
    // The deterministic MATCH_SCORE message remains the source of truth.
    if (typeof matchScore === "number") {
      enriched.matchScore = matchScore;
    } else {
      enriched.matchScoreUnavailable = true;
    }
    const jobId = await storeJob(enriched);
    sendResponse({ type: "JOB_DETECTED", data: { ...enriched, jobId }, success: true });
  } catch (error) {
    console.error("[JobPilot Pro] Detection error:", error);
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleContentDetectedJob(message: any, sendResponse: (response: any) => void) {
  try {
    if (!message?.data) throw new Error("No job data received");
    const existing = await getStoredJobs();
    const duplicate = existing.some((j: any) => j.url === message.data.url);
    if (!duplicate) await storeJob(message.data);
    sendResponse({ type: "JOB_STORED", success: true, duplicate });
  } catch (error) {
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function forwardToContent(message: any, sendResponse: (response: any) => void) {
  try {
    const response = await sendMessageToContent(message);
    sendResponse(response || { success: false, error: "No response from content script" });
  } catch (error) {
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleAutoFillRequest(message: any, sendResponse: (response: any) => void) {
  try {
    const scanResponse = await sendMessageToContent({ type: "JOBPILOT_SCAN_FIELDS" });
    const fields: any[] = scanResponse?.data?.fields || scanResponse?.data || [];
    const profile = message.profile || (await getProfile()) || {};
    const allowSensitive = message.allowSensitive === true;
    const allowSensitiveFields: string[] = Array.isArray(message.allowSensitiveFields)
      ? message.allowSensitiveFields
      : [];

    const mappings: any[] = [];
    for (const field of fields) {
      const found = valueForProfile(profile, field.semantic);
      if (!found) continue;
      const value = Array.isArray(found.value)
        ? found.value.join(", ")
        : typeof found.value === "object"
          ? JSON.stringify(found.value)
          : String(found.value);
      if (!validateValue(field.semantic, value)) continue;
      const isApproved =
        !field.needsApproval ||
        allowSensitive ||
        allowSensitiveFields.includes(field.id);
      mappings.push({
        fieldId: field.id,
        semantic: field.semantic,
        value,
        approved: isApproved,
      });
    }

    const result = await sendMessageToContent({
      type: "JOBPILOT_UNIVERSAL_AUTOFILL",
      mappings,
      overwrite: message.overwrite === true,
      allowSensitive,
      allowSensitiveFields,
    });
    sendResponse({
      type: "AUTOFILL_COMPLETE",
      success: result?.success === true,
      filledFields: result?.filled || 0,
      verified: result?.verified || 0,
      needsReview: result?.needsReview || 0,
      failed: result?.failed || 0,
      totalFields: result?.total || mappings.length,
      skipped: result?.skipped || [],
      details: result?.details || [],
    });
  } catch (error) {
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleSetJob(message: any, sendResponse: (response: any) => void) {
  try {
    await new Promise<void>((resolve) =>
      chrome.storage.session.set({ jobpilot_current_job: message.job || null }, resolve)
    );
    sendResponse({ type: "JOB_SET", success: true });
  } catch (error) {
    sendResponse({ type: "ERROR", error: String(error), success: false });
  }
}

async function handleSetFieldMappings(message: any, sendResponse: (response: any) => void) {
  try {
    await new Promise<void>((resolve) =>
      chrome.storage.session.set({ jobpilot_field_mappings: message.mappings || [] }, resolve)
    );
    sendResponse({ type: "FIELD_MAPPINGS_SET", success: true });
  } catch (error) {
    sendResponse({ type: "ERROR", error: String(error), success: false });
  }
}

// ─── Universal mapping / workflow ─────────────────────────────────────────

async function handleMapFields(message: any, sendResponse: (response: any) => void) {
  try {
    const fields = message.fields || [];
    const profile = message.profile || await getProfile();
    const mappings: any[] = [];
    for (const field of fields) {
      const found = valueForProfile(profile, field.semantic);
      if (!found) continue;
      const value = Array.isArray(found.value)
        ? found.value.join(", ")
        : typeof found.value === "object" ? JSON.stringify(found.value) : found.value;
      if (!validateValue(field.semantic, value)) continue;
      mappings.push({
        fieldId: field.id,
        semantic: field.semantic,
        value,
        source: found.source,
        confidence: field.confidence,
        approved: field.needsApproval !== true,
      });
    }
    sendResponse({ type: "FIELDS_MAPPED", success: true, data: mappings });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: String(error) });
  }
}

async function handleWorkflowGet(sendResponse: (response: any) => void) {
  try {
    sendResponse({ type: "WORKFLOW", success: true, data: await getWorkflow() });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: String(error) });
  }
}

async function handleWorkflowSave(message: any, sendResponse: (response: any) => void) {
  try {
    const record = message.record || newWorkflow(message.url || "");
    await saveWorkflow(record);
    sendResponse({ type: "WORKFLOW_SAVED", success: true, data: record });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: String(error) });
  }
}

async function handleAuthorizeSubmit(
  message: any,
  sender: chrome.runtime.MessageSender,
  sendResponse: (response: any) => void,
) {
  const extensionPage = sender.url?.startsWith(`chrome-extension://${chrome.runtime.id}/`) === true;
  if (message?.authorized !== true || !extensionPage) {
    sendResponse({
      type: "SUBMIT_AUTHORIZATION_DENIED",
      success: false,
      authorized: false,
      error: "Final submission requires explicit approval from the JobPilot extension UI.",
    });
    return;
  }
  try {
    await authorizeFinalSubmit();
    sendResponse({ type: "SUBMIT_AUTHORIZED", success: true, authorized: true });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, authorized: false, error: String(error) });
  }
}

// ─── AI Model Manager ─────────────────────────────────────────────────────

function safeConfig(config: AIConfig) {
  // No credentials live in this object — it is safe to return to any UI.
  return config;
}

async function redactMessage(text: string): Promise<string> {
  return redactSecrets(text, await getAllCredentialsForRedaction());
}

async function handleAIGetState(_message: any, sendResponse: (response: any) => void) {
  try {
    const [config, credentials, usage] = await Promise.all([
      getAIConfig(), listCredentialMeta(), getUsage(),
    ]);
    const active = config.providers[config.activeProvider];
    sendResponse({
      type: "AI_STATE",
      success: true,
      data: {
        config: safeConfig(config),
        providers: PROVIDERS.map((p) => ({
          id: p.id, label: p.label, auth: p.auth, requiresKey: p.requiresKey,
          supportsDiscovery: p.supportsDiscovery, help: p.help, baseUrl: p.baseUrl,
        })),
        credentials,
        active: { provider: config.activeProvider, model: active?.selectedModel || "" },
        tasks: TASKS,
        usage: summarizeUsage(usage),
        disclosure: "Provider keys are encrypted locally with a non-extractable key in IndexedDB. This is not a server-side vault; for production prefer an authenticated backend AI gateway.",
      },
    });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: await redactMessage(String(error)) });
  }
}

async function handleAISaveConfig(message: any, sendResponse: (response: any) => void) {
  try {
    if (!message.config || typeof message.config !== "object") throw new Error("Invalid configuration");
    const providers = (message.config as any).providers;
    if (providers && typeof providers === "object") {
      for (const pc of Object.values(providers) as any[]) {
        if (pc && typeof pc === "object" && typeof pc.baseUrl === "string" && pc.baseUrl.trim()) {
          assertSafeBackendUrl(pc.baseUrl);
        }
      }
    }
    await saveAIConfig(message.config);
    sendResponse({ type: "AI_CONFIG_SAVED", success: true, data: safeConfig(message.config) });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: await redactMessage(String(error)) });
  }
}

async function handleAISetCredential(message: any, sendResponse: (response: any) => void) {
  try {
    const providerId = String(message.providerId || "");
    if (providerId !== "backend_session" && !getProvider(providerId)) throw new Error("Unknown provider");
    await putCredential(providerId, message.apiKey || "");
    const meta = (await listCredentialMeta()).find((m) => m.providerId === providerId) || {
      providerId, configured: false, masked: null, updatedAt: null, encryption: null,
    };
    sendResponse({ type: "AI_CREDENTIAL_SAVED", success: true, data: meta });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: await redactMessage(String(error)) });
  }
}

async function handleAIDeleteCredential(message: any, sendResponse: (response: any) => void) {
  try {
    await deleteCredential(String(message.providerId || ""));
    sendResponse({ type: "AI_CREDENTIAL_DELETED", success: true });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: await redactMessage(String(error)) });
  }
}

async function handleAIDiscoverModels(message: any, sendResponse: (response: any) => void) {
    try {
      const providerId = String(message.providerId || "");
      const descriptor = getProvider(providerId);
      if (!descriptor) throw new Error("Unknown provider");
      const config = message.config || await getAIConfig();
      const pc = config.providers?.[providerId] || {};
      let result: any;
      if (providerId === "ollama") {
        // Read backend URL from chrome.storage.local (unified configuration key)
        const gateway: any = await new Promise((resolve) => chrome.storage.local.get(["backendUrl", "ai_backend_url"], resolve));
        const backendUrl = String(gateway?.ai_backend_url || gateway?.backendUrl || "http://localhost:8000").replace(/\/+$/, "");
        assertSafeBackendUrl(backendUrl);
        const sessionToken = await getCredential("backend_session");
        if (!sessionToken) throw new Error("Connect your backend session in AI Settings before discovering Ollama models.");
        const response = await fetch(`${backendUrl}/api/v1/ai/models`, {
          headers: { "Authorization": `Bearer ${sessionToken}`, "Accept": "application/json" },
        });
        if (!response.ok) throw new Error(response.status === 401 ? "Backend session is invalid or expired. Sign in again in AI Settings." : `Backend model discovery failed (HTTP ${response.status}).`);
        const body = await response.json();
        result = { models: Array.isArray(body.models) ? body.models : [], status: "connected", message: "Models loaded through the authenticated backend gateway." };
      } else {
        const providerConfig = pc as Record<string, unknown> | undefined;
        const baseUrl = (providerConfig?.baseUrl as string) || undefined;
        if (baseUrl) assertSafeBackendUrl(baseUrl);
        const apiKey = await getCredential(providerId);
        result = await discoverModels(descriptor, { baseUrl, apiKey: apiKey || undefined });
      }
    if (message.config) {
      const patch = { ...config };
      patch.providers[providerId] = {
        ...pc,
        availableModels: result.models,
        status: result.status,
        lastSuccess: result.status === "connected" ? new Date().toISOString() : pc.lastSuccess || null,
        lastError: result.status === "connected" ? null : result.message,
      };
      await saveAIConfig(patch);
    }
    sendResponse({ type: "AI_MODELS", success: result.status === "connected", data: result });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: await redactMessage(String(error)) });
  }
}

async function handleAITestConnection(message: any, sendResponse: (response: any) => void) {
  try {
    const config = message.config || await getAIConfig();
    const result = await generateWithRouter(
      "career_assistant",
      "You are a connectivity test assistant.",
      "Reply with exactly: OK",
      config
    );
    sendResponse({
      type: "AI_TEST_RESULT",
      success: result.success,
      data: {
        connected: result.success,
        servedBy: result.servedBy,
        fallbackUsed: result.fallbackUsed,
        notice: result.notice,
        message: result.success ? "Connection successful" : await redactMessage(result.message || "Connection failed"),
        errorKind: result.errorKind,
      },
    });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: await redactMessage(String(error)) });
  }
}

async function handleAIGenerate(message: any, sendResponse: (response: any) => void) {
  try {
    const task = (TASKS.includes(message.task) ? message.task : "career_assistant") as Task;
    const config = message.config || await getAIConfig();
    let system = message.system || "";
    let user = message.user || "";
    if (!user && message.question) {
      const clean = String(message.question || "");
      const profile = message.profile || await getProfile();
      user = `Question: ${clean}\nCandidate profile (verified): ${JSON.stringify(profile || {})}`;
      system = system || "Answer using only verified profile information. Never invent qualifications or experience.";
    }
    const result = await generateWithRouter(task, system, user, config);
    sendResponse({
      type: "AI_GENERATED",
      success: result.success,
      data: {
        answer: result.content,
        content: result.content,
        usage: result.usage,
        servedBy: result.servedBy,
        fallbackUsed: result.fallbackUsed,
        notice: result.notice,
        errorKind: result.errorKind,
        message: result.success ? undefined : await redactMessage(result.message || "AI request failed"),
      },
    });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: await redactMessage(String(error)) });
  }
}

async function handleAIUsage(sendResponse: (response: any) => void) {
  try {
    const records = await getUsage();
    sendResponse({ type: "AI_USAGE", success: true, data: { records, summary: summarizeUsage(records) } });
  } catch (error) {
    sendResponse({ type: "ERROR", success: false, error: String(error) });
  }
}

async function handleAnswerQuestion(
  message: any,
  sendResponse: (response: any) => void
) {
  try {
    const { question, jobId, profile, context } = message;

    const profileData = profile || await getProfile();
    const answer = await generateWithRouter(
      "screening_answer",
      "You are a career assistant answering a job application screening question. Be concise, professional and use only verified profile information.",
      `Question: ${String(question || "")}\nJob context: ${jobId || "none"}\nCandidate profile (verified): ${JSON.stringify(profileData || {})}`
    );

    if (!answer.success) {
      sendResponse({
        type: "ERROR",
        error: await redactMessage(answer.message || "AI request failed"),
        success: false,
        errorKind: answer.errorKind,
        servedBy: answer.servedBy,
      });
      return;
    }

    sendResponse({
      type: "ANSWER_GENERATED",
      data: {
        answer: answer.content,
        confidence: 0.8,
        usage: answer.usage,
        servedBy: answer.servedBy,
        fallbackUsed: answer.fallbackUsed,
        notice: answer.notice,
      },
      success: true,
    });
  } catch (error) {
    console.error("[JobPilot Pro] Answer generation error:", redactSecrets(String(error), []));
    sendResponse({
      type: "ERROR",
      error: await redactMessage(error instanceof Error ? error.message : String(error)),
      success: false,
    });
  }
}

async function handleGetJob(message: any, sendResponse: (response: any) => void) {
  try {
    const { jobId } = message;
    const job = await getJobById(jobId);
    sendResponse({
      type: "JOB_FETCHED",
      data: job,
      success: true,
    });
  } catch (error) {
    console.error("[JobPilot Pro] Get job error:", error);
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleGetAllJobs(_message: any, sendResponse: (response: any) => void) {
  try {
    const jobs = await getStoredJobs();
    sendResponse({
      type: "JOBS_FETCHED",
      data: jobs,
      success: true,
    });
  } catch (error) {
    console.error("[JobPilot Pro] Get jobs error:", error);
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleGetApplications(_message: any, sendResponse: (response: any) => void) {
  try {
    const applications = await getStoredApplications();
    sendResponse({
      type: "APPLICATIONS_FETCHED",
      data: applications,
      success: true,
    });
  } catch (error) {
    console.error("[JobPilot Pro] Get applications error:", error);
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleStoreJob(message: any, sendResponse: (response: any) => void) {
  try {
    const { jobData } = message;
    const jobId = await storeJob(jobData);
    sendResponse({
      type: "JOB_STORED",
      jobId,
      success: true,
    });
  } catch (error) {
    console.error("[JobPilot Pro] Store job error:", error);
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleStoreApplication(
  message: any,
  sendResponse: (response: any) => void
) {
  try {
    const { applicationData } = message;
    const appId = await storeApplication(applicationData);
    sendResponse({
      type: "APPLICATION_STORED",
      applicationId: appId,
      success: true,
    });
  } catch (error) {
    console.error("[JobPilot Pro] Store application error:", error);
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

async function handleBridgeAIStatus(sendResponse: (response: any) => void) {
  try {
    const config = await getAIConfig();
    const activeId = config.activeProvider || "ollama";
    const pc = config.providers?.[activeId];
    let ollamaReachable = false;
    let ollamaModels: string[] = [];
    try {
      const r = await fetch("http://127.0.0.1:11434/api/tags", { method: "GET" });
      if (r.ok) {
        const body = await r.json();
        ollamaModels = (body?.models || []).map((m: any) => m.name || m.model).filter(Boolean);
        ollamaReachable = true;
      }
    } catch {
      ollamaReachable = false;
    }
    sendResponse({
      success: true,
      data: {
        activeProvider: activeId,
        selectedModel: pc?.selectedModel || "qwen2.5:3b",
        allowPaid: !!config.allowPaid,
        ollamaReachable,
        ollamaModels,
      },
    });
  } catch (err: any) {
    sendResponse({ success: false, error: err?.message || "Bridge status check failed" });
  }
}

async function handleBridgeRunWorkflow(message: any, sendResponse: (response: any) => void) {
  try {
    console.log("[JobPilot Pro] Background: handleBridgeRunWorkflow called");
    // Forward the request to the content script to run the workflow
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    console.log("[JobPilot Pro] Background: Active tabs:", tabs);
    if (tabs[0]?.id) {
      console.log("[JobPilot Pro] Background: Sending JOBPILOT_RUN_WORKFLOW to tab:", tabs[0].id);
      const response = await chrome.tabs.sendMessage(tabs[0].id, {
        type: "JOBPILOT_RUN_WORKFLOW",
        config: message.payload || {},
      });
      console.log("[JobPilot Pro] Background: Content script response:", response);
      sendResponse({ success: true, data: response });
    } else {
      console.log("[JobPilot Pro] Background: No active tab found");
      sendResponse({ success: false, error: "No active tab found" });
    }
  } catch (err: any) {
    console.error("[JobPilot Pro] Background: handleBridgeRunWorkflow error:", err);
    sendResponse({ success: false, error: err?.message || "Failed to run workflow" });
  }
}

async function handleBridgeAIChat(message: any, sendResponse: (response: any) => void) {
  try {
    const payload = message?.payload || {};
    const task: Task = (TASKS as readonly string[]).includes(String(payload.task || ""))
      ? (payload.task as Task)
      : "career_assistant";
    const system = String(payload.system || "You are JobPilot Pro's local career assistant. Be factual and concise.").slice(0, 8000);
    const user = String(payload.user || "").slice(0, 20000);
    if (!user.trim()) {
      sendResponse({ success: false, error: "Prompt is required." });
      return;
    }
    const hostedConsent = payload?.hostedConsent === true;
    const baseCfg = await getAIConfig();
    const safeCfg: AIConfig = hostedConsent
      ? baseCfg
      : {
          ...baseCfg,
          activeProvider: "ollama",
          allowPaid: false,
          ollamaMode: "local",
          fallbackProvider: null,
          taskModels: defaultConfig().taskModels,
          taskFallbacks: {},
        };
    const result = await generateWithRouter(task, system, user, safeCfg);
    sendResponse({
      success: result.success,
      data: result.success
        ? {
            content: result.content,
            servedBy: result.servedBy,
            usage: result.usage,
            fallbackUsed: result.fallbackUsed,
          }
        : null,
      error: result.success ? null : (result.message || "AI generation failed"),
    });
  } catch (err: any) {
    sendResponse({ success: false, error: err?.message || "Bridge AI generation failed" });
  }
}

async function handleSyncWithBackend(
  message: any,
  sendResponse: (response: any) => void
) {
  try {
    const { backendUrl } = message;
    const base = assertSafeBackendUrl(String(backendUrl || "http://localhost:8000"));
    const token = await getCredential("backend_session");
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (token) headers["Authorization"] = `Bearer ${token}`;

    // Fetch jobs from backend
    const response = await fetch(`${base}/api/v1/jobs?page=1&page_size=100`, {
      method: "GET",
      headers,
    });

    if (!response.ok) {
      throw new Error(
        response.status === 401
          ? "Backend session required: save your JWT in Extension AI Settings."
          : `Backend error: ${response.status}`
      );
    }

    const body = await response.json();
    const jobs = Array.isArray(body) ? body : (Array.isArray(body?.items) ? body.items : []);

    // Deduplicate existing synced jobs before saving to prevent repeated sync duplicates
    const existingJobs = await getStoredJobs();
    const seenUrls = new Set(existingJobs.map((j: any) => String(j.url || "")).filter(Boolean));
    for (const job of jobs) {
      const url = String(job?.url || "");
      if (url && seenUrls.has(url)) continue;
      if (url) seenUrls.add(url);
      await storeJob(job);
    }

    let profileSynced = false;
    let skillsSynced = 0;
    let experienceSynced = 0;
    let educationSynced = 0;
    let applicationsSynced = 0;
    if (token) {
      try {
        const profRes = await fetch(`${base}/api/v1/users/me/profile`, { method: "GET", headers });
        if (profRes.ok) {
          const profData = await profRes.json();
          const currentLocal = (await getProfile()) || {};
          const fullName = String(profData.full_name || "").trim();
          const parts = fullName.split(/\s+/);
          const merged: Record<string, any> = { ...currentLocal };
          const setIfNonEmpty = (key: string, val: any) => {
            if (val !== undefined && val !== null && String(val).trim() !== "") merged[key] = val;
          };
          setIfNonEmpty("fullName", fullName);
          setIfNonEmpty("firstName", parts[0] || "");
          setIfNonEmpty("lastName", parts.slice(1).join(" "));
          setIfNonEmpty("email", profData.email);
          setIfNonEmpty("phone", profData.phone);
          setIfNonEmpty("location", profData.location);
          setIfNonEmpty("linkedInUrl", profData.linkedin_url);
          setIfNonEmpty("portfolio", profData.portfolio_url);
          setIfNonEmpty("currentDesignation", profData.headline);
          if (profData.total_experience_years != null) {
            merged.totalExperience = profData.total_experience_years;
          }
          await new Promise<void>((resolve) =>
            chrome.storage.local.set({ profile: merged }, () => resolve())
          );
          profileSynced = true;
        }
      } catch { /* non-fatal profile sync */ }

      // Skills / experience / education are stored by the web app as separate
      // entities. Import them into the extension's CandidateProfile so the
      // deterministic matcher and autofill use the same facts as the website.
      try {
        const [skillsRes, experienceRes, educationRes] = await Promise.all([
          fetch(`${base}/api/v1/users/me/skills?page=1&page_size=100`, { headers }),
          fetch(`${base}/api/v1/users/me/work-experience?page=1&page_size=100`, { headers }),
          fetch(`${base}/api/v1/users/me/education?page=1&page_size=100`, { headers }),
        ]);
        const currentProfile = await getProfileManager();
        const mergedProfile: any = { ...currentProfile, updatedAt: new Date().toISOString() };
        const items = (payload: any): any[] =>
          Array.isArray(payload) ? payload : Array.isArray(payload?.items) ? payload.items : [];

        const categoryFor = (raw: any): any => {
          const value = String(raw || "").toLowerCase();
          if (value.includes("tool")) return "tools";
          if (value.includes("soft")) return "soft";
          if (value.includes("lang")) return "languages";
          if (value.includes("frame")) return "frameworks";
          if (value.includes("database") || value.includes("data")) return "databases";
          if (value.includes("cloud")) return "cloud";
          return "technical";
        };
        const proficiencyFor = (raw: any): any => {
          const n = Number(raw);
          if (n >= 4) return "expert";
          if (n >= 3) return "advanced";
          if (n >= 2) return "intermediate";
          return "beginner";
        };
        const asArray = (raw: any): string[] => {
          if (Array.isArray(raw)) return raw.map((v) => String(v));
          if (typeof raw === "string" && raw.trim()) return raw.split(/\n+/).map((v) => v.trim()).filter(Boolean);
          return [];
        };

        if (skillsRes.ok) {
          const skills = items(await skillsRes.json()).map((s: any) => ({
            id: String(s.id),
            name: String(s.name || ""),
            category: categoryFor(s.category),
            proficiency: proficiencyFor(s.proficiency),
          })).filter((s: any) => s.name);
          mergedProfile.skills = skills;
          skillsSynced = skills.length;
        }
        if (experienceRes.ok) {
          const experience = items(await experienceRes.json()).map((e: any) => ({
            id: String(e.id),
            title: String(e.designation || ""),
            company: String(e.company || ""),
            location: String(e.location || ""),
            startDate: e.start_date ? String(e.start_date).slice(0, 7) : "",
            endDate: e.end_date ? String(e.end_date).slice(0, 7) : "",
            description: asArray(e.responsibilities).concat(asArray(e.description)),
            technologies: [],
            achievements: asArray(e.achievements),
            isCurrent: e.current === true,
          }));
          mergedProfile.experience = experience;
          experienceSynced = experience.length;
        }
        if (educationRes.ok) {
          const education = items(await educationRes.json()).map((ed: any) => ({
            id: String(ed.id),
            degree: String(ed.degree || ""),
            field: String(ed.field_of_study || ""),
            institution: String(ed.school || ""),
            location: "",
            graduationDate: ed.end_date ? String(ed.end_date).slice(0, 7) : "",
            gpa: ed.gpa != null ? String(ed.gpa) : "",
          }));
          mergedProfile.education = education;
          educationSynced = education.length;
        }
        await saveProfileManager(mergedProfile);
      } catch { /* non-fatal skills/experience sync */ }

      try {
        const appRes = await fetch(`${base}/api/v1/applications?page=1&page_size=50`, { method: "GET", headers });
        if (appRes.ok) {
          const appBody = await appRes.json();
          const apps = Array.isArray(appBody?.items) ? appBody.items : [];
          // Store backend application records separately so local ApplicationTracker records are never overwritten
          await new Promise<void>((resolve) =>
            chrome.storage.local.set({ synced_applications: apps }, () => resolve())
          );
          applicationsSynced = apps.length;
        }
      } catch { /* non-fatal applications sync */ }
    }

    sendResponse({
      type: "SYNC_COMPLETE",
      jobsSynced: jobs.length,
      profileSynced,
      skillsSynced,
      experienceSynced,
      educationSynced,
      applicationsSynced,
      success: true,
    });
  } catch (error) {
    console.error("[JobPilot Pro] Sync error:", error);
    sendResponse({
      type: "ERROR",
      error: error instanceof Error ? error.message : String(error),
      success: false,
    });
  }
}

// ─── Helper Functions ───

async function generateJobMatchScore(jobData: any): Promise<number | null> {
  try {
    const profile = await getProfile();
    if (!profile) return null;

    const result = await generateWithRouter(
      "job_matching",
      "You are a job matching expert. Return ONLY a number between 0 and 100.",
      `Analyze the job match between this job and candidate profile. Return ONLY a number between 0 and 100.\nJob: ${jobData.title || ""}\nDescription: ${(jobData.description || "").slice(0, 4000)}\nProfile: ${JSON.stringify(profile)}`
    );
    if (!result.success) return null;
    const match = (result.content || "").match(/\b(\d{1,3})\b/);
    if (!match) return null;
    const raw = Number(match[1]);
    if (!Number.isFinite(raw)) return null;
    return Math.min(100, Math.max(0, raw));
  } catch (error) {
    console.error("[JobPilot Pro] Match score generation failed:", error);
    // Unavailable is reported explicitly instead of a fabricated 50.
    return null;
  }
}

async function getProfile(): Promise<any> {
  const flatManagerProfile = await getProfileForAutofill().catch(() => ({} as Record<string, any>));
  return new Promise((resolve) => {
    chrome.storage.local.get(["profile", "candidate_profile"], (result) => {
      const direct = result.profile && typeof result.profile === "object" ? result.profile : {};
      const merged: Record<string, any> = { ...direct };
      // Prefer non-empty ProfileManager edits when available
      for (const [k, v] of Object.entries(flatManagerProfile || {})) {
        if (v !== undefined && v !== null && String(v).trim() !== "" && v !== 0) {
          merged[k] = v;
        }
      }
      const hasMeaningfulProfile = Boolean(
        String(merged.fullName || "").trim() ||
        String(merged.email || "").trim() ||
        String(merged.currentDesignation || "").trim() ||
        String(merged.technicalSkills || "").trim(),
      );
      resolve(hasMeaningfulProfile ? merged : null);
    });
  });
}

async function getStoredJobs(): Promise<any[]> {
  return new Promise((resolve) => {
    chrome.storage.local.get(["jobs"], (result) => {
      resolve(result.jobs || []);
    });
  });
}

async function getStoredApplications(): Promise<any[]> {
  return new Promise((resolve) => {
    chrome.storage.local.get(["applications"], (result) => {
      resolve(result.applications || []);
    });
  });
}

// ─── Context Menu ───
function setupContextMenu() {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "jobpilot_detect",
      title: "JobPilot Pro: Detect & match this job",
      contexts: ["page"],
    });

    chrome.contextMenus.create({
      id: "jobpilot_analyze",
      title: "JobPilot Pro: Analyze this job with AI",
      contexts: ["page"],
    });

    chrome.contextMenus.create({
      id: "jobpilot_open_dashboard",
      title: "JobPilot Pro: Open dashboard",
      contexts: ["page"],
    });

    chrome.contextMenus.create({
      id: "jobpilot_career_page",
      title: "JobPilot Pro: Find career page jobs",
      contexts: ["page"],
    });

    chrome.contextMenus.create({
      id: "jobpilot_career_extract",
      title: "JobPilot Pro: Extract jobs from career page",
      contexts: ["page"],
    });

    chrome.contextMenus.create({
      id: "jobpilot_career_workflow",
      title: "JobPilot Pro: Run career page workflow",
      contexts: ["page"],
    });
  });
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  switch (info.menuItemId) {
    case "jobpilot_detect":
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (tabs[0]) {
          chrome.tabs.sendMessage(tabs[0].id!, {
            type: "JOBPILOT_DETECT",
            url: tab?.url,
          });
        }
      });
      break;

    case "jobpilot_analyze":
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (tabs[0]) {
          chrome.tabs.sendMessage(tabs[0].id!, { type: "JOBPILOT_GET_PROFILE" });
          chrome.tabs.sendMessage(tabs[0].id!, { type: "JOBPILOT_GET_RESUMES" });
        }
      });
      break;

    case "jobpilot_open_dashboard":
      chrome.tabs.create({
        url: chrome.runtime.getURL("side_panel.html"),
      });
      break;

    case "jobpilot_career_page":
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (tabs[0]) {
          chrome.tabs.sendMessage(tabs[0].id!, {
            type: "JOBPILOT_DETECT_CAREER_PAGE",
            url: tab?.url,
          });
        }
      });
      break;

    case "jobpilot_career_extract":
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (tabs[0]) {
          chrome.tabs.sendMessage(tabs[0].id!, {
            type: "JOBPILOT_EXTRACT_JOBS",
            url: tab?.url,
          });
        }
      });
      break;

    case "jobpilot_career_workflow":
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (tabs[0]) {
          chrome.tabs.sendMessage(tabs[0].id!, {
            type: "JOBPILOT_RUN_WORKFLOW",
            url: tab?.url,
          });
        }
      });
      break;
  }
});

// Initialize on install
chrome.runtime.onInstalled.addListener(() => {
  console.log("[JobPilot Pro] Extension installed");
  setupContextMenu();
  initializeState();
});

// Initialize when the extension starts
chrome.runtime.onStartup.addListener(() => {
  console.log("[JobPilot Pro] Extension started");
  initializeState();
});

async function initializeState() {
  try {
    // Load or initialize empty user profile in local storage only
    const profile = await getOrCreateDefaultProfile();
    if (profile) {
      chrome.storage.local.set({ profile });
      console.log("[JobPilot Pro] Default profile initialized");
    }

    // Load jobs from configured backend if authenticated
    const storedBackend: any = await new Promise((resolve) =>
      chrome.storage.local.get(["backendUrl", "ai_backend_url"], resolve)
    );
    const backendUrl = String(
      storedBackend?.ai_backend_url || storedBackend?.backendUrl || "http://localhost:8000"
    ).replace(/\/+$/, "");
    await syncFromBackend(backendUrl);
  } catch (error) {
    console.error("[JobPilot Pro] Initialization error:", error);
  }
}

async function getOrCreateDefaultProfile(): Promise<any> {
  return new Promise((resolve) => {
    chrome.storage.local.get(["profile"], (result) => {
      if (result.profile) {
        resolve(result.profile);
      } else {
        // Start with an empty profile. Personal data must be entered by the
        // user at runtime — never baked into a distributed extension bundle.
        const defaultProfile = {
          fullName: "",
          email: "",
          phone: "",
          location: "",
          headline: "",
          totalExperience: 0,
          relevantExperience: 0,
          targetDesignations: [],
          industries: [],
          techStack: [],
        };
        resolve(defaultProfile);
      }
    });
  });
}

async function syncFromBackend(backendUrl: string): Promise<void> {
  try {
      const safeBase = assertSafeBackendUrl(backendUrl);
      const token = await getCredential("backend_session");
      if (!token) return;
      const response = await fetch(`${safeBase}/api/v1/jobs?page=1&page_size=50`, {
        method: "GET",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`,
        },
      });

      if (response.ok) {
        const body = await response.json();
        const jobs = Array.isArray(body) ? body : (Array.isArray(body?.items) ? body.items : []);
        const uniqueJobs = [...new Map(jobs.map((j: any) => [j.url || j.extern_id || j.id, j])).values()];
        uniqueJobs.forEach((job) => storeJob(job));
        console.log(`[JobPilot Pro] Synced ${uniqueJobs.length} jobs from backend`);
      }
    } catch (error) {
      console.warn("[JobPilot Pro] Backend sync failed:", error);
    }
  }

  // ─── Resume Intelligence Handlers ──────────────────────────────────────────

  async function handleResumeParse(message: any, sendResponse: (response: any) => void) {
    try {
      const rawText = typeof message.fileData === "string"
        ? message.fileData
        : String(message.fileData?.text || "");
      if (rawText.trim()) {
        sendResponse({ type: "RESUME_PARSED", success: true, data: parseResume(rawText) });
        return;
      }
      const response = await sendMessageToContent({ type: "RESUME_PARSE_INTERNAL", fileData: message.fileData });
      sendResponse(response);
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleResumeGenerate(message: any, sendResponse: (response: any) => void) {
    try {
      const { resumeData, jobContext } = message;
      const { generateJobSpecificResume } = await import("../lib/resume-generator");
      const result = await generateJobSpecificResume(resumeData, jobContext);
      sendResponse({ type: "RESUME_GENERATED", success: true, data: result });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleResumeExport(message: any, sendResponse: (response: any) => void) {
    try {
      const { resumeContent, format = "docx" } = message;
      if (format === "docx") {
        const { exportResumeToDOCX } = await import("../lib/resume-generator");
        const blob = await exportResumeToDOCX(resumeContent);
        const reader = new FileReader();
        reader.onload = () => sendResponse({ type: "RESUME_EXPORTED", success: true, data: reader.result });
        reader.readAsDataURL(blob);
      } else {
        sendResponse({ type: "ERROR", success: false, error: "Only DOCX export supported currently" });
      }
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  // ─── Profile Manager Handlers ──────────────────────────────────────────────

  async function handleProfileGet(sendResponse: (response: any) => void) {
    try {
      const profile = await getProfileManager();
      sendResponse({ type: "PROFILE", success: true, data: profile });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileUpdate(message: any, sendResponse: (response: any) => void) {
    try {
      const { section, value } = message;
      const profile = await updateProfileSection(section, value);
      sendResponse({ type: "PROFILE_UPDATED", success: true, data: profile });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileAddExperience(message: any, sendResponse: (response: any) => void) {
    try {
      const exp = await addExperience(message.experience);
      sendResponse({ type: "EXPERIENCE_ADDED", success: true, data: exp });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileUpdateExperience(message: any, sendResponse: (response: any) => void) {
    try {
      const { id, updates } = message;
      const exp = await updateExperience(id, updates);
      sendResponse({ type: "EXPERIENCE_UPDATED", success: !!exp, data: exp });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileRemoveExperience(message: any, sendResponse: (response: any) => void) {
    try {
      await removeExperience(message.id);
      sendResponse({ type: "EXPERIENCE_REMOVED", success: true });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileAddEducation(message: any, sendResponse: (response: any) => void) {
    try {
      const edu = await addEducation(message.education);
      sendResponse({ type: "EDUCATION_ADDED", success: true, data: edu });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileAddSkill(message: any, sendResponse: (response: any) => void) {
    try {
      const skill = await addSkill(message.skill);
      sendResponse({ type: "SKILL_ADDED", success: true, data: skill });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileAddCertification(message: any, sendResponse: (response: any) => void) {
    try {
      const cert = await addCertification(message.certification);
      sendResponse({ type: "CERTIFICATION_ADDED", success: true, data: cert });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileAddProject(message: any, sendResponse: (response: any) => void) {
    try {
      const project = await addProject(message.project);
      sendResponse({ type: "PROJECT_ADDED", success: true, data: project });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileAddAchievement(message: any, sendResponse: (response: any) => void) {
    try {
      const achievement = await addAchievement(message.achievement);
      sendResponse({ type: "ACHIEVEMENT_ADDED", success: true, data: achievement });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileGetAutofill(sendResponse: (response: any) => void) {
    try {
      const data = await getProfileForAutofill();
      sendResponse({ type: "PROFILE_AUTOFILL", success: true, data });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileExport(sendResponse: (response: any) => void) {
    try {
      const { exportProfile } = await import("../lib/profile-manager");
      const json = await exportProfile();
      sendResponse({ type: "PROFILE_EXPORTED", success: true, data: json });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleProfileImport(message: any, sendResponse: (response: any) => void) {
    try {
      const { importProfile } = await import("../lib/profile-manager");
      const profile = await importProfile(message.json);
      sendResponse({ type: "PROFILE_IMPORTED", success: true, data: profile });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  // ─── Answer Library Handlers ──────────────────────────────────────────────

  async function handleAnswerLibraryGet(message: any, sendResponse: (response: any) => void) {
    try {
      if (message.category) {
        const { getAnswersByCategory } = await import("../lib/answer-library");
        const filtered = await getAnswersByCategory(message.category);
        sendResponse({ type: "ANSWER_LIBRARY", success: true, data: filtered });
      } else {
        const library = await getAnswerLibrary();
        sendResponse({ type: "ANSWER_LIBRARY", success: true, data: library });
      }
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibraryUpsert(message: any, sendResponse: (response: any) => void) {
    try {
      const entry = await upsertAnswer(message.question, message.answer, {
        tags: message.tags,
        category: message.category,
        source: message.source,
        jobContext: message.jobContext,
      });
      sendResponse({ type: "ANSWER_UPSERTED", success: true, data: entry });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibraryFind(message: any, sendResponse: (response: any) => void) {
    try {
      const entry = await findAnswer(message.question);
      sendResponse({ type: "ANSWER_FOUND", success: true, data: entry });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibrarySuggest(message: any, sendResponse: (response: any) => void) {
    try {
      const result = await getSuggestedAnswer(message.question, message.jobContext);
      sendResponse({ type: "ANSWER_SUGGESTED", success: true, data: result });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibraryEdit(message: any, sendResponse: (response: any) => void) {
    try {
      const entry = await editAnswer(message.id, message.answer);
      sendResponse({ type: "ANSWER_EDITED", success: !!entry, data: entry });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibraryDelete(message: any, sendResponse: (response: any) => void) {
    try {
      await deleteAnswer(message.id);
      sendResponse({ type: "ANSWER_DELETED", success: true });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibraryExport(sendResponse: (response: any) => void) {
    try {
      const json = await exportAnswerLibrary();
      sendResponse({ type: "ANSWER_LIBRARY_EXPORTED", success: true, data: json });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibraryImport(message: any, sendResponse: (response: any) => void) {
    try {
      await importAnswerLibrary(message.json);
      sendResponse({ type: "ANSWER_LIBRARY_IMPORTED", success: true });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleAnswerLibraryStats(sendResponse: (response: any) => void) {
    try {
      const stats = await getAnswerStats();
      sendResponse({ type: "ANSWER_STATS", success: true, data: stats });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  // ─── Application Tracker Handlers ──────────────────────────────────────────

  async function handleApplicationCreate(message: any, sendResponse: (response: any) => void) {
    try {
      const { job, resume, coverLetter, portalUrl } = message;
      const duplicate = await isDuplicateApplication(job.url, job.title, job.company);
      if (duplicate) {
        sendResponse({ type: "ERROR", success: false, error: "Duplicate application", data: duplicate });
        return;
      }
      const app = await createApplication(job, resume, coverLetter, portalUrl);
      sendResponse({ type: "APPLICATION_CREATED", success: true, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationGet(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await getApplication(message.id);
      sendResponse({ type: "APPLICATION", success: true, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationList(message: any, sendResponse: (response: any) => void) {
    try {
      let apps;
      if (message.status) {
        apps = await getApplicationsByStatus(message.status);
      } else {
        apps = await getApplications();
      }
      sendResponse({ type: "APPLICATION_LIST", success: true, data: apps });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationUpdateStatus(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await updateApplicationStatus(message.id, message.status, message.note);
      sendResponse({ type: "APPLICATION_STATUS_UPDATED", success: !!app, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationAddNote(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await addApplicationNote(message.id, message.note);
      sendResponse({ type: "APPLICATION_NOTE_ADDED", success: !!app, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationAddFollowUp(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await addFollowUp(message.id, message.date, message.type, message.description);
      sendResponse({ type: "FOLLOWUP_ADDED", success: !!app, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationCompleteFollowUp(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await completeFollowUp(message.id, message.followUpId);
      sendResponse({ type: "FOLLOWUP_COMPLETED", success: !!app, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationAddInterview(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await addInterviewRound(message.id, message.round);
      sendResponse({ type: "INTERVIEW_ADDED", success: !!app, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationUpdateInterview(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await updateInterviewRound(message.id, message.roundId, message.updates);
      sendResponse({ type: "INTERVIEW_UPDATED", success: !!app, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationSetOffer(message: any, sendResponse: (response: any) => void) {
    try {
      const app = await setOfferDetails(message.id, message.offer);
      sendResponse({ type: "OFFER_SET", success: !!app, data: app });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationGetStats(sendResponse: (response: any) => void) {
    try {
      const stats = await getApplicationStats();
      sendResponse({ type: "APPLICATION_STATS", success: true, data: stats });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationGetUpcoming(message: any, sendResponse: (response: any) => void) {
    try {
      const followUps = await getUpcomingFollowUps(message.days || 7);
      sendResponse({ type: "UPCOMING_FOLLOWUPS", success: true, data: followUps });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationExport(sendResponse: (response: any) => void) {
    try {
      const json = await exportApplications();
      sendResponse({ type: "APPLICATIONS_EXPORTED", success: true, data: json });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationImport(message: any, sendResponse: (response: any) => void) {
    try {
      await importApplications(message.json);
      sendResponse({ type: "APPLICATIONS_IMPORTED", success: true });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleApplicationDelete(message: any, sendResponse: (response: any) => void) {
    try {
      await deleteApplication(message.id);
      sendResponse({ type: "APPLICATION_DELETED", success: true });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  // ─── Step Detection Handlers ───────────────────────────────────────────────

  async function handleStepDetect(message: any, sendResponse: (response: any) => void) {
    try {
      const response = await sendMessageToContent({ type: "STEP_DETECT_INTERNAL" });
      sendResponse(response);
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  async function handleStepNextAction(message: any, sendResponse: (response: any) => void) {
    try {
      const { detection } = message;
      const action = getNextAutofillAction(detection);
      sendResponse({ type: "STEP_NEXT_ACTION_RESULT", success: true, data: action });
    } catch (error) {
      sendResponse({ type: "ERROR", success: false, error: String(error) });
    }
  }

  export {
    handleDetectJob,
    handleAnswerQuestion,
    handleGetJob,
    handleGetAllJobs,
    handleGetApplications,
    handleStoreJob,
    handleStoreApplication,
    handleSyncWithBackend,
    handleResumeParse,
    handleResumeGenerate,
    handleResumeExport,
    handleProfileGet,
    handleProfileUpdate,
    handleProfileAddExperience,
    handleProfileUpdateExperience,
    handleProfileRemoveExperience,
    handleProfileAddEducation,
    handleProfileAddSkill,
    handleProfileAddCertification,
    handleProfileAddProject,
    handleProfileAddAchievement,
    handleProfileGetAutofill,
    handleProfileExport,
    handleProfileImport,
    handleAnswerLibraryGet,
    handleAnswerLibraryUpsert,
    handleAnswerLibraryFind,
    handleAnswerLibrarySuggest,
    handleAnswerLibraryEdit,
    handleAnswerLibraryDelete,
    handleAnswerLibraryExport,
    handleAnswerLibraryImport,
    handleAnswerLibraryStats,
    handleApplicationCreate,
    handleApplicationGet,
    handleApplicationList,
    handleApplicationUpdateStatus,
    handleApplicationAddNote,
    handleApplicationAddFollowUp,
    handleApplicationCompleteFollowUp,
    handleApplicationAddInterview,
    handleApplicationUpdateInterview,
    handleApplicationSetOffer,
    handleApplicationGetStats,
    handleApplicationGetUpcoming,
    handleApplicationExport,
    handleApplicationImport,
    handleApplicationDelete,
    handleStepDetect,
    handleStepNextAction,
    generateJobMatchScore,
    getProfile,
    initializeState,
  };
