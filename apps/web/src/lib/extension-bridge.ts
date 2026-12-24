"use client";

/**
 * Secure Frontend <-> Chrome Extension & Local Companion Bridge.
 *
 * Allows a locally or Vercel-hosted JobPilot Pro frontend to run local Ollama
 * inference via the user's Chrome extension service worker (window.postMessage)
 * or optional 127.0.0.1:11435 companion without exposing Ollama publicly or
 * sending resume data to remote servers unless the user explicitly consents.
 */

export interface BridgeAIStatus {
  available: boolean;
  via: "extension" | "companion" | "none";
  activeProvider?: string;
  selectedModel?: string;
  allowPaid?: boolean;
  ollamaReachable?: boolean;
  ollamaModels?: string[];
  tokenRequired?: boolean;
  error?: string;
}

export interface BridgeChatResult {
  content: string;
  servedBy?: { provider: string; model: string };
  usage?: { promptTokens: number; completionTokens: number; totalTokens: number };
  fallbackUsed?: boolean;
}

const HOSTED_CONSENT_KEY = "jobpilot_hosted_ai_consent";
const COMPANION_TOKEN_KEY = "jobpilot_companion_token";
const COMPANION_URL = "http://127.0.0.1:11435";

export function getHostedAIConsent(): boolean {
  if (typeof window === "undefined") return false;
  return window.localStorage.getItem(HOSTED_CONSENT_KEY) === "true";
}

export function setHostedAIConsent(consented: boolean): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(HOSTED_CONSENT_KEY, consented ? "true" : "false");
}

export function getCompanionToken(): string {
  if (typeof window === "undefined") return "";
  return window.sessionStorage.getItem(COMPANION_TOKEN_KEY) || "";
}

export function setCompanionToken(token: string): void {
  if (typeof window === "undefined") return;
  const trimmed = token.trim();
  if (trimmed) window.sessionStorage.setItem(COMPANION_TOKEN_KEY, trimmed);
  else window.sessionStorage.removeItem(COMPANION_TOKEN_KEY);
}

function postToExtension<T = unknown>(
  action: "PING" | "AI_STATUS" | "AI_CHAT",
  payload: Record<string, unknown> = {},
  timeoutMs = 1500,
): Promise<{ ok: boolean; data?: T; error?: string }> {
  if (typeof window === "undefined") {
    return Promise.resolve({ ok: false, error: "Window unavailable" });
  }
  const requestId = `jp-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  const targetOrigin = window.location.origin;

  return new Promise((resolve) => {
    let settled = false;
    const timer = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      window.removeEventListener("message", onMessage);
      resolve({ ok: false, error: "Extension bridge not detected on this origin" });
    }, timeoutMs);

    function onMessage(event: MessageEvent) {
      if (event.source !== window || event.origin !== targetOrigin) return;
      const msg = event.data;
      if (
        !msg ||
        typeof msg !== "object" ||
        msg.channel !== "JOBPILOT_EXTENSION_BRIDGE" ||
        msg.direction !== "extension_to_page" ||
        msg.requestId !== requestId
      ) {
        return;
      }
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      window.removeEventListener("message", onMessage);
      resolve({ ok: Boolean(msg.ok), data: msg.data as T, error: msg.error || undefined });
    }

    window.addEventListener("message", onMessage);
    window.postMessage(
      {
        channel: "JOBPILOT_EXTENSION_BRIDGE",
        direction: "page_to_extension",
        requestId,
        action,
        payload,
      },
      targetOrigin,
    );
  });
}

export async function checkLocalBridgeStatus(): Promise<BridgeAIStatus> {
  const ext = await postToExtension<{
    activeProvider?: string;
    selectedModel?: string;
    allowPaid?: boolean;
    ollamaReachable?: boolean;
    ollamaModels?: string[];
  }>("AI_STATUS", {}, 1200);
  if (ext.ok && ext.data) {
    return { available: true, via: "extension", ...ext.data };
  }

  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 1500);
    const resp = await fetch(`${COMPANION_URL}/health`, {
      signal: controller.signal,
      cache: "no-store",
    });
    window.clearTimeout(timer);
    if (resp.ok) {
      const body = await resp.json();
      const ollamaOk = Boolean(body?.ok && body?.ollama_reachable);
      const token = getCompanionToken();
      let models: string[] = [];
      let tokenValid = Boolean(token);
      let modelErr = "";
      if (ollamaOk && token) {
        try {
          const mResp = await fetch(`${COMPANION_URL}/v1/models`, {
            headers: { Authorization: `Bearer ${token}` },
            cache: "no-store",
          });
          if (mResp.ok) {
            const mBody = await mResp.json();
            models = Array.isArray(mBody?.models) ? mBody.models : [];
          } else if (mResp.status === 401) {
            tokenValid = false;
            modelErr = "Companion token rejected (check ~/.jobpilot-companion-token).";
          }
        } catch {
          // Ignore model listing error
        }
      }
      return {
        available: ollamaOk && tokenValid,
        via: "companion",
        activeProvider: "ollama",
        selectedModel: models[0] || "qwen2.5:3b",
        ollamaReachable: ollamaOk,
        ollamaModels: models,
        tokenRequired: !tokenValid,
        error: !ollamaOk
          ? "Companion is running, but local Ollama (127.0.0.1:11434) is offline."
          : !tokenValid
            ? modelErr || "Enter your local companion token from ~/.jobpilot-companion-token."
            : undefined,
      };
    }
  } catch {
    // Local companion not running
  }

  return {
    available: false,
    via: "none",
    error: ext.error || "Neither extension bridge nor local companion (127.0.0.1:11435) responded.",
  };
}

export async function generateViaLocalBridge(
  task: string,
  system: string,
  user: string,
  timeoutMs = 180_000,
  model = "qwen2.5:3b",
  hostedConsent = false,
): Promise<BridgeChatResult> {
  const ext = await postToExtension<BridgeChatResult>(
    "AI_CHAT",
    { task, system, user, hostedConsent },
    timeoutMs,
  );
  if (ext.ok && ext.data?.content) {
    return ext.data;
  }

  const companionToken = getCompanionToken();
  if (companionToken) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await fetch(`${COMPANION_URL}/v1/chat/completions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${companionToken}`,
        },
        body: JSON.stringify({
          model,
          messages: [
            { role: "system", content: system },
            { role: "user", content: user },
          ],
          max_tokens: 1024,
          temperature: 0.3,
          think: false,
        }),
        signal: controller.signal,
      });
      if (!resp.ok) {
        const text = await resp.text();
        throw new Error(text || `Companion HTTP ${resp.status}`);
      }
      const data = await resp.json();
      const content = data?.choices?.[0]?.message?.content || "";
      if (!content) throw new Error("Companion returned empty response");
      return {
        content,
        servedBy: { provider: "ollama-companion", model: data.model || model },
        usage: {
          promptTokens: data?.usage?.prompt_tokens || 0,
          completionTokens: data?.usage?.completion_tokens || 0,
          totalTokens: data?.usage?.total_tokens || 0,
        },
      };
    } finally {
      window.clearTimeout(timer);
    }
  }

  throw new Error(
    ext.error ||
      "Local AI bridge unavailable. Enter your companion token in AI & settings or allow this site in the extension.",
  );
}
