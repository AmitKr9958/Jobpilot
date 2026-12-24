"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Bookmark,
  BookmarkX,
  ExternalLink,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
} from "lucide-react";
import { AppShell } from "@/components/app-shell";
import {
  Badge,
  Card,
  EmptyState,
  ErrorBanner,
  Loading,
  PageHeader,
  buttonPrimary,
  buttonSecondary,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

/** Mirrors backend/app/schemas/job.py :: JobRead (only the fields rendered here). */
interface JobRead {
  id: number;
  extern_id?: string | null;
  company_id?: number | null;
  company_name?: string | null;
  source: string;
  title: string;
  location?: string | null;
  remote_allowed: boolean;
  employment_type?: string | null;
  salary_range?: string | null;
  seniority?: string | null;
  url: string;
  posted_date?: string | null;
  job_status: string;
}

/** Mirrors backend/app/schemas/saved_jobs.py :: SavedJobRead. */
interface SavedJob {
  id: number;
  user_id: number;
  job_id: number;
  notes?: string | null;
  saved_at?: string | null;
  job?: JobRead | null;
}

interface SavedJobsPage {
  total: number;
  page: number;
  page_size: number;
  items: SavedJob[];
}

function SavedJobsContent() {
  const [saved, setSaved] = useState<SavedJob[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [removingId, setRemovingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api<SavedJobsPage>("/api/v1/saved-jobs?page=1&page_size=200");
      setSaved(result.items || []);
      setTotal(result.total ?? (result.items || []).length);
    } catch (err) {
      setSaved([]);
      setTotal(0);
      setError(err instanceof ApiError ? err.detail : "Saved jobs could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function remove(item: SavedJob) {
    setRemovingId(item.id);
    setError("");
    setNotice("");
    try {
      // The API deletes by job id, not by saved-record id.
      await api(`/api/v1/saved-jobs/${item.job_id}`, { method: "DELETE" });
      setSaved((rows) => rows.filter((row) => row.id !== item.id));
      setTotal((value) => Math.max(0, value - 1));
      setNotice(`Removed “${item.job?.title || `Job #${item.job_id}`}” from saved jobs.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Saved job could not be removed.");
    } finally {
      setRemovingId(null);
    }
  }

  return (
    <>
      <PageHeader
        title="Saved jobs"
        description="Jobs you bookmarked for later. Saving is separate from applying — nothing here has been submitted."
        actions={
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => void load()} className={buttonSecondary} disabled={loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Refresh
            </button>
            <Link href="/jobs" className={buttonPrimary}>
              <Search className="h-4 w-4" aria-hidden="true" />
              Discover jobs
            </Link>
          </div>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <p className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {notice}
        </p>
      ) : null}

      {loading ? (
        <Loading label="Loading saved jobs…" />
      ) : saved.length === 0 ? (
        <Card>
          <EmptyState
            title="No saved jobs yet"
            description="Bookmark a listing from Discover Jobs and it will appear here with its original source link."
            action={
              <Link href="/jobs" className={`${buttonPrimary} mt-2`}>
                <Search className="h-4 w-4" aria-hidden="true" />
                Find jobs
              </Link>
            }
          />
        </Card>
      ) : (
        <>
          <p className="mb-3 text-sm text-slate-500">
            {total} saved {total === 1 ? "job" : "jobs"}
          </p>
          <ul className="grid gap-3 lg:grid-cols-2">
            {saved.map((item) => {
              const job = item.job;
              const title = job?.title || `Job #${item.job_id}`;
              return (
                <li key={item.id}>
                  <Card className="flex h-full flex-col p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate font-medium text-slate-900" title={title}>{title}</p>
                        <p className="truncate text-sm text-slate-600">
                          {job?.company_name || "Company not provided"}
                        </p>
                      </div>
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-50">
                        <Bookmark className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                      </span>
                    </div>

                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3 w-3" aria-hidden="true" />
                        {job?.location || "Location not provided"}
                      </span>
                      {job?.remote_allowed ? <Badge tone="indigo">Remote</Badge> : null}
                      {job?.employment_type ? <Badge>{job.employment_type}</Badge> : null}
                      {job?.salary_range ? <Badge tone="green">{job.salary_range}</Badge> : null}
                    </div>

                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                      {job?.source ? <Badge>{job.source}</Badge> : null}
                      {job?.posted_date ? <span>Posted {job.posted_date}</span> : null}
                      {item.saved_at ? <span>· Saved {item.saved_at}</span> : null}
                    </div>

                    {item.notes ? (
                      <p className="mt-2 rounded-lg bg-slate-50 p-2 text-xs text-slate-600">{item.notes}</p>
                    ) : null}

                    <div className="mt-auto flex flex-wrap gap-2 pt-3">
                      {job?.url ? (
                        <a
                          href={job.url}
                          target="_blank"
                          rel="noreferrer noopener"
                          className={buttonSecondary}
                        >
                          <ExternalLink className="h-4 w-4" aria-hidden="true" />
                          Open listing
                        </a>
                      ) : null}
                      <button
                        type="button"
                        onClick={() => void remove(item)}
                        disabled={removingId === item.id}
                        className="inline-flex items-center justify-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-700 transition hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-50"
                        aria-label={`Remove ${title} from saved jobs`}
                      >
                        {removingId === item.id ? (
                          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                        ) : (
                          <BookmarkX className="h-4 w-4" aria-hidden="true" />
                        )}
                        {removingId === item.id ? "Removing…" : "Remove"}
                      </button>
                    </div>
                  </Card>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </>
  );
}

export default function SavedJobsPage() {
  return (
    <AppShell>
      <SavedJobsContent />
    </AppShell>
  );
}
