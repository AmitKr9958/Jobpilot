"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bookmark, ExternalLink } from "lucide-react";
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

interface RecommendedJobRow {
  id: number;
  title: string;
  company_name?: string | null;
  location?: string | null;
  url: string;
  source: string;
  posted_date?: string | null;
  created_at?: string | null;
  remote_allowed: boolean;
}

interface RecommendedMatch {
  match_percent: number;
  match_score: number;
  subscores: {
    skills_matched?: string | null;
    skills_missing?: string | null;
    rationale?: string | null;
    recommendation?: string | null;
  };
}

interface Recommendation {
  job: RecommendedJobRow;
  match: RecommendedMatch;
}

function splitList(value?: string | null): string[] {
  if (!value) return [];
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

function RecommendedContent() {
  const [items, setItems] = useState<Recommendation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [savingId, setSavingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const rows = await api<Recommendation[]>("/api/v1/jobs/recommended?limit=20");
      setItems(Array.isArray(rows) ? rows : []);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load recommendations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function save(jobId: number, title: string) {
    setSavingId(jobId);
    setError("");
    setNotice("");
    try {
      await api("/api/v1/saved-jobs", { method: "POST", body: JSON.stringify({ job_id: jobId }) });
      setNotice(`Saved “${title}”. Nothing was submitted.`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setNotice(`“${title}” is already in your saved jobs.`);
      } else {
        setError(err instanceof ApiError ? err.detail : "Could not save this job.");
      }
    } finally {
      setSavingId(null);
    }
  }

  return (
    <>
      <PageHeader
        title="Recommended for you"
        description="Jobs ranked by the deterministic matcher from your profile, skills and preferences — with the evidence behind every score."
      />
      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <p className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {notice}
        </p>
      ) : null}
      {loading ? (
        <Loading label="Ranking jobs against your profile…" />
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            title="No recommendations yet"
            description="Add skills and experience to your profile, or ingest jobs from Find jobs, then come back for ranked matches."
            action={
              <Link href="/resume" className={buttonSecondary}>
                Complete your profile
              </Link>
            }
          />
        </Card>
      ) : (
        <ol className="space-y-3">
          {items.map(({ job, match }, index) => {
            const matched = splitList(match.subscores?.skills_matched);
            const missing = splitList(match.subscores?.skills_missing);
            const tone = match.match_percent >= 70 ? "green" : match.match_percent >= 40 ? "amber" : "slate";
            return (
              <li key={job.id}>
                <Card className="p-4">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-semibold text-slate-400">#{index + 1}</span>
                        <h2 className="font-medium text-slate-900">{job.title}</h2>
                        <Badge tone={tone}>{Math.round(match.match_percent)}% match</Badge>
                        {job.remote_allowed ? <Badge tone="green">Remote</Badge> : null}
                        <Badge tone="indigo">{job.source}</Badge>
                      </div>
                      <p className="mt-1 text-sm text-slate-600">
                        {job.company_name || "Company not provided"} · {job.location || "Location not provided"}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {job.posted_date ? `Posted ${job.posted_date}` : "Posting date not provided"}
                        {job.created_at ? ` · First discovered ${job.created_at.slice(0, 10)}` : ""}
                      </p>
                      {match.subscores?.rationale ? (
                        <p className="mt-2 text-xs text-slate-600">{match.subscores.rationale}</p>
                      ) : null}
                      {matched.length ? (
                        <p className="mt-2 text-xs text-emerald-700">Matched: {matched.slice(0, 8).join(", ")}</p>
                      ) : null}
                      {missing.length ? (
                        <p className="mt-1 text-xs text-amber-700">Missing: {missing.slice(0, 8).join(", ")}</p>
                      ) : null}
                    </div>
                    <div className="flex shrink-0 flex-wrap gap-2">
                      <button
                        type="button"
                        className={buttonPrimary}
                        disabled={savingId === job.id}
                        onClick={() => void save(job.id, job.title)}
                      >
                        <Bookmark className="h-4 w-4" aria-hidden="true" />
                        {savingId === job.id ? "Saving…" : "Save job"}
                      </button>
                      <a href={job.url} target="_blank" rel="noreferrer noopener" className={buttonSecondary}>
                        <ExternalLink className="h-4 w-4" aria-hidden="true" />
                        Original posting
                      </a>
                    </div>
                  </div>
                </Card>
              </li>
            );
          })}
        </ol>
      )}
    </>
  );
}

export default function RecommendedPage() {
  return (
    <AppShell>
      <RecommendedContent />
    </AppShell>
  );
}
