"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, BarChart3, Target } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Badge, Card, EmptyState, ErrorBanner, Loading, PageHeader } from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface RecommendedJob {
  job: {
    id: number;
    title: string;
    company: string;
    location?: string | null;
    url?: string | null;
  };
  match: {
    match_percent: number;
    subscores?: {
      skills_matched?: string | null;
      skills_missing?: string | null;
    } | null;
  };
}

function asList(raw?: string | null): string[] {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.map(String) : [];
  } catch {
    return raw.split(",").map((s) => s.trim()).filter(Boolean);
  }
}

export default function SkillsGapPage() {
  const [rows, setRows] = useState<RecommendedJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const data = await api<RecommendedJob[]>("/api/v1/jobs/recommended");
        if (!cancelled) setRows((data ?? []).slice(0, 12));
      } catch (err) {
        if (!cancelled) setError(err instanceof ApiError ? err.detail : "Could not load recommendations.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, []);

  const gaps = useMemo(() => {
    const counts = new Map<string, number>();
    for (const row of rows) {
      for (const skill of asList(row.match.subscores?.skills_missing)) {
        counts.set(skill, (counts.get(skill) ?? 0) + 1);
      }
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 12);
  }, [rows]);

  return (
    <AppShell>
      <PageHeader
        title="Skills gap"
        description="What your profile already covers, and what the roles you are matched to keep asking for. Derived from the same deterministic matcher the feed uses — no model, no invention."
        actions={
          <Link className="inline-flex items-center gap-1 text-sm text-indigo-700 hover:underline" href="/jobs">
            Browse jobs <ArrowRight className="h-4 w-4" />
          </Link>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      {loading ? (
        <Loading label="Scoring your recommendations…" />
      ) : rows.length === 0 ? (
        <EmptyState
          title="No scored jobs yet"
          description="Add a resume or profile details, then discover or import jobs — the matcher needs both sides."
        />
      ) : (
        <>
          <Card className="p-5">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <BarChart3 className="h-4 w-4" /> Most-requested gaps
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Skills the matched roles ask for that your profile does not evidence. Counted across your top{" "}
              {rows.length} recommendations.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {gaps.length === 0 ? (
                <Badge tone="green">no gaps detected</Badge>
              ) : (
                gaps.map(([skill, count]) => (
                  <Badge key={skill} tone={count > 2 ? "amber" : "slate"}>
                    {skill} · {count}
                  </Badge>
                ))
              )}
            </div>
          </Card>

          <div className="mt-4 space-y-3">
            {rows.map((row) => {
              const matched = asList(row.match.subscores?.skills_matched);
              const missing = asList(row.match.subscores?.skills_missing);
              return (
                <Card key={row.job.id} className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <Link className="text-sm font-semibold hover:underline" href={row.job.url || "/jobs"}>
                        {row.job.title}
                      </Link>
                      <p className="text-xs text-slate-500">
                        {row.job.company}
                        {row.job.location ? ` · ${row.job.location}` : ""}
                      </p>
                    </div>
                    <Badge tone={row.match.match_percent >= 80 ? "green" : row.match.match_percent >= 65 ? "amber" : "slate"}>
                      {Math.round(row.match.match_percent)}% match
                    </Badge>
                  </div>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <div>
                      <p className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-emerald-700">
                        <Target className="h-3 w-3" /> Covered ({matched.length})
                      </p>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {matched.length === 0 ? (
                          <span className="text-xs text-slate-500">none recorded</span>
                        ) : (
                          matched.map((skill) => (
                            <Badge key={skill} tone="green">
                              {skill}
                            </Badge>
                          ))
                        )}
                      </div>
                    </div>
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-amber-700">
                        Missing ({missing.length})
                      </p>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {missing.length === 0 ? (
                          <span className="text-xs text-slate-500">nothing missing on paper</span>
                        ) : (
                          missing.map((skill) => (
                            <Badge key={skill} tone="amber">
                              {skill}
                            </Badge>
                          ))
                        )}
                      </div>
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        </>
      )}
    </AppShell>
  );
}
