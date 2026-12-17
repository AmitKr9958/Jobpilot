"use client";

import { useEffect, useState } from "react";
import { Activity, Database, FileSearch, ListChecks, ServerCog, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Badge, Card, ErrorBanner, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";

interface Health {
  status?: string;
  version?: string;
  environment?: string;
}

interface JobSource {
  name?: string;
  configured?: boolean;
  requires_credentials?: boolean;
  credential_env?: string;
}

interface QueueCounts {
  total?: number;
  by_status?: Record<string, number>;
  by_portal?: Record<string, number>;
}

interface Provider {
  id?: string;
  label?: string;
  model?: string;
  is_default?: boolean;
  enabled?: boolean;
}

interface Dashboard {
  total_jobs?: number;
  saved_jobs?: number;
  applications?: { total?: number };
  interviews?: number;
  ai_usage_count?: number;
}

export default function OpsPage() {
  const [health, setHealth] = useState<Health | null>(null);
  const [sources, setSources] = useState<JobSource[]>([]);
  const [counts, setCounts] = useState<QueueCounts | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [agentStatus, setAgentStatus] = useState<Record<string, unknown> | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      const results = await Promise.allSettled([
        api<Health>("/api/v1/health"),
        api<{ sources: JobSource[] }>("/api/v1/jobs/sources"),
        api<QueueCounts>("/api/v1/agent/assisted/counts"),
        api<{ providers: Provider[] }>("/api/v1/ai/config"),
        api<Dashboard>("/api/v1/analytics/dashboard"),
        api<Record<string, unknown>>("/api/v1/agent/status"),
      ]);
      if (cancelled) return;

      const failed: string[] = [];
      const [h, s, c, p, d, a] = results;
      if (h.status === "fulfilled") setHealth(h.value);
      else failed.push("health");
      if (s.status === "fulfilled") setSources(s.value.sources ?? []);
      else failed.push("job sources");
      if (c.status === "fulfilled") setCounts(c.value);
      else failed.push("queue counts");
      if (p.status === "fulfilled") setProviders(p.value.providers ?? []);
      else failed.push("AI providers");
      if (d.status === "fulfilled") setDashboard(d.value);
      else failed.push("dashboard");
      if (a.status === "fulfilled") setAgentStatus(a.value);
      else failed.push("agent status");

      setErrors(failed);
      setLoading(false);
    };

    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <AppShell>
        <PageHeader title="Operations" description="Live status of the local stack." />
        <Loading />
      </AppShell>
    );
  }

  const healthy = String(health?.status ?? "").toLowerCase() === "ok" || Boolean(health?.status);
  const defaultProvider = providers.find((p) => p.is_default) ?? providers[0];
  const statusCounts = counts?.by_status ?? {};
  const sourceList = sources.slice(0, 12);

  return (
    <AppShell>
      <PageHeader
        title="Operations"
        description="One screen for the local stack: backend health, permitted job sources, queue depth, AI provider and the application funnel. Nothing here calls a paid service."
        actions={<Badge tone={healthy ? "green" : "red"}>{healthy ? "backend healthy" : "backend unreachable"}</Badge>}
      />

      {errors.length > 0 ? (
        <ErrorBanner
          message={`Could not load: ${errors.join(", ")}. The rest of the page reflects what did answer.`}
        />
      ) : null}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Card className="p-5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <ServerCog className="h-4 w-4" /> Backend
          </div>
          <dl className="mt-3 space-y-1 text-xs text-slate-600">
            <div className="flex justify-between">
              <dt>status</dt>
              <dd className="font-medium text-slate-900">{health?.status ?? "unknown"}</dd>
            </div>
            <div className="flex justify-between">
              <dt>version</dt>
              <dd>{health?.version ?? "not reported"}</dd>
            </div>
            <div className="flex justify-between">
              <dt>environment</dt>
              <dd>{health?.environment ?? "not reported"}</dd>
            </div>
          </dl>
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Database className="h-4 w-4" /> Queue
          </div>
          <p className="mt-2 text-2xl font-semibold text-slate-900">{counts?.total ?? 0}</p>
          <div className="mt-2 flex flex-wrap gap-1">
            {Object.entries(statusCounts).length === 0 ? (
              <span className="text-xs text-slate-500">empty</span>
            ) : (
              Object.entries(statusCounts).map(([status, value]) => (
                <Badge key={status} tone={status === "ready" ? "green" : status.includes("blocked") || status.includes("paused") ? "amber" : "slate"}>
                  {status}: {value}
                </Badge>
              ))
            )}
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Activity className="h-4 w-4" /> AI provider
          </div>
          {defaultProvider ? (
            <div className="mt-3 text-xs text-slate-600">
              <p className="text-sm font-medium text-slate-900">{defaultProvider.label ?? defaultProvider.id}</p>
              <p className="mt-1">model: {defaultProvider.model ?? "auto"}</p>
              <p className="mt-1">{providers.length} configured · local-first, paid providers opt-in</p>
            </div>
          ) : (
            <p className="mt-3 text-xs text-slate-500">No provider configured yet.</p>
          )}
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="p-5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <FileSearch className="h-4 w-4" /> Permitted job sources
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Public APIs only — no scraping. A source without credentials reports itself unavailable instead of
            inventing jobs.
          </p>
          <ul className="mt-3 space-y-1 text-xs">
            {sourceList.length === 0 ? (
              <li className="text-slate-500">No sources reported.</li>
            ) : (
              sourceList.map((source) => (
                <li key={source.name} className="flex items-center justify-between gap-2">
                  <span>{source.name}</span>
                  <Badge tone={source.configured === false ? "amber" : "green"}>
                    {source.configured === false ? "needs key" : "ready"}
                  </Badge>
                </li>
              ))
            )}
          </ul>
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <ListChecks className="h-4 w-4" /> Application funnel
          </div>
          <div className="mt-3 grid grid-cols-2 gap-3 text-xs text-slate-600">
            <div>
              <p className="text-lg font-semibold text-slate-900">{dashboard?.total_jobs ?? 0}</p>
              jobs in registry
            </div>
            <div>
              <p className="text-lg font-semibold text-slate-900">{dashboard?.saved_jobs ?? 0}</p>
              saved
            </div>
            <div>
              <p className="text-lg font-semibold text-slate-900">{dashboard?.applications?.total ?? 0}</p>
              applications
            </div>
            <div>
              <p className="text-lg font-semibold text-slate-900">{dashboard?.interviews ?? 0}</p>
              interviews
            </div>
          </div>
        </Card>
      </div>

      <Card className="mt-4 p-5">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="h-4 w-4" /> Agent status
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Worker, queue and safety gates as the backend reports them. Raw payload, so nothing is hidden.
        </p>
        <details className="mt-3">
          <summary className="cursor-pointer text-xs text-slate-600">show raw status</summary>
          <pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-slate-950 p-3 text-[11px] text-slate-100">
            {JSON.stringify(agentStatus ?? {}, null, 2)}
          </pre>
        </details>
      </Card>
    </AppShell>
  );
}
