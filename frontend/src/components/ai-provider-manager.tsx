"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, Clock, KeyRound, Loader2, Plus, RefreshCw, Route, Trash2 } from "lucide-react";
import { Badge, Card, ErrorBanner, Loading, buttonPrimary, buttonSecondary, inputClass } from "@/components/ui";
import { ApiError, api } from "@/lib/api";

const TASKS = [
  ["job_analysis", "Job description analysis"],
  ["job_matching", "Job matching"],
  ["resume_tailoring", "Resume tailoring"],
  ["cover_letter", "Cover letters"],
  ["interview_prep", "Interview preparation"],
  ["mock_interview", "Mock interviews"],
  ["career_assistant", "Career assistant"],
  ["screening_answers", "Screening questions"],
];

interface Provider {
  id: number;
  provider_id: string;
  name: string;
  kind: string;
  base_url: string;
  chat_path: string;
  models_path?: string | null;
  default_model: string;
  available_models: string[];
  enabled: boolean;
  is_default: boolean;
  api_key_configured: boolean;
  api_key_masked: string;
  last_test_status?: string | null;
  last_test_error?: string | null;
}

interface RouteRow {
  task: string;
  provider_config_id: number;
  provider_name?: string | null;
  model: string;
  fallback_provider_config_id?: number | null;
  fallback_model?: string | null;
}

interface CatalogProvider {
  id: string;
  name: string;
  kind: string;
  base_url: string;
  default_model: string;
  requires_key: boolean;
}

interface UsageRow {
  id: number;
  task: string;
  provider_name: string | null;
  model: string | null;
  status: string;
  error?: string | null;
  used_fallback?: boolean;
  latency_seconds: number | null;
  total_tokens: number | null;
  created_at: string | null;
}

interface DraftTestResult {
  ok: boolean;
  status: number;
  latency_seconds: number;
  message: string;
}

const emptyForm = {
  provider_id: "custom",
  name: "",
  kind: "openai",
  base_url: "",
  chat_path: "/chat/completions",
  models_path: "/models",
  api_key: "",
  default_model: "",
  enabled: true,
  is_default: false,
};

