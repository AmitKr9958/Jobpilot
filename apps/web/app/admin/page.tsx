"use client";

import { useEffect, useState } from "react";
import { Lock, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Badge, Card, ErrorBanner, Loading, PageHeader } from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface AdminOverview {
  counts: Record<string, number>;
  agent_jobs_by_status: Record<string, number>;
  assisted_by_status: Record<string, number>;
  applications_by_status: Record<string, number>;
  read_only: boolean;
  role: string;
}

export default function AdminPage() {
  const [data, setData] = useState<AdminOverview | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const overview = await api<AdminOverview>("/api/v1/admin/overview");
        if (!cancelled) setData(overview);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true);
        } else {
          setError(err instanceof ApiError ? err.detail : "Could not load administration data.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, []);

  return (
    <AppShell>
      <PageHeader
        title="Administration"
        description="Read-only operational counts for admin and superadmin roles. No user rows are exposed and no admin action is available from this page."
        actions={<Badge tone="slate">read-only</Badge>}
      />

      {error ? <ErrorBanner message={error} /> : null}

      {loading ? (
        <Loading label="Checking your role…" />
      ) : forbidden ? (
        <Card className="p-6">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Lock className="h-4 w-4" /> Admin role required
          </div>
          <p className="mt-2 text-sm text-slate-600">
            This page is restricted. The check is enforced by the backend
            (<code className="rounded bg-slate-100 px-1">/api/v1/admin/overview</code>), not by hiding this
            page.
          </p>
        </Card>
      ) : data ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {Object.entries(data.counts).map(([key, value]) => (
              <Card key={key} className="p-5">
                <p className="text-lg font-semibold text-slate-900">{value}</p>
                <p className="text-xs text-slate-500">{key.replaceAll("_", " ")}</p>
              </Card>
            ))}
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            {[
              ["Agent jobs", data.agent_jobs_by_status],
              ["Assisted queue", data.assisted_by_status],
              ["Applications", data.applications_by_status],
            ].map(([title, statuses]) => (
              <Card key={title as string} className="p-5">
                <h2 className="text-sm font-semibold">{title as string}</h2>
                <div className="mt-2 flex flex-wrap gap-1">
                  {Object.entries(statuses as Record<string, number>).length === 0 ? (
                    <span className="text-xs text-slate-500">no records</span>
                  ) : (
                    Object.entries(statuses as Record<string, number>).map(([status, count]) => (
                      <Badge key={status} tone={status === "submitted" ? "green" : "slate"}>
                        {status}: {count}
                      </Badge>
                    ))
                  )}
                </div>
              </Card>
            ))}
          </div>

          <Card className="mt-4 p-5">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <ShieldCheck className="h-4 w-4" /> Access model
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Role <b>{data.role}</b>. Submission settings are still per-user and gate-participating; an
              admin role does not grant submission rights over another account.
            </p>
          </Card>
        </>
      ) : null}
    </AppShell>
  );
}
