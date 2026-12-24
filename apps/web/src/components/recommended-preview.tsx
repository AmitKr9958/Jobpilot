"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Target } from "lucide-react";
import { Badge, Card, buttonSecondary } from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface Recommendation {
  job: { id: number; title: string; company_name?: string | null; location?: string | null };
  match: { match_percent: number };
}

export function RecommendedPreview() {
  const [items, setItems] = useState<Recommendation[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const rows = await api<Recommendation[]>("/api/v1/jobs/recommended?limit=3&scan=25");
        if (!cancelled) setItems(Array.isArray(rows) ? rows : []);
      } catch (err) {
        if (!cancelled) setError(err instanceof ApiError ? err.detail : "Recommendations unavailable.");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Card className="mb-6 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold">
          <Target className="h-4 w-4 text-indigo-600" aria-hidden="true" />
          Top matches for you
        </h2>
        <Link href="/recommended" className={buttonSecondary}>
          View all recommendations
        </Link>
      </div>
      {error ? (
        <p className="mt-2 text-sm text-rose-700">{error}</p>
      ) : items.length === 0 ? (
        <p className="mt-2 text-sm text-slate-500">
          Add skills and experience to your profile to rank the job registry against you.
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-slate-100">
          {items.map(({ job, match }) => (
            <li key={job.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-900">{job.title}</p>
                <p className="text-xs text-slate-500">
                  {job.company_name || "Company not provided"} · {job.location || "Location not provided"}
                </p>
              </div>
              <Badge tone={match.match_percent >= 70 ? "green" : match.match_percent >= 40 ? "amber" : "slate"}>
                {Math.round(match.match_percent)}% match
              </Badge>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
