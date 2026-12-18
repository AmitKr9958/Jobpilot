"use client";

import { useEffect, useState } from "react";
import { Activity as ActivityIcon, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Badge, Card, EmptyState, ErrorBanner, Loading, PageHeader, buttonSecondary } from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface ActivityRow {
  id: number;
  level?: string | null;
  event?: string | null;
  message?: string | null;
  agent_job_id?: number | null;
  application_id?: number | null;
  created_at?: string | null;
}

const LEVEL_TONE: Record<string, "green" | "amber" | "red" | "slate"> = {
  info: "slate",
  ok: "green",
  success: "green",
  warn: "amber",
  warning: "amber",
  error: "red",
  critical: "red",
};

export default function ActivityPage() {
  const [rows, setRows] = useState<ActivityRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const data = await api<{ items: ActivityRow[] }>("/api/v1/agent/activity?limit=200");
      setRows(data.items ?? []);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load the activity log.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, []);

  return (
    <AppShell>
      <PageHeader
        title="Activity"
        description="Append-only record of what the agent and you did: queue moves, fills, blocks, submissions and verifications. Nothing here is editable."
        actions={
          <button type="button" className={buttonSecondary} onClick={() => void load()} disabled={loading}>
            <RefreshCw className="mr-1 h-4 w-4" /> Refresh
          </button>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      {loading ? (
        <Loading label="Reading the activity log…" />
      ) : rows.length === 0 ? (
        <EmptyState
          title="No activity yet"
          description="Queue an application or run the agent once; every state change is recorded here."
        />
      ) : (
        <Card className="p-0">
          <ul className="divide-y divide-slate-100">
            {rows.map((row) => (
              <li key={row.id} className="flex gap-3 px-5 py-3">
                <ActivityIcon className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={LEVEL_TONE[(row.level ?? "info").toLowerCase()] ?? "slate"}>
                      {row.event || row.level || "event"}
                    </Badge>
                    <span className="text-[11px] text-slate-400">
                      {row.created_at ? new Date(row.created_at).toLocaleString() : ""}
                    </span>
                    {row.agent_job_id ? (
                      <span className="text-[11px] text-slate-400">job #{row.agent_job_id}</span>
                    ) : null}
                    {row.application_id ? (
                      <span className="text-[11px] text-slate-400">application #{row.application_id}</span>
                    ) : null}
                  </div>
                  <p className="mt-1 text-sm text-slate-700">{row.message}</p>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </AppShell>
  );
}
