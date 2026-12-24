"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Bot,
  CheckCircle2,
  CircleSlash,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AIProviderManager } from "@/components/ai-provider-manager";
import {
  Badge,
  Card,
  ErrorBanner,
  Loading,
  PageHeader,
  buttonPrimary,
  buttonSecondary,
} from "@/components/ui";
import { ApiError, api, apiBaseLabel } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  type BridgeAIStatus,
  checkLocalBridgeStatus,
  generateViaLocalBridge,
  getCompanionToken,
  getHostedAIConsent,
  setCompanionToken,
  setHostedAIConsent,
} from "@/lib/extension-bridge";

interface Provider {
  id: string;
  name: string;
  kind: string;
  default_model?: string;
  approved_free_models?: string[];
  quota?: string;
  rate_limits?: string;
  context_window?: number;
  free: boolean;
  paid: boolean | null;
  requires_key: boolean;
  docs: string;
  privacy: string;
  enabled: boolean;
  configured: boolean;
}

interface AIUsageRow {
  id: number;
  usage_type: string;
  provider: string;
  model?: string | null;
  total_tokens: number;
  latency_seconds?: number | null;
  created_at: string;
}

interface Registry {
  active: {
    id: string;
    provider?: string;
    name: string;
    model: string;
    endpoint_host: string;
    api_key_configured: boolean;
    is_local: boolean;
    timeout_seconds: number;
    fallback_mode: string;
    privacy_notice?: string;
  };
  providers: Provider[];
  note: string;
}

interface Status {
  provider: string;
  model: string;
  configured?: boolean;
  reachable: boolean;
  model_available: boolean;
  is_local: boolean;
  models: string[];
  latency_seconds?: number;
  error?: string;
}

/** Editable subset of PreferencesRead shown on this page. */
interface PrefsForm {
  preferred_locations: string;
  target_designations: string;
  required_skills: string;
  min_salary: string;
  max_salary: string;
  remote_allowed: boolean;
  company_exclusions: string;
  skills_weight: number;
  experience_weight: number;
  location_weight: number;
  compensation_weight: number;
}

