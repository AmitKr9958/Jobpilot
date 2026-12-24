/**
 * Multi-provider AI router: task-specific model selection, three routing modes,
 * bounded fallback, classification of provider errors, and honest usage records.
 */

import { getProvider, buildChatRequest, parseChatResponse, classifyAIError, isRetryable, friendlyError, resolveBaseUrl, type ErrorKind } from "./providers";
import { getCredential } from "./credentials";

export const TASKS = [
  "job_analysis",
  "job_matching",
  "field_classification",
  "ambiguous_field",
  "resume_parsing",
  "resume_optimization",
  "resume_generation",
  "skill_gap_analysis",
  "cover_letter",
  "screening_question",
  "screening_answer",
  "interview_prep",
  "career_assistant",
] as const;
export type Task = (typeof TASKS)[number];

export type RouterMode = "fast" | "balanced" | "quality" | "manual";

export interface ProviderConfig {
  id: string;
  enabled: boolean;
  baseUrl: string;
  selectedModel: string;
  availableModels: string[];
  status: "unconfigured" | "connected" | "invalid_key" | "insufficient_credits" | "error";
  lastSuccess: string | null;
  lastError: string | null;
}

export interface AIConfig {
  version: 2;
  activeProvider: string;
  fallbackProvider: string | null;
  mode: RouterMode;
  allowPaid?: boolean;
  ollamaMode?: "auto" | "local" | "backend";
  taskModels: Record<Task, { provider: string; model: string } | "auto">;
  taskFallbacks?: Partial<Record<Task, { provider: string; model: string }>>;
  providers: Record<string, ProviderConfig>;
  temperature: number;
  maxTokens: number;
  timeoutMs: number;
}

const CONFIG_KEY = "ai_config";
const USAGE_KEY = "ai_usage";

export function defaultConfig(): AIConfig {
  const providers: Record<string, ProviderConfig> = {};
  for (const p of ["ollama", "openai", "anthropic", "gemini", "openrouter", "deepseek", "groq", "together", "fireworks", "mistral", "xai", "lmstudio", "local", "custom"]) {
    const descriptor = getProvider(p);
    providers[p] = {
      id: p,
      enabled: p === "ollama",
      baseUrl: descriptor?.baseUrl || "",
      selectedModel: descriptor?.defaultModel || "",
      availableModels: [],
      status: "unconfigured",
      lastSuccess: null,
      lastError: null,
    };
  }
  const taskModels = {} as Record<Task, "auto">;
  for (const t of TASKS) taskModels[t] = "auto";
  return {
    version: 2,
    activeProvider: "ollama",
    fallbackProvider: null,
    mode: "balanced",
    allowPaid: false,
    ollamaMode: "auto",
    taskModels,
    taskFallbacks: {},
    providers,
    temperature: 0.3,
    maxTokens: 1024,
    timeoutMs: 30000,
  };
}

export async function getAIConfig(): Promise<AIConfig> {
  return new Promise((resolve) => {
    chrome.storage.local.get([CONFIG_KEY], (r: any) => {
      const saved = r?.[CONFIG_KEY];
      const base = defaultConfig();
      if (!saved || saved.version !== 2) return resolve(base);
      resolve({
        ...base,
        ...saved,
        providers: { ...base.providers, ...(saved.providers || {}) },
        taskModels: { ...base.taskModels, ...(saved.taskModels || {}) },
        taskFallbacks: { ...(saved.taskFallbacks || {}) },
      });
    });
  });
}

export async function saveAIConfig(config: AIConfig): Promise<void> {
  return new Promise((resolve) => chrome.storage.local.set({ [CONFIG_KEY]: config }, resolve));
}

export interface Target {
  providerId: string;
  model: string;
  baseUrl: string;
  apiKey: string | null;
}

