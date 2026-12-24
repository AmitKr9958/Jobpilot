"use client";

export const TOKEN_KEY = "jobpilot_access_token";
export const USER_KEY = "jobpilot_user";

export interface SessionUser {
  id: number;
  email: string;
  full_name?: string | null;
  role: string;
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function apiBase(): string {
  const configured = (process.env.NEXT_PUBLIC_API_URL || "").trim().replace(/\/+$/, "");
  if (configured) {
    try {
      const parsed = new URL(configured);
      if (parsed.protocol === "https:" || parsed.protocol === "http:") {
        return configured;
      }
    } catch {
      return "";
    }
  }
  // Never embed a localhost/127.0.0.1 fallback inside production bundles.
  if (process.env.NODE_ENV === "development" && typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host === "localhost" || host === "127.0.0.1") {
      return `http://${host}:8000`;
    }
  }
  return "";
}

export function apiBaseLabel(): string {
  const base = apiBase();
  return base || "Not configured (set NEXT_PUBLIC_API_URL)";
}

export const EXPIRED_KEY = "jobpilot_session_expired";

/**
 * A token is unusable unless it parses and has not expired.
 *
 * This check lives in the API module (not the provider) so that *every* token
 * read — bootstrap, guard, or in-flight request — reaches the same conclusion.
 */
export function isTokenExpired(token: string): boolean {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return true;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const payload = JSON.parse(atob(base64)) as { exp?: number };
    if (typeof payload.exp !== "number") return true;
    return payload.exp * 1000 <= Date.now() + 5_000;
  } catch {
    return true;
  }
}

/**
 * Durable, synchronous reason marker.
 *
 * The expired reason must outlive the token purge.  Keeping it in
 * sessionStorage (per tab) means no React state update ordering, network
 * timing, or concurrent 401 can lose it.
 */
export function markExpiredReason(): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.setItem(EXPIRED_KEY, "1");
}

export function hasExpiredReason(): boolean {
  if (typeof window === "undefined") return false;
  return window.sessionStorage.getItem(EXPIRED_KEY) === "1";
}

export function clearExpiredReason(): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.removeItem(EXPIRED_KEY);
}

/**
 * Read the access token, purging it deterministically if it has expired.
 *
 * Purging here — rather than in a provider effect — guarantees the marker is
 * already set before any guard or redirect can decide between
 * ``/login?reason=expired`` and a plain ``/login?next=…``.
 */
export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  const raw = window.sessionStorage.getItem(TOKEN_KEY);
  if (!raw) return null;
  if (isTokenExpired(raw)) {
    markExpiredReason();
    clearSession();
    return null;
  }
  return raw;
}

export function getStoredUser(): SessionUser | null {
  if (typeof window === "undefined") return null;
  const raw = window.sessionStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as SessionUser;
  } catch {
    return null;
  }
}

let pendingExpiredRedirect = false;

export function storeSession(token: string, user: SessionUser): void {
  pendingExpiredRedirect = false;
  window.sessionStorage.setItem(TOKEN_KEY, token);
  window.sessionStorage.setItem(USER_KEY, JSON.stringify(user));
  clearExpiredReason();
}

export function clearSession(): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.removeItem(TOKEN_KEY);
  window.sessionStorage.removeItem(USER_KEY);
}

export function resetExpiredRedirect(): void {
  pendingExpiredRedirect = false;
}

/** True when this tab had a session that expired (before or during a request). */
export function isExpiredSession(): boolean {
  return pendingExpiredRedirect || hasExpiredReason();
}

async function parseError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") return body.detail;
    if (Array.isArray(body?.detail)) {
      return body.detail
        .map((item: { msg?: string; loc?: unknown[] }) =>
          item?.msg ? `${(item.loc || []).slice(-1).join(".")}: ${item.msg}` : "Invalid input",
        )
        .join("; ");
    }
  } catch {
    // Fall through to the HTTP status.
  }
  return `Request failed (HTTP ${response.status})`;
}

export async function api<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = 45_000,
): Promise<T> {
  const base = apiBase();
  if (!base) {
    throw new ApiError(
      0,
      "The backend URL is not configured. Set NEXT_PUBLIC_API_URL for this deployment.",
    );
  }
  const headers = new Headers(init.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(0, "The request timed out. The local AI may still be loading its model.");
    }
    throw new ApiError(0, "Cannot reach the backend. Check that it is running and CORS allows this origin.");
  } finally {
    window.clearTimeout(timer);
  }

  if (response.status === 401 && !path.startsWith("/api/v1/auth/login")) {
    const hadToken = Boolean(getToken()) || isExpiredSession();
    if (hadToken) {
      markExpiredReason();
      pendingExpiredRedirect = true;
    }
    clearSession();
    window.dispatchEvent(new CustomEvent("jobpilot:unauthorized", { detail: { hadToken } }));
  }
  if (!response.ok) {
    throw new ApiError(response.status, await parseError(response));
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function downloadAuthenticatedFile(
  path: string,
  fallbackFilename: string,
  timeoutMs = 60_000,
): Promise<void> {
  const base = apiBase();
  if (!base) {
    throw new ApiError(
      0,
      "The backend URL is not configured. Set NEXT_PUBLIC_API_URL for this deployment.",
    );
  }
  const headers = new Headers();
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, {
      headers,
      signal: controller.signal,
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(0, "Download timed out.");
    }
    throw new ApiError(0, "Cannot reach the backend for download.");
  } finally {
    window.clearTimeout(timer);
  }

  if (response.status === 401) {
    const hadToken = Boolean(getToken()) || isExpiredSession();
    if (hadToken) {
      markExpiredReason();
      pendingExpiredRedirect = true;
    }
    clearSession();
    window.dispatchEvent(new CustomEvent("jobpilot:unauthorized", { detail: { hadToken } }));
  }
  if (!response.ok) {
    throw new ApiError(response.status, await parseError(response));
  }

  const disp = response.headers.get("Content-Disposition") || "";
  const match = disp.match(/filename="?([^";]+)"?/i);
  const filename = (match?.[1] || fallbackFilename).replace(/[/\\]/g, "_");
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function loginRequest(email: string, password: string) {
  const body = new URLSearchParams({ username: email, password });
  return api<{ access_token: string; token_type: string; user: SessionUser }>(
    "/api/v1/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString(),
    },
  );
}

export async function registerRequest(
  email: string,
  password: string,
  fullName: string,
) {
  return api<{ access_token: string; token_type: string; user: SessionUser }>(
    "/api/v1/auth/register",
    {
      method: "POST",
      body: JSON.stringify({ email, password, full_name: fullName || undefined }),
    },
  );
}