function SettingsContent() {
  const auth = useAuth();
  const [registry, setRegistry] = useState<Registry | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [bridgeStatus, setBridgeStatus] = useState<BridgeAIStatus | null>(null);
  const [bridgeBusy, setBridgeBusy] = useState(false);
  const [bridgeResult, setBridgeResult] = useState("");
  const [companionTok, setCompanionTok] = useState("");
  const [hostedConsent, setHostedConsentState] = useState(false);
  const [usageToday, setUsageToday] = useState<AIUsageRow[]>([]);
  const [usageTotal, setUsageTotal] = useState<AIUsageRow[]>([]);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordNotice, setPasswordNotice] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [prefs, setPrefs] = useState<PrefsForm | null>(null);
  const [prefsBusy, setPrefsBusy] = useState(false);
  const [prefsNotice, setPrefsNotice] = useState("");
  const [prefsError, setPrefsError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    setHostedConsentState(getHostedAIConsent());
    setCompanionTok(getCompanionToken());
    const [registryResult, statusResult, todayResult, allUsageResult, prefResult] = await Promise.allSettled([
      api<Registry>("/api/v1/ai/providers"),
      api<Status>("/api/v1/ai/status"),
      api<AIUsageRow[]>("/api/v1/ai-usage/usage-today"),
      api<AIUsageRow[]>("/api/v1/ai-usage"),
      api<{
        preferred_locations?: string;
        target_designations?: string;
        required_skills?: string;
        min_salary?: number | null;
        max_salary?: number | null;
        remote_allowed?: boolean;
        company_exclusions?: string;
        matching_weights_json?: string | null;
      }>("/api/v1/users/me/preferences"),
    ]);
    // The local companion (127.0.0.1:11435) is optional. We deliberately do
    // NOT probe it on page load: a refused localhost connection is expected
    // when it isn't installed and would only create console noise and a false
    // "something is broken" impression. The "Test local bridge" button is the
    // explicit, user-initiated probe.
    setBridgeStatus({
      available: false,
      via: "none",
      error: "Not checked yet. Select Test local bridge to probe the extension or local companion.",
    });
    if (registryResult.status === "fulfilled") setRegistry(registryResult.value);
    if (statusResult.status === "fulfilled") {
      setStatus(statusResult.value);
      setModels(statusResult.value.models ?? []);
      if (statusResult.value.reachable) {
        try {
          const modelsPayload = await api<{ models: string[] }>("/api/v1/ai/models");
          setModels(modelsPayload.models ?? []);
        } catch {
          // status.value.models already holds the last known list
        }
      }
    }
    if (todayResult.status === "fulfilled") setUsageToday(todayResult.value);
    if (allUsageResult.status === "fulfilled") setUsageTotal(allUsageResult.value);
    if (prefResult.status === "fulfilled") {
      const p = prefResult.value;
      let w = { skills_match: 0.25, experience_match: 0.2, location_match: 0.05, compensation_match: 0.1 };
      if (p.matching_weights_json) {
        try {
          w = { ...w, ...JSON.parse(p.matching_weights_json) };
        } catch { /* keep defaults */ }
      }
      setPrefs({
        preferred_locations: p.preferred_locations || "",
        target_designations: p.target_designations || "",
        required_skills: p.required_skills || "",
        min_salary: p.min_salary != null ? String(p.min_salary) : "",
        max_salary: p.max_salary != null ? String(p.max_salary) : "",
        remote_allowed: p.remote_allowed !== false,
        company_exclusions: p.company_exclusions || "",
        skills_weight: Math.round((w.skills_match ?? 0.25) * 100),
        experience_weight: Math.round((w.experience_match ?? 0.2) * 100),
        location_weight: Math.round((w.location_match ?? 0.05) * 100),
        compensation_weight: Math.round((w.compensation_match ?? 0.1) * 100),
      });
      setPrefsError("");
    } else {
      // Never present fallback values as if they were the user's saved data.
      setPrefs(null);
      setPrefsError(
        prefResult.reason instanceof ApiError
          ? prefResult.reason.detail
          : "Matching preferences could not be loaded.",
      );
    }
    const failure = [registryResult, statusResult].find(
      (result) => result.status === "rejected",
    );
    if (failure && failure.status === "rejected") {
      setError(
        failure.reason instanceof ApiError
          ? failure.reason.detail
          : "AI settings could not be loaded.",
      );
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function testLocalBridge() {
    setBridgeBusy(true);
    setError("");
    setBridgeResult("");
    try {
      setCompanionToken(companionTok);
      const res = await generateViaLocalBridge(
        "career_assistant",
        "Reply briefly.",
        "Reply with exactly: LOCAL_OLLAMA_OK",
        180_000,
      );
      setBridgeResult(`${res.servedBy?.provider || "local"} / ${res.servedBy?.model || "qwen2.5:3b"}: ${res.content}`);
      setBridgeStatus(await checkLocalBridgeStatus());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local bridge test failed.");
    } finally {
      setBridgeBusy(false);
    }
  }

  async function changePassword(event: React.FormEvent) {
    event.preventDefault();
    setPasswordBusy(true);
    setPasswordError("");
    setPasswordNotice("");
    try {
      const rotated = await api<{ access_token: string; token_type: string; user: { id: number; email: string; full_name?: string | null; role: string } }>(
        "/api/v1/auth/change-password",
        {
          method: "POST",
          body: JSON.stringify({
            current_password: currentPassword,
            new_password: newPassword,
          }),
        },
      );
      if (rotated?.access_token && rotated?.user) {
        auth.signIn(rotated.access_token, rotated.user);
      }
      setCurrentPassword("");
      setNewPassword("");
      setPasswordNotice("Password updated cleanly and session token rotated.");
    } catch (err) {
      setPasswordError(err instanceof ApiError ? err.detail : "Password update failed.");
    } finally {
      setPasswordBusy(false);
    }
  }

  async function savePreferences(event: React.FormEvent) {
    event.preventDefault();
    if (!prefs) return;
    setPrefsBusy(true);
    setPrefsError("");
    setPrefsNotice("");
    try {
      await api("/api/v1/users/me/preferences", {
        method: "PUT",
        body: JSON.stringify({
          preferred_locations: prefs.preferred_locations,
          target_designations: prefs.target_designations,
          required_skills: prefs.required_skills,
          min_salary: prefs.min_salary.trim() ? Number(prefs.min_salary) : null,
          max_salary: prefs.max_salary.trim() ? Number(prefs.max_salary) : null,
          remote_allowed: prefs.remote_allowed,
          company_exclusions: prefs.company_exclusions,
          matching_weights_json: JSON.stringify({
            skills_match: Math.max(0.01, prefs.skills_weight / 100),
            experience_match: Math.max(0.01, prefs.experience_weight / 100),
            location_match: Math.max(0.01, prefs.location_weight / 100),
            compensation_match: Math.max(0.01, prefs.compensation_weight / 100),
          }),
        }),
      });
      setPrefsNotice("Job matching preferences saved.");
    } catch (err) {
      setPrefsError(err instanceof ApiError ? err.detail : "Could not save preferences.");
    } finally {
      setPrefsBusy(false);
    }
  }

  async function testConnection() {
    setTesting(true);
    setError("");
    setTestResult("");
    try {
      const result = await api<{ content: string; provider: string; model: string }>(
        "/api/v1/ai/test",
        { method: "POST", body: JSON.stringify({ hosted_consent: getHostedAIConsent() }) },
        320_000,
      );
      setTestResult(`${result.provider} / ${result.model}: ${result.content}`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "AI test failed.");
    } finally {
      setTesting(false);
    }
  }

  return (
    <>
      <PageHeader
        title="AI & settings"
        description="Configure your own AI providers, encrypted API keys, models and per-task routing. Local Ollama is the default."
        actions={
          <button type="button" onClick={() => void load()} className={buttonSecondary}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </button>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      {loading ? (
        <Loading label="Checking provider status…" />
      ) : (
        <>
        <div className="mb-6">
          <AIProviderManager />
        </div>
        <div className="grid gap-6 xl:grid-cols-[1.2fr_1fr]">
          <div className="space-y-6">
            <Card className="p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Bot className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                  <h2 className="font-semibold">Active provider</h2>
                </div>
                <Badge tone={status?.reachable ? "green" : "amber"}>
                  {status?.configured === false
                    ? "not configured"
                    : status?.reachable
                      ? "reachable"
                      : "not reachable"}
                </Badge>
              </div>
              <dl className="mt-4 grid gap-3 sm:grid-cols-2">
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Provider</dt>
                  <dd className="mt-1 text-sm font-medium">
                    {registry?.active.name || status?.provider || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Model</dt>
                  <dd className="mt-1 text-sm font-medium">
                    {registry?.active.model || status?.model || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Endpoint host</dt>
                  <dd className="mt-1 break-all text-sm font-medium">
                    {registry?.active.endpoint_host || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Timeout</dt>
                  <dd className="mt-1 text-sm font-medium">
                    {registry?.active.timeout_seconds ?? "—"}s
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Credential</dt>
                  <dd className="mt-1 text-sm font-medium">
                    {registry?.active.api_key_configured ? "configured (hidden)" : "not required / not set"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Privacy</dt>
                  <dd className="mt-1 text-sm font-medium">
                    {registry?.active.is_local ? "This computer" : "Hosted provider"}
                  </dd>
                </div>
              </dl>

              {status && !status.reachable ? (
                <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
                  {status.error || "Start Ollama and make sure the configured model is installed."}
                </p>
              ) : null}

              {status?.reachable ? (
                <p className="mt-4 flex items-center gap-2 text-sm text-emerald-700">
                  <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                  Model {status.model_available ? "is installed" : "is not in the server list"}
                  {status.latency_seconds ? ` · discovery ${status.latency_seconds}s` : ""}
                </p>
              ) : null}

              <button
                type="button"
                onClick={() => void testConnection()}
                disabled={testing}
                className={`${buttonPrimary} mt-4`}
              >
                {testing ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Sparkles className="h-4 w-4" aria-hidden="true" />
                )}
                {testing ? "Waiting for real inference…" : "Test real connection"}
              </button>
              <p className="mt-2 text-xs text-slate-500">
                This sends one tiny prompt through the provider. A cold local model can take
                several minutes.
              </p>
              {testResult ? (
                <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-800">
                  {testResult}
                </p>
              ) : null}
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Available models</h2>
              <p className="mt-1 text-sm text-slate-500">
                Only models allowed by the backend&apos;s server-side allowlist appear here.
              </p>
              {models.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">No allowed model discovered.</p>
              ) : (
                <ul className="mt-3 flex flex-wrap gap-2">
                  {models.map((model) => (
                    <li key={model} className="rounded-full bg-slate-100 px-2 py-1 text-xs">
                      {model}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Provider registry</h2>
              <p className="mt-1 text-sm text-slate-500">{registry?.note}</p>
              <ul className="mt-4 divide-y divide-slate-100">
                {registry?.providers.map((provider) => (
                  <li key={provider.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-start sm:justify-between">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-medium">{provider.name}</p>
                        {provider.enabled ? <Badge tone="green">active</Badge> : null}
                        {provider.requires_key ? <Badge tone="amber">key required</Badge> : null}
                        {provider.free ? <Badge tone="indigo">free tier</Badge> : null}
                      </div>
                      <p className="mt-1 max-w-xl text-xs text-slate-500">{provider.privacy}</p>
                      {provider.default_model ? (
                        <p className="mt-1 text-xs text-slate-600">
                          Default: <code>{provider.default_model}</code>
                          {provider.quota ? ` · ${provider.quota}` : ""}
                        </p>
                      ) : null}
                    </div>
                    <a
                      href={provider.docs}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="text-xs font-medium text-indigo-700 hover:underline"
                    >
                      Official docs
                    </a>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <div className="space-y-6">
            <Card className="p-5">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-600" aria-hidden="true" />
                <h2 className="font-semibold">Configuration rules</h2>
              </div>
              <ul className="mt-3 space-y-2 text-sm text-slate-600">
                <li>Local Ollama is the default and expected provider.</li>
                <li>Hosted providers are opt-in through Render or local secrets.</li>
                <li>No paid provider is selected automatically.</li>
                <li>API keys are never sent to the browser.</li>
                <li>Resume text is not stored in usage-log content by default.</li>
              </ul>
              <p className="mt-4 rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-600">
                AI_PROVIDER=ollama
                <br />
                AI_BASE_URL=http://127.0.0.1:11434/v1
                <br />
                AI_MODEL=qwen2.5:3b
                <br />
                AI_TIMEOUT_SECONDS=300
              </p>
              <p className="mt-2 text-xs text-slate-500">
                Set these in Render&apos;s environment for a hosted backend. A Render
                container cannot reach your home computer at 127.0.0.1.
              </p>
            </Card>

            <Card className="p-5">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-semibold">Local Ollama bridge</h2>
                <Badge tone={bridgeStatus?.available ? "green" : "slate"}>
                  {bridgeStatus?.available ? `connected (${bridgeStatus.via})` : "not checked"}
                </Badge>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Lets a hosted Vercel frontend reach your local Ollama via the Chrome extension
                service worker or local companion (<code>127.0.0.1:11435</code>) without exposing port 11434.
              </p>
              {bridgeStatus?.ollamaModels?.length ? (
                <p className="mt-2 text-xs text-slate-600">
                  Local models: {bridgeStatus.ollamaModels.join(", ")}
                </p>
              ) : null}
              <label className="mt-3 block">
                <span className="mb-1 block text-xs font-medium text-slate-600">
                  Local companion token (optional, stored in sessionStorage only)
                </span>
                <input
                  type="password"
                  value={companionTok}
                  onChange={(e) => {
                    const nextTok = e.target.value;
                    setCompanionTok(nextTok);
                    setCompanionToken(nextTok);
                  }}
                  placeholder="From ~/.jobpilot-companion-token"
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
              </label>
              <button
                type="button"
                onClick={() => void testLocalBridge()}
                disabled={bridgeBusy}
                className={`${buttonSecondary} mt-3`}
              >
                {bridgeBusy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
                {bridgeBusy ? "Testing local bridge…" : "Test local bridge"}
              </button>
              {bridgeResult ? (
                <p className="mt-2 rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-xs text-emerald-800">
                  {bridgeResult}
                </p>
              ) : null}
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Privacy &amp; usage controls</h2>
              <label className="mt-3 flex items-start gap-2 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={hostedConsent}
                  onChange={(e) => {
                    setHostedConsentState(e.target.checked);
                    setHostedAIConsent(e.target.checked);
                  }}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300"
                />
                <span>
                  Allow sending resume/job prompts to an explicitly configured hosted free AI provider
                  when local Ollama is offline (off by default).
                </span>
              </label>
              <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
                <div className="rounded-lg bg-slate-50 p-2">
                  <dt className="text-[11px] text-slate-500">Today</dt>
                  <dd className="text-sm font-semibold">{usageToday.length}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-2">
                  <dt className="text-[11px] text-slate-500">Total calls</dt>
                  <dd className="text-sm font-semibold">{usageTotal.length}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-2">
                  <dt className="text-[11px] text-slate-500">Total tokens</dt>
                  <dd className="text-sm font-semibold">
                    {usageTotal.reduce((acc, r) => acc + (r.total_tokens || 0), 0)}
                  </dd>
                </div>
              </dl>
              {usageToday.length >= 40 ? (
                <p className="mt-2 rounded bg-amber-50 p-2 text-xs text-amber-800">
                  High daily usage ({usageToday.length} calls today). Free hosted providers enforce daily limits.
                </p>
              ) : null}
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Job discovery &amp; matching preferences</h2>
              {prefs ? (
                <>
              <p className="mt-1 text-xs text-slate-500">
                Feeds deterministic match weights, salary guardrails, and target locations. The dedicated page is{" "}
                <Link href="/settings/preferences" className="font-medium text-indigo-700 hover:underline">
                  Settings → job search preferences
                </Link>
                .
              </p>
              <form onSubmit={savePreferences} className="mt-3 space-y-2.5 text-sm">
                <label className="block">
                  <span className="text-xs font-medium text-slate-600">Preferred locations</span>
                  <input
                    value={prefs.preferred_locations}
                    onChange={(e) => setPrefs((p) => (p ? { ...p, preferred_locations: e.target.value } : p))}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </label>
                <label className="block">
                  <span className="text-xs font-medium text-slate-600">Target roles / designations</span>
                  <input
                    value={prefs.target_designations}
                    onChange={(e) => setPrefs((p) => (p ? { ...p, target_designations: e.target.value } : p))}
                    placeholder="Data Analyst, BI Engineer, Backend Engineer"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </label>
                <label className="block">
                  <span className="text-xs font-medium text-slate-600">Core required skills (comma-separated)</span>
                  <input
                    value={prefs.required_skills}
                    onChange={(e) => setPrefs((p) => (p ? { ...p, required_skills: e.target.value } : p))}
                    placeholder="Python, SQL, Power BI, FastAPI"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </label>
                <label className="block">
                  <span className="text-xs font-medium text-slate-600">Excluded companies (comma-separated)</span>
                  <input
                    value={prefs.company_exclusions}
                    onChange={(e) => setPrefs((p) => (p ? { ...p, company_exclusions: e.target.value } : p))}
                    placeholder="Companies to filter out"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </label>
                <div className="grid grid-cols-2 gap-2">
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Min salary (INR / year)</span>
                    <input
                      type="number"
                      min={0}
                      value={prefs.min_salary}
                      onChange={(e) => setPrefs((p) => (p ? { ...p, min_salary: e.target.value } : p))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                    />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Max salary (INR / year)</span>
                    <input
                      type="number"
                      min={0}
                      value={prefs.max_salary}
                      onChange={(e) => setPrefs((p) => (p ? { ...p, max_salary: e.target.value } : p))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                    />
                  </label>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <label className="block">
                    <span className="text-slate-600">Skills weight ({prefs.skills_weight}%)</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={prefs.skills_weight}
                      onChange={(e) => setPrefs((p) => (p ? { ...p, skills_weight: Number(e.target.value) || 0 } : p))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1"
                    />
                  </label>
                  <label className="block">
                    <span className="text-slate-600">Experience weight ({prefs.experience_weight}%)</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={prefs.experience_weight}
                      onChange={(e) => setPrefs((p) => (p ? { ...p, experience_weight: Number(e.target.value) || 0 } : p))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1"
                    />
                  </label>
                  <label className="block">
                    <span className="text-slate-600">Location weight ({prefs.location_weight}%)</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={prefs.location_weight}
                      onChange={(e) => setPrefs((p) => (p ? { ...p, location_weight: Number(e.target.value) || 0 } : p))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1"
                    />
                  </label>
                  <label className="block">
                    <span className="text-slate-600">Compensation weight ({prefs.compensation_weight}%)</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={prefs.compensation_weight}
                      onChange={(e) => setPrefs((p) => (p ? { ...p, compensation_weight: Number(e.target.value) || 0 } : p))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1"
                    />
                  </label>
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={prefs.remote_allowed}
                    onChange={(e) => setPrefs((p) => (p ? { ...p, remote_allowed: e.target.checked } : p))}
                    className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                  />
                  Include remote roles
                </label>
                <button type="submit" disabled={prefsBusy} className={buttonSecondary}>
                  {prefsBusy ? "Saving…" : "Save preferences"}
                </button>
                {prefsNotice ? (
                  <p className="rounded bg-emerald-50 p-2 text-xs text-emerald-800">{prefsNotice}</p>
                ) : null}
                {prefsError ? (
                  <p className="rounded bg-rose-50 p-2 text-xs text-rose-800" role="alert">{prefsError}</p>
                ) : null}
              </form>
                </>
              ) : (
                <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900" role="status">
                  Matching preferences could not be loaded, so this form is hidden instead of showing fallback values
                  that are not yours. Open the{" "}
                  <Link href="/settings/preferences" className="font-medium underline">preferences page</Link>{" "}
                  or{" "}
                  <button type="button" onClick={() => void load()} className="font-medium underline">retry</button>.
                </div>
              )}
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Account security — Change password</h2>
              <form onSubmit={changePassword} className="mt-3 space-y-2">
                <label className="block">
                  <span className="sr-only">Current password</span>
                  <input
                    type="password"
                    required
                    maxLength={72}
                    autoComplete="current-password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    placeholder="Current password"
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </label>
                <label className="block">
                  <span className="sr-only">New password</span>
                  <input
                    type="password"
                    required
                    minLength={8}
                    maxLength={72}
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="New password (min 8 chars, mixed case & digit)"
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </label>
                <button type="submit" disabled={passwordBusy} className={buttonPrimary}>
                  {passwordBusy ? "Updating…" : "Update password"}
                </button>
                {passwordNotice ? (
                  <p className="rounded bg-emerald-50 p-2 text-xs text-emerald-800">{passwordNotice}</p>
                ) : null}
                {passwordError ? (
                  <p className="rounded bg-rose-50 p-2 text-xs text-rose-800" role="alert">{passwordError}</p>
                ) : null}
              </form>
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Backend connection</h2>
              <p className="mt-2 break-all rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-700">
                {apiBaseLabel()}
              </p>
              <p className="mt-2 text-sm text-slate-500">
                If this says “Not configured”, set{" "}
                <code className="rounded bg-slate-100 px-1">NEXT_PUBLIC_API_URL</code> in
                the frontend hosting environment and redeploy.
              </p>
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Chrome extension</h2>
              <ol className="mt-2 list-decimal space-y-2 pl-5 text-sm text-slate-600">
                <li>Run <code>npm run build</code> in <code>apps/extension</code>.</li>
                <li>Open <code>chrome://extensions</code> and enable Developer mode.</li>
                <li>Choose “Load unpacked” and select <code>apps/extension/dist</code>.</li>
                <li>Set the backend URL in the extension settings.</li>
                <li>Review every field before submitting; the extension pauses before final submit.</li>
              </ol>
            </Card>

            <Card className="p-5">
              <div className="flex items-center gap-2">
                <CircleSlash className="h-4 w-4 text-slate-400" aria-hidden="true" />
                <h2 className="font-semibold">Known limitations</h2>
              </div>
              <ul className="mt-2 space-y-1 text-xs text-slate-500">
                <li>Arbeitnow is Europe-heavy; Remotive lists remote roles only.</li>
                <li>Adzuna requires a free developer key.</li>
                <li>Salary and experience remain “Not provided” when the source omits them.</li>
                <li>ATS autofill is tested against fixtures, not every live vendor.</li>
              </ul>
            </Card>
          </div>
        </div>
        </>
      )}
    </>
  );
}

export default function SettingsPage() {
  return (
    <AppShell>
      <SettingsContent />
    </AppShell>
  );
}