export async function resolveTarget(task: Task, config: AIConfig): Promise<Target | null> {
  const override = config.taskModels?.[task];
  let providerId = config.activeProvider;
  let model = "";
  if (override && override !== "auto") {
    providerId = override.provider;
    model = override.model;
  }
  const descriptor = getProvider(providerId);
  const pc = config.providers?.[providerId];
  if (!descriptor || !pc || !pc.enabled) return null;
  if (descriptor.paid !== false && !config.allowPaid) return null;
  model = model || pc.selectedModel || descriptor.defaultModel;
  if (!model) return null;
  const resolvedBaseUrl = resolveBaseUrl(descriptor, pc.baseUrl);
  let resolvedHost = "";
  try {
    const parsedUrl = new URL(resolvedBaseUrl);
    const isLoopback = ["localhost", "127.0.0.1", "::1", "[::1]"].includes(parsedUrl.hostname.toLowerCase());
    if (parsedUrl.username || parsedUrl.password) return null;
    if (parsedUrl.protocol !== "https:" && !(parsedUrl.protocol === "http:" && isLoopback)) return null;
    resolvedHost = parsedUrl.hostname.toLowerCase();
  } catch {
    return null;
  }
  const isOpenRouter = providerId === "openrouter" || resolvedHost === "openrouter.ai" || resolvedHost.endsWith(".openrouter.ai");
  if (isOpenRouter && !model.endsWith(":free") && !config.allowPaid) return null;
  const apiKey = await getCredential(providerId);
  if (descriptor.requiresKey && !apiKey) return null;
  return { providerId, model, baseUrl: resolvedBaseUrl, apiKey };
}

export interface UsageRecord {
  ts: string;
  task: Task;
  provider: string;
  model: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  latencyMs: number;
  success: boolean;
  errorKind?: ErrorKind;
  estimatedCost: null; // Never invent pricing.
}

export async function recordUsage(record: UsageRecord): Promise<void> {
  return new Promise((resolve) => {
    chrome.storage.local.get([USAGE_KEY], (r: any) => {
      const list: UsageRecord[] = r?.[USAGE_KEY] || [];
      list.push(record);
      const trimmed = list.slice(-500);
      chrome.storage.local.set({ [USAGE_KEY]: trimmed }, resolve);
    });
  });
}

export async function getUsage(): Promise<UsageRecord[]> {
  return new Promise((resolve) => {
    chrome.storage.local.get([USAGE_KEY], (r: any) => resolve(r?.[USAGE_KEY] || []));
  });
}

export interface Generated {
  success: boolean;
  content: string;
  usage: { promptTokens: number; completionTokens: number; totalTokens: number };
  servedBy: { provider: string; model: string };
  fallbackUsed: boolean;
  notice?: string;
  errorKind?: ErrorKind;
  message?: string;
}