export function AIProviderManager() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [catalog, setCatalog] = useState<CatalogProvider[]>([]);
  const [routes, setRoutes] = useState<RouteRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [form, setForm] = useState({ ...emptyForm });
  const [editingId, setEditingId] = useState<number | null>(null);
  const [testResults, setTestResults] = useState<Record<number, string>>({});
  const [draftTest, setDraftTest] = useState<DraftTestResult | null>(null);
  const [draftTesting, setDraftTesting] = useState(false);
  const [usage, setUsage] = useState<UsageRow[]>([]);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [p, c, r] = await Promise.all([
        api<{ providers: Provider[] }>("/api/v1/ai/config"),
        api<{ providers: CatalogProvider[]; tasks: string[] }>("/api/v1/ai/config/catalog"),
        api<{ routes: RouteRow[] }>("/api/v1/ai/config/routing/rules"),
      ]);
      setProviders(p.providers || []);
      setCatalog(c.providers || []);
      setRoutes(r.routes || []);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "AI provider configuration could not be loaded.");
    } finally {
      setLoading(false);
    }
    try {
      const history = await api<{ items: UsageRow[] }>("/api/v1/ai/config/usage?limit=25");
      setUsage(history.items || []);
    } catch {
      // Usage history is optional; never block configuration on it.
      setUsage([]);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  /** Test the form exactly as typed, before anything is saved. */
  async function testDraft() {
    if (!form.base_url.trim() || !form.default_model.trim()) {
      setDraftTest({ ok: false, status: 0, latency_seconds: 0, message: "Enter a base URL and a model ID first." });
      return;
    }
    setDraftTesting(true);
    setDraftTest(null);
    try {
      const result = await api<DraftTestResult>(
        "/api/v1/ai/config/test",
        {
          method: "POST",
          body: JSON.stringify({
            provider_id: form.provider_id || "custom",
            name: form.name || form.provider_id || "Custom",
            kind: form.kind,
            base_url: form.base_url,
            chat_path: form.chat_path || "/chat/completions",
            models_path: form.models_path || "/models",
            api_key: form.api_key || null,
            default_model: form.default_model,
          }),
        },
        120_000,
      );
      setDraftTest(result);
    } catch (err) {
      setDraftTest({
        ok: false,
        status: 0,
        latency_seconds: 0,
        message: err instanceof ApiError ? err.detail : "Connection test failed.",
      });
    } finally {
      setDraftTesting(false);
    }
  }

  /** Turn a saved provider on or off without editing every field. */
  async function toggleEnabled(provider: Provider) {
    setBusy(true);
    setError("");
    try {
      await api(`/api/v1/ai/config/${provider.id}`, {
        method: "PUT",
        body: JSON.stringify({
          provider_id: provider.provider_id,
          name: provider.name,
          kind: provider.kind,
          base_url: provider.base_url,
          chat_path: provider.chat_path || "/chat/completions",
          models_path: provider.models_path || "/models",
          api_key: null,
          default_model: provider.default_model,
          enabled: !provider.enabled,
          is_default: provider.is_default,
        }),
      });
      setNotice(`${provider.name} ${provider.enabled ? "disabled" : "enabled"}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Provider could not be updated.");
    } finally {
      setBusy(false);
    }
  }

  function chooseCatalog(id: string) {
    const item = catalog.find((entry) => entry.id === id);
    if (!item) return;
    setForm({
      ...emptyForm,
      provider_id: item.id,
      name: item.name,
      kind: item.kind,
      base_url: item.base_url,
      default_model: item.default_model,
    });
    setEditingId(null);
  }

  async function saveProvider(event: React.FormEvent) {
    event.preventDefault();
    if (!form.provider_id.trim() || !form.name.trim() || !form.base_url.trim()) {
      setError("Provider id, name and base URL are required.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (editingId) {
        await api(`/api/v1/ai/config/${editingId}`, {
          method: "PUT",
          body: JSON.stringify({ ...form, api_key: form.api_key || null }),
        });
      } else {
        await api("/api/v1/ai/config", {
          method: "POST",
          body: JSON.stringify({ ...form, api_key: form.api_key || null }),
        });
      }
      setForm({ ...emptyForm });
      setEditingId(null);
      setNotice("Provider saved. API keys are encrypted at rest.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Provider could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  function edit(provider: Provider) {
    setEditingId(provider.id);
    setForm({
      provider_id: provider.provider_id,
      name: provider.name,
      kind: provider.kind,
      base_url: provider.base_url,
      chat_path: provider.chat_path || "/chat/completions",
      models_path: provider.models_path || "/models",
      api_key: "",
      default_model: provider.default_model,
      enabled: provider.enabled,
      is_default: provider.is_default,
    });
  }

  async function remove(provider: Provider) {
    if (!window.confirm(`Delete provider "${provider.name}"? Its API key and routes will be removed.`)) return;
    setBusy(true);
    try {
      await api(`/api/v1/ai/config/${provider.id}`, { method: "DELETE" });
      setNotice("Provider removed.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Provider could not be removed.");
    } finally {
      setBusy(false);
    }
  }

  async function makeDefault(provider: Provider) {
    setBusy(true);
    try {
      await api(`/api/v1/ai/config/${provider.id}/default`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Default provider could not be changed.");
    } finally {
      setBusy(false);
    }
  }

  async function testProvider(provider: Provider) {
    setBusy(true);
    setTestResults((r) => ({ ...r, [provider.id]: "Testing…" }));
    try {
      const result = await api<{ provider: string; model: string; content: string; latency_seconds: number }>(
        `/api/v1/ai/config/${provider.id}/test`,
        { method: "POST", body: JSON.stringify({}) },
        120_000,
      );
      setTestResults((r) => ({ ...r, [provider.id]: `OK (${result.latency_seconds}s) — ${result.content}` }));
    } catch (err) {
      setTestResults((r) => ({ ...r, [provider.id]: err instanceof ApiError ? err.detail : "Connection failed." }));
    } finally {
      setBusy(false);
    }
  }

  async function discover(provider: Provider) {
    setBusy(true);
    try {
      const result = await api<{ ok: boolean; models: string[]; error?: string }>(
        `/api/v1/ai/config/${provider.id}/discover`,
        { method: "POST" },
      );
      if (result.ok && result.models.length) {
        setForm((f) => ({ ...f, default_model: f.default_model || result.models[0] }));
        setNotice(`Discovered ${result.models.length} models for ${provider.name}.`);
      } else {
        setError(result.error || "No models discovered.");
      }
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Model discovery failed.");
    } finally {
      setBusy(false);
    }
  }

  function routeFor(task: string): RouteRow | undefined {
    return routes.find((r) => r.task === task);
  }

  function setRoute(task: string, patch: Partial<RouteRow>) {
    const current = routeFor(task) || { task, provider_config_id: providers[0]?.id || 0, model: "" };
    const next = { ...current, ...patch };
    setRoutes((rows) => [...rows.filter((r) => r.task !== task), next]);
  }

  async function saveRoutes() {
    setBusy(true);
    setError("");
    try {
      const payload = routes.map((r) => ({
        task: r.task,
        provider_config_id: r.provider_config_id,
        model: r.model || providers.find((p) => p.id === r.provider_config_id)?.default_model || "",
        fallback_provider_config_id: r.fallback_provider_config_id || null,
        fallback_model: r.fallback_model || null,
      }));
      const result = await api<{ routes: RouteRow[] }>("/api/v1/ai/config/routing/rules", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setRoutes(result.routes || []);
      setNotice("Task routing saved. Each task will use its selected provider and model.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Task routing could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  const sortedProviders = useMemo(() => providers.slice().sort((a, b) => a.id - b.id), [providers]);

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 font-semibold">
            <KeyRound className="h-4 w-4 text-indigo-600" aria-hidden="true" />
            AI providers &amp; models
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Add multiple providers with independent API keys and models. Keys are encrypted and never shown.
          </p>
        </div>
        <button type="button" onClick={() => void load()} className={buttonSecondary}>
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error ? <div className="mt-3"><ErrorBanner message={error} /></div> : null}
      {notice ? <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{notice}</p> : null}
      {loading ? <Loading label="Loading AI providers…" /> : (
        <>
          <div className="mt-4 grid gap-3">
            {sortedProviders.map((provider) => (
              <div key={provider.id} className="rounded-lg border border-slate-200 p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium">{provider.name}</p>
                      {provider.is_default ? <Badge tone="green">default</Badge> : null}
                      {provider.enabled ? <Badge tone="indigo">enabled</Badge> : <Badge tone="slate">disabled</Badge>}
                      {provider.api_key_configured ? <Badge tone="amber">key: {provider.api_key_masked}</Badge> : <Badge tone="slate">no key</Badge>}
                    </div>
                    <p className="mt-1 text-xs text-slate-500">{provider.kind} · {provider.base_url}</p>
                    <p className="mt-1 text-xs text-slate-600">Model: <code>{provider.default_model || "not set"}</code></p>
                    {provider.last_test_status ? <p className="mt-1 text-[11px] text-slate-500">Last test: {provider.last_test_status}{provider.last_test_error ? ` — ${provider.last_test_error}` : ""}</p> : null}
                    {testResults[provider.id] ? <p className="mt-1 rounded bg-slate-50 p-2 text-xs text-slate-700">{testResults[provider.id]}</p> : null}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    <button type="button" onClick={() => void makeDefault(provider)} disabled={busy} className={buttonSecondary}>Make default</button>
                    <button type="button" onClick={() => void toggleEnabled(provider)} disabled={busy} className={buttonSecondary}>{provider.enabled ? "Disable" : "Enable"}</button>
                    <button type="button" onClick={() => void testProvider(provider)} disabled={busy} className={buttonSecondary}>Test</button>
                    <button type="button" onClick={() => void discover(provider)} disabled={busy} className={buttonSecondary}>Discover models</button>
                    <button type="button" onClick={() => edit(provider)} className={buttonSecondary}>Edit</button>
                    <button type="button" onClick={() => void remove(provider)} disabled={busy} className="inline-flex items-center gap-1 rounded-lg bg-rose-50 px-2 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100"><Trash2 className="h-3 w-3" aria-hidden="true" />Delete</button>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <form onSubmit={saveProvider} className="mt-5 rounded-lg border border-slate-200 p-4">
            <h3 className="text-sm font-semibold">{editingId ? "Edit provider" : "Add provider"}</h3>
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <label className="block"><span className="text-xs font-medium text-slate-600">Template</span>
                <select onChange={(e) => chooseCatalog(e.target.value)} className={`${inputClass} mt-1 w-full`} defaultValue="">
                  <option value="">Choose provider template…</option>
                  {catalog.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
              <label className="block"><span className="text-xs font-medium text-slate-600">Provider ID</span>
                <input value={form.provider_id} onChange={(e) => setForm({ ...form, provider_id: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="deepseek" />
              </label>
              <label className="block"><span className="text-xs font-medium text-slate-600">Name</span>
                <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="DeepSeek (my key)" />
              </label>
              <label className="block"><span className="text-xs font-medium text-slate-600">API key</span>
                <input type="password" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder={editingId ? "Leave blank to keep existing key" : "sk-..."} autoComplete="new-password" />
              </label>
              <label className="block sm:col-span-2"><span className="text-xs font-medium text-slate-600">Base URL</span>
                <input value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="https://api.deepseek.com/v1" />
              </label>
              <label className="block"><span className="text-xs font-medium text-slate-600">Chat path</span>
                <input value={form.chat_path} onChange={(e) => setForm({ ...form, chat_path: e.target.value })} className={`${inputClass} mt-1 w-full`} />
              </label>
              <label className="block"><span className="text-xs font-medium text-slate-600">Model ID</span>
                <input value={form.default_model} onChange={(e) => setForm({ ...form, default_model: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="deepseek-chat" />
              </label>
              <label className="flex items-center gap-2 text-xs text-slate-700"><input type="checkbox" checked={form.is_default} onChange={(e) => setForm({ ...form, is_default: e.target.checked })} /> Set as default provider</label>
              <label className="flex items-center gap-2 text-xs text-slate-700"><input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /> Enabled</label>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="submit" disabled={busy} className={buttonPrimary}>{busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Plus className="h-4 w-4" aria-hidden="true" />}{editingId ? "Save changes" : "Add provider"}</button>
              <button type="button" onClick={() => void testDraft()} disabled={draftTesting} className={buttonSecondary}>
                {draftTesting ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                Test connection
              </button>
              {editingId ? <button type="button" onClick={() => { setEditingId(null); setForm({ ...emptyForm }); setDraftTest(null); }} className={buttonSecondary}>Cancel</button> : null}
            </div>
            {draftTest ? (
              <p
                role="status"
                className={`mt-3 rounded-lg border px-3 py-2 text-sm ${
                  draftTest.ok
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-rose-200 bg-rose-50 text-rose-800"
                }`}
              >
                {draftTest.ok ? "Connected" : "Not connected"}
                {draftTest.ok ? ` in ${draftTest.latency_seconds}s` : ""} — {draftTest.message}
              </p>
            ) : null}
          </form>

          <div className="mt-5 rounded-lg border border-slate-200 p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold"><Route className="h-4 w-4 text-indigo-600" aria-hidden="true" />Per-task model routing</h3>
            <p className="mt-1 text-xs text-slate-500">Choose which provider/model handles each task. Leave a task unassigned to use the default provider.</p>
            <div className="mt-3 space-y-2">
              {TASKS.map(([task, label]) => {
                const route = routeFor(task);
                return (
                  <div key={task} className="grid gap-2 sm:grid-cols-[1fr_1fr_1fr_1fr] sm:items-center">
                    <span className="text-sm text-slate-700">{label}</span>
                    <select value={route?.provider_config_id || ""} onChange={(e) => setRoute(task, { provider_config_id: Number(e.target.value), model: "" })} className={inputClass}>
                      <option value="">Use default</option>
                      {sortedProviders.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                    <input value={route?.model || ""} onChange={(e) => setRoute(task, { model: e.target.value })} placeholder="Model ID" className={inputClass} />
                    <div className="flex gap-1">
                      <select value={route?.fallback_provider_config_id || ""} onChange={(e) => setRoute(task, { fallback_provider_config_id: e.target.value ? Number(e.target.value) : null })} className={inputClass}>
                        <option value="">No fallback</option>
                        {sortedProviders.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                      </select>
                      <input value={route?.fallback_model || ""} onChange={(e) => setRoute(task, { fallback_model: e.target.value })} placeholder="Fallback model" className={inputClass} />
                    </div>
                  </div>
                );
              })}
            </div>
            <button type="button" onClick={() => void saveRoutes()} disabled={busy} className={`${buttonPrimary} mt-3`}><CheckCircle2 className="h-4 w-4" aria-hidden="true" />Save task routing</button>
          </div>

          <div className="mt-5 rounded-lg border border-slate-200 p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold"><Clock className="h-4 w-4 text-indigo-600" aria-hidden="true" />Usage &amp; request history</h3>
            <p className="mt-1 text-xs text-slate-500">
              Every AI request records which provider and model actually served it. Never contains API keys.
            </p>
            {usage.length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">
                No AI requests yet. Once you generate a résumé, cover letter or analysis, it will appear here.
              </p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-slate-500">
                    <tr>
                      <th className="py-1 pr-3 font-medium">When</th>
                      <th className="py-1 pr-3 font-medium">Task</th>
                      <th className="py-1 pr-3 font-medium">Provider</th>
                      <th className="py-1 pr-3 font-medium">Model</th>
                      <th className="py-1 pr-3 font-medium">Status</th>
                      <th className="py-1 pr-3 font-medium">Latency</th>
                      <th className="py-1 font-medium">Tokens</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usage.map((row) => (
                      <tr key={row.id} className="border-t border-slate-100 text-slate-700">
                        <td className="py-1 pr-3 whitespace-nowrap">{row.created_at ? new Date(row.created_at).toLocaleString() : "—"}</td>
                        <td className="py-1 pr-3">{row.task}</td>
                        <td className="py-1 pr-3">{row.provider_name || "—"}</td>
                        <td className="py-1 pr-3"><code>{row.model || "—"}</code></td>
                        <td className="py-1 pr-3">
                          <span title={row.error || undefined}>
                            <Badge tone={row.status === "ok" ? "green" : row.status === "fallback" ? "amber" : "red"}>
                              {row.status === "ok"
                                ? "ok"
                                : row.status === "fallback"
                                  ? "fallback answered"
                                  : row.status === "template"
                                    ? "template (AI unavailable)"
                                    : "error"}
                            </Badge>
                          </span>
                        </td>
                        <td className="py-1 pr-3">{row.latency_seconds != null ? `${row.latency_seconds.toFixed(2)}s` : "—"}</td>
                        <td className="py-1">{row.total_tokens ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </Card>
  );
}
