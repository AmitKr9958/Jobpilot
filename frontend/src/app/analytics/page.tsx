"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart3, BriefcaseBusiness, RefreshCw, TrendingUp } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import {
  Badge,
  Card,
  EmptyState,
  ErrorBanner,
  Loading,
  PageHeader,
  StatCard,
  buttonSecondary,
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

/** Mirrors the dict returned by GET /api/v1/analytics/dashboard. */
interface AnalyticsDashboard {
  user_id: number;
  total_jobs: number;
  saved_jobs: number;
  applications: { total: number; by_status: Record<string, number> };
  interviews: number;
  rejections: number;
  ai_usage_count?: number;
  upcoming_reminders?: number;
  application_funnel?: { stage: string; count: number }[];
  application_trends?: { date: string | null; count: number }[];
  match_score_distribution?: Record<string, number>;
  applications_by_company?: { company: string; count: number }[];
  status_distribution?: Record<string, number>;
  date_filters?: { start: string | null; end: string | null };
}

function pct(numerator: number, denominator: number): string {
  if (!denominator) return "—";
  return `${Math.round((numerator / denominator) * 100)}%`;
}

function AnalyticsContent() {
  const [data, setData] = useState<AnalyticsDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const load = useCallback(async (nextStart?: string, nextEnd?: string) => {
    setLoading(true);
    setError("");
    const start = nextStart !== undefined ? nextStart : startDate;
    const end = nextEnd !== undefined ? nextEnd : endDate;
    const params = new URLSearchParams();
    if (start) params.set("start_date", start);
    if (end) params.set("end_date", end);
    const query = params.toString();
    try {
      const result = await api<AnalyticsDashboard>(
        query ? `/api/v1/analytics/dashboard?${query}` : "/api/v1/analytics/dashboard",
      );
      setData(result);
    } catch (err) {
      setData(null);
      setError(err instanceof ApiError ? err.detail : "Analytics could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [endDate, startDate]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const offers = data?.applications.by_status?.Offer ?? 0;
  const rejections = data?.rejections ?? 0;
  const applicationsTotal = data?.applications.total ?? 0;
  const interviews = data?.interviews ?? 0;

  const funnelData = useMemo(() => data?.application_funnel ?? [], [data]);
  const trendData = useMemo(
    () =>
      (data?.application_trends ?? []).map((row) => ({
        date: row.date ?? "Unknown",
        count: row.count,
      })),
    [data],
  );

  const hasAnyActivity = Boolean(
    applicationsTotal || data?.saved_jobs || interviews || offers || rejections,
  );
  const funnelIsEmpty = funnelData.every((row) => row.count === 0);
  const trendIsEmpty = trendData.every((row) => row.count === 0);

  return (
    <>
      <PageHeader
        title="Analytics"
        description="Every number is an aggregate of your own records. No sample or benchmark data."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <label className="sr-only" htmlFor="analytics-start-date">Start date</label>
            <input
              id="analytics-start-date"
              type="date"
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
              className={`${inputClass} w-auto`}
            />
            <label className="sr-only" htmlFor="analytics-end-date">End date</label>
            <input
              id="analytics-end-date"
              type="date"
              value={endDate}
              onChange={(event) => setEndDate(event.target.value)}
              className={`${inputClass} w-auto`}
            />
            <button type="button" onClick={() => void load()} className={buttonSecondary} disabled={loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Refresh
            </button>
          </div>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      {loading ? (
        <Loading label="Calculating your analytics…" />
      ) : !data ? (
        <Card>
          <EmptyState
            title="Analytics unavailable"
            description="The dashboard aggregates could not be read. Check that the backend is running, then refresh."
            action={
              <button type="button" onClick={() => void load()} className={`${buttonSecondary} mt-2`}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                Try again
              </button>
            }
          />
        </Card>
      ) : (
        <div className="space-y-6">
          {!hasAnyActivity ? (
            <div className="rounded-xl border border-indigo-200 bg-indigo-50 p-4">
              <p className="font-medium text-indigo-950">No tracked activity in this range</p>
              <p className="text-sm text-indigo-800">
                Save a job, create an application, or log an interview and these charts fill in from
                your real records.
              </p>
              <Link href="/jobs" className="mt-2 inline-flex text-sm font-medium text-indigo-700 hover:underline">
                Discover jobs →
              </Link>
            </div>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            <StatCard
              label="Jobs discovered"
              value={data.total_jobs}
              hint="Canonical job registry"
            />
            <StatCard label="Saved jobs" value={data.saved_jobs} hint="Your bookmarks" />
            <StatCard
              label="Applications"
              value={applicationsTotal}
              hint="All statuses"
              tone="info"
            />
            <StatCard
              label="Interviews"
              value={interviews}
              hint="Tracked interview records"
              tone="warning"
            />
            <StatCard label="Offers" value={offers} hint="Status = Offer" tone="success" />
            <StatCard label="Rejections" value={rejections} hint="Status = Rejected" />
          </div>

          <Card className="p-4">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-indigo-600" aria-hidden="true" />
              <h2 className="font-semibold">Conversion rates</h2>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              Calculated only from recorded applications; “—” means the denominator is still zero.
            </p>
            <dl className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-lg border border-slate-200 p-3">
                <dt className="text-xs uppercase tracking-wide text-slate-500">Applied → interview</dt>
                <dd className="mt-1 text-xl font-semibold tabular-nums">{pct(interviews, applicationsTotal)}</dd>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <dt className="text-xs uppercase tracking-wide text-slate-500">Applied → offer</dt>
                <dd className="mt-1 text-xl font-semibold tabular-nums">{pct(offers, applicationsTotal)}</dd>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <dt className="text-xs uppercase tracking-wide text-slate-500">Interview → offer</dt>
                <dd className="mt-1 text-xl font-semibold tabular-nums">{pct(offers, interviews)}</dd>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <dt className="text-xs uppercase tracking-wide text-slate-500">Applied → rejection</dt>
                <dd className="mt-1 text-xl font-semibold tabular-nums">{pct(rejections, applicationsTotal)}</dd>
              </div>
            </dl>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="p-4">
              <div className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Application pipeline funnel</h2>
              </div>
              <p className="mt-0.5 text-xs text-slate-500">Saved → Applied → Screening → Interview → Offer</p>
              <div className="mt-3 h-56 w-full" role="img" aria-label="Application pipeline funnel chart">
                {funnelIsEmpty ? (
                  <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-slate-200 px-4 text-center text-xs text-slate-500">
                    No pipeline activity in the selected range.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={funnelData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="stage" tick={{ fontSize: 12 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            </Card>

            <Card className="p-4">
              <div className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Application trend</h2>
              </div>
              <p className="mt-0.5 text-xs text-slate-500">Applications grouped by submission date</p>
              <div className="mt-3 h-56 w-full" role="img" aria-label="Applications over time chart">
                {trendIsEmpty ? (
                  <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-slate-200 px-4 text-center text-xs text-slate-500">
                    No dated applications yet. Set a submission date on an application to populate this.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={trendData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#059669" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="p-4">
              <h2 className="font-semibold">Breakdown by company</h2>
              {data.applications_by_company?.length ? (
                <ul className="mt-3 divide-y divide-slate-100">
                  {data.applications_by_company.slice(0, 10).map((row) => (
                    <li key={row.company} className="flex items-center justify-between gap-2 py-2 text-sm">
                      <span className="truncate text-slate-700">{row.company}</span>
                      <span className="tabular-nums font-medium">{row.count}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-sm text-slate-500">No applications with a company recorded yet.</p>
              )}
            </Card>

            <Card className="p-4">
              <div className="flex items-center gap-2">
                <BriefcaseBusiness className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Application status breakdown</h2>
              </div>
              {data.applications.by_status && Object.keys(data.applications.by_status).length > 0 ? (
                <ul className="mt-3 space-y-1.5 text-sm">
                  {Object.entries(data.applications.by_status).map(([status, count]) => (
                    <li key={status} className="flex items-center justify-between gap-2">
                      <span className="text-slate-600">{status}</span>
                      <span className="tabular-nums font-medium">{count}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-sm text-slate-500">No applications recorded yet.</p>
              )}
              {typeof data.ai_usage_count === "number" ? (
                <p className="mt-3 flex items-center gap-2 border-t border-slate-100 pt-3 text-xs text-slate-500">
                  <Badge tone="indigo">{data.ai_usage_count}</Badge>
                  AI calls logged
                </p>
              ) : null}
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

export default function AnalyticsPage() {
  return (
    <AppShell>
      <AnalyticsContent />
    </AppShell>
  );
}