async function attempt(target: Target, task: Task, system: string, user: string, config: AIConfig): Promise<Generated> {
  const descriptor = getProvider(target.providerId);
  if (!descriptor) throw new Error("Unknown provider");
  const started = Date.now();
  let url: string;
  let init: RequestInit;
  if (target.providerId === "ollama") {
    // Support three secure Ollama paths:
    // 1. Local Companion (127.0.0.1:11435) if token configured
    // 2. Direct Local Ollama (127.0.0.1:11434/api/chat, think=false) in service worker
    // 3. Authenticated backend gateway (${backendUrl}/api/v1/ai/chat/completions)
    const localGw = await new Promise<any>((resolve) =>
      chrome.storage.local.get(["ai_backend_url", "backendUrl"], (r: any) => resolve(r || {}))
    );
    const backendUrl = String(
      localGw.ai_backend_url || localGw.backendUrl || "http://localhost:8000"
    ).replace(/\/+$/, "");
    const backendOrigin = new URL(backendUrl);
    const localBackend = backendOrigin.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]", "::1"].includes(backendOrigin.hostname);
    if ((!localBackend && backendOrigin.protocol !== "https:") || backendOrigin.username || backendOrigin.password || backendOrigin.search || backendOrigin.hash) {
      const err: any = new Error("Use HTTPS for a remote backend gateway. HTTP is permitted only for localhost.");
      err.kind = "unconfigured";
      throw err;
    }
    const sessionToken = await getCredential("backend_session");
    const companionToken = await getCredential("local_companion");
    const mode = config.ollamaMode || "auto";

    if (mode === "backend" || (mode === "auto" && sessionToken && !companionToken && localBackend)) {
      if (!sessionToken) {
        const err: any = new Error("Connect your backend session in AI Settings before using the backend Ollama gateway.");
        err.kind = "unconfigured";
        throw err;
      }
      url = `${backendUrl}/api/v1/ai/chat/completions`;
      init = {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${sessionToken}`,
        },
        body: JSON.stringify({
          model: target.model,
          messages: [{ role: "system", content: system }, { role: "user", content: user }],
          temperature: config.temperature,
          max_tokens: config.maxTokens,
          stream: false,
        }),
      };
    } else if (companionToken) {
      url = "http://127.0.0.1:11435/v1/chat/completions";
      init = {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${companionToken}`,
        },
        body: JSON.stringify({
          model: target.model,
          messages: [{ role: "system", content: system }, { role: "user", content: user }],
          temperature: config.temperature,
          max_tokens: config.maxTokens,
          think: false,
        }),
      };
    } else {
      const baseOllama = (target.baseUrl || "http://127.0.0.1:11434/v1").replace(/\/v1\/?$/, "");
      url = `${baseOllama}/api/chat`;
      init = {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: target.model,
          messages: [{ role: "system", content: system }, { role: "user", content: user }],
          stream: false,
          think: false,
          options: { temperature: config.temperature, num_predict: config.maxTokens },
        }),
      };
    }
  } else {
    const built = buildChatRequest({
      provider: descriptor,
      baseUrl: target.baseUrl,
      apiKey: target.apiKey || "",
      model: target.model,
      system,
      user,
      temperature: config.temperature,
      maxTokens: config.maxTokens,
      timeoutMs: config.timeoutMs,
    });
    url = built.url;
    init = built.init;
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), config.timeoutMs);
  console.log("[JobPilot Pro] AI Router: Starting fetch to", url);
  try {
    const response = await fetch(url, { ...init, signal: controller.signal });
    console.log("[JobPilot Pro] AI Router: Fetch completed, status:", response.status);
    const text = await response.text();
    if (!response.ok) {
      const kind: ErrorKind = target.providerId === "ollama" && (response.status === 401 || response.status === 403)
        ? "auth_required"
        : classifyAIError(response.status, text, undefined, descriptor.requiresKey);
      const err: any = new Error(friendlyError(kind, response.status));
      err.kind = kind;
      err.status = response.status;
      throw err;
    }
    const rawBody = JSON.parse(text);
    const normalizedBody = rawBody?.message?.content !== undefined && !rawBody?.choices
      ? {
          choices: [{ message: { content: rawBody.message.content } }],
          usage: {
            prompt_tokens: rawBody.prompt_eval_count || 0,
            completion_tokens: rawBody.eval_count || 0,
            total_tokens: (rawBody.prompt_eval_count || 0) + (rawBody.eval_count || 0),
          },
        }
      : rawBody;
    const parsed = parseChatResponse(descriptor.chatStyle, normalizedBody);
    if (!parsed.content) {
      const err: any = new Error("The provider returned an empty response.");
      err.kind = "invalid_json";
      throw err;
    }
    await recordUsage({
      ts: new Date().toISOString(), task, provider: target.providerId, model: target.model,
      ...parsed.usage, latencyMs: Date.now() - started, success: true, estimatedCost: null,
    });
    return {
      success: true,
      content: parsed.content,
      usage: parsed.usage,
      servedBy: { provider: target.providerId, model: target.model },
      fallbackUsed: false,
    };
  } catch (error: any) {
    console.log("[JobPilot Pro] AI Router: Fetch error:", error.message, error.name);
    const kind: ErrorKind = error.kind || classifyAIError(error.status ?? null, "", error);
    await recordUsage({
      ts: new Date().toISOString(), task, provider: target.providerId, model: target.model,
      promptTokens: 0, completionTokens: 0, totalTokens: 0,
      latencyMs: Date.now() - started, success: false, errorKind: kind, estimatedCost: null,
    });
    error.kind = kind;
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

/** Generate a response with at most one fallback attempt. Never retries invalid keys. */
export async function generateWithRouter(
  task: Task,
  system: string,
  user: string,
  configOverride?: Partial<AIConfig>
): Promise<Generated> {
  const base = await getAIConfig();
  const config = { ...base, ...configOverride } as AIConfig;
  const primary = await resolveTarget(task, config);
  if (!primary) {
    return {
      success: false, content: "", usage: { promptTokens: 0, completionTokens: 0, totalTokens: 0 },
      servedBy: { provider: "", model: "" }, fallbackUsed: false,
      errorKind: "unconfigured", message: "No configured model is available for this task. Add a provider in AI Settings.",
    } as Generated;
  }

  try {
    let result = await attempt(primary, task, system, user, config);
    return result;
  } catch (primaryError: any) {
    // Honor per-task fallback before global fallbackProvider; never retry invalid keys or insufficient credits.
    const taskFallback = config.taskFallbacks?.[task];
    const fallbackProviderId = taskFallback?.provider || config.fallbackProvider;
    if (!isRetryable(primaryError.kind as ErrorKind) || !fallbackProviderId || fallbackProviderId === primary.providerId) {
      return {
        success: false, content: "", usage: { promptTokens: 0, completionTokens: 0, totalTokens: 0 },
        servedBy: { provider: primary.providerId, model: primary.model }, fallbackUsed: false,
        errorKind: primaryError.kind, message: primaryError.message || friendlyError(primaryError.kind, primaryError.status),
      };
    }
    const fallbackConfig: AIConfig = {
      ...config,
      activeProvider: fallbackProviderId,
      fallbackProvider: null,
      taskModels: taskFallback
        ? { ...config.taskModels, [task]: { provider: taskFallback.provider, model: taskFallback.model } }
        : { ...config.taskModels, [task]: "auto" },
    };
    const fallbackTarget = await resolveTarget(task, fallbackConfig);
    if (!fallbackTarget || fallbackTarget.providerId === primary.providerId) {
      return {
        success: false, content: "", usage: { promptTokens: 0, completionTokens: 0, totalTokens: 0 },
        servedBy: { provider: primary.providerId, model: primary.model }, fallbackUsed: false,
        errorKind: primaryError.kind, message: primaryError.message || friendlyError(primaryError.kind, primaryError.status),
      };
    }
    try {
      const result = await attempt(fallbackTarget, task, system, user, config);
      return {
        ...result,
        fallbackUsed: true,
        notice: `Primary model failed (${primaryError.kind}); completed with ${fallbackTarget.providerId} / ${fallbackTarget.model}.`,
      };
    } catch (fallbackError: any) {
      return {
        success: false, content: "", usage: { promptTokens: 0, completionTokens: 0, totalTokens: 0 },
        servedBy: { provider: primary.providerId, model: primary.model }, fallbackUsed: true,
        errorKind: fallbackError.kind || primaryError.kind,
        message: `Primary and fallback models both failed: ${fallbackError.message}`,
      };
    }
  }
}

export interface UsageSummary {
  requestsToday: number;
  totalRequests: number;
  failedRequests: number;
  totalTokens: number;
  averageLatencyMs: number;
  byProvider: Record<string, number>;
  byTask: Record<string, number>;
  estimatedCost: null;
}

export function summarizeUsage(records: UsageRecord[]): UsageSummary {
  const today = new Date().toISOString().slice(0, 10);
  const byProvider: Record<string, number> = {};
  const byTask: Record<string, number> = {};
  let todayCount = 0, failed = 0, tokens = 0, latency = 0;
  for (const r of records) {
    if (r.ts.slice(0, 10) === today) todayCount++;
    if (!r.success) failed++;
    tokens += r.totalTokens || 0;
    latency += r.latencyMs || 0;
    byProvider[r.provider] = (byProvider[r.provider] || 0) + 1;
    byTask[r.task] = (byTask[r.task] || 0) + 1;
  }
  return {
    requestsToday: todayCount,
    totalRequests: records.length,
    failedRequests: failed,
    totalTokens: tokens,
    averageLatencyMs: records.length ? Math.round(latency / records.length) : 0,
    byProvider,
    byTask,
    estimatedCost: null,
  };
}
