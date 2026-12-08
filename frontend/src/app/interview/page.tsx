"use client";

import { useCallback, useEffect, useState } from "react";
import { ClipboardCheck, Loader2, Sparkles } from "lucide-react";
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
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface InterviewRecord {
  id: number;
  job_id?: number | null;
  stage: string;
  status: string;
  interview_date?: string | null;
  scheduled_date?: string | null;
  interviewer?: string | null;
  notes?: string | null;
}

interface PrepGuide {
  prep_guide?: string;
  focus_skills?: string[];
  provider?: string;
  model?: string | null;
}

const STAR_ITEMS = [
  "Situation — set the scene in one sentence",
  "Task — what you were responsible for",
  "Action — what you personally did",
  "Result — the measurable outcome (only real numbers)",
];

function InterviewContent() {
  const [interviews, setInterviews] = useState<InterviewRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [jobDescription, setJobDescription] = useState("");
  const [prep, setPrep] = useState<PrepGuide | null>(null);
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState<Record<number, boolean>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const rows = await api<InterviewRecord[]>("/api/v1/interviews");
      setInterviews(Array.isArray(rows) ? rows : []);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load interview rounds.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function generatePrep(event: React.FormEvent) {
    event.preventDefault();
    if (!jobTitle.trim()) {
      setError("Enter the role you are preparing for.");
      return;
    }
    setBusy(true);
    setError("");
    setPrep(null);
    try {
      const result = await api<PrepGuide>("/api/v1/ai/interview-prep", {
        method: "POST",
        body: JSON.stringify({
          job_title: jobTitle.trim(),
          job_description: jobDescription.trim(),
          hosted_consent: false,
        }),
      });
      setPrep(result);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? `${err.detail} You can still use the STAR checklist below.`
          : "Interview preparation could not be generated; use the STAR checklist below.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Interview preparation"
        description="Role-specific questions and honest talking points grounded in your stored profile — plus a STAR checklist. No fabricated experience or company facts."
      />
      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-6 xl:grid-cols-2">
        <Card className="p-5">
          <h2 className="flex items-center gap-2 font-semibold">
            <Sparkles className="h-4 w-4 text-indigo-600" aria-hidden="true" />
            Job-specific preparation
          </h2>
          <form className="mt-3 space-y-3" onSubmit={generatePrep}>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">Target role</span>
              <input
                value={jobTitle}
                onChange={(event) => setJobTitle(event.target.value)}
                className={inputClass}
                placeholder="Senior Power BI Developer"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">Job description (optional)</span>
              <textarea
                rows={5}
                value={jobDescription}
                onChange={(event) => setJobDescription(event.target.value)}
                className={inputClass}
                placeholder="Paste the job description for sharper questions…"
              />
            </label>
            <button type="submit" disabled={busy} className={buttonPrimary}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
              {busy ? "Preparing…" : "Generate preparation"}
            </button>
          </form>

          {prep ? (
            <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={prep.provider === "deterministic" ? "amber" : "green"}>
                  {prep.provider === "deterministic" ? "offline checklist" : "AI generated"}
                </Badge>
                {prep.focus_skills?.length ? (
                  <span className="text-xs text-slate-600">Focus: {prep.focus_skills.slice(0, 8).join(", ")}</span>
                ) : null}
              </div>
              <pre className="jp-scrollbar mt-2 max-h-72 overflow-auto whitespace-pre-wrap text-xs leading-5 text-slate-700">
                {prep.prep_guide || "No preparation generated."}
              </pre>
              <p className="mt-2 text-[11px] text-slate-500">
                Review before use. Suggestions never invent employers, dates or achievements.
              </p>
            </div>
          ) : null}
        </Card>

        <div className="space-y-6">
          <Card className="p-5">
            <h2 className="flex items-center gap-2 font-semibold">
              <ClipboardCheck className="h-4 w-4 text-indigo-600" aria-hidden="true" />
              STAR answer checklist
            </h2>
            <ul className="mt-3 space-y-2 text-sm text-slate-700">
              {STAR_ITEMS.map((item, index) => (
                <li key={item}>
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-1 h-4 w-4 rounded border-slate-300"
                      checked={Boolean(checked[index])}
                      onChange={(event) =>
                        setChecked((current) => ({ ...current, [index]: event.target.checked }))
                      }
                    />
                    <span>{item}</span>
                  </label>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-slate-500">
              Only use real numbers and outcomes you can verify. JobPilot never invents achievements.
            </p>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-semibold">Your interview rounds</h2>
              <button type="button" onClick={() => void load()} className={buttonSecondary}>
                Refresh
              </button>
            </div>
            {loading ? (
              <Loading label="Loading interview rounds…" />
            ) : interviews.length === 0 ? (
              <EmptyState
                title="No interview rounds recorded"
                description="Add an interview round from the Applications page when a real conversation is scheduled."
              />
            ) : (
              <ul className="mt-3 divide-y divide-slate-100">
                {interviews.map((record) => (
                  <li key={record.id} className="py-2 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-slate-800">{record.stage}</span>
                      <Badge tone={record.status === "completed" ? "green" : "slate"}>{record.status}</Badge>
                      {record.interview_date ? <span className="text-xs text-slate-500">{record.interview_date}</span> : null}
                    </div>
                    {record.interviewer ? <p className="text-xs text-slate-500">Interviewer: {record.interviewer}</p> : null}
                    {record.notes ? <p className="mt-1 text-xs text-slate-600">{record.notes}</p> : null}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

export default function InterviewPage() {
  return (
    <AppShell>
      <InterviewContent />
    </AppShell>
  );
}
