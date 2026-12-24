"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Check,
  ClipboardCopy,
  Download,
  FileSignature,
  Loader2,
  Pencil,
  RefreshCw,
  Save,
  X,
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
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

/** Mirrors backend/app/schemas/cover_letters.py :: CoverLetterRead. */
interface CoverLetter {
  id: number;
  user_id: number;
  job_id: number;
  resume_id?: number | null;
  status: string;
  content: string;
  version: string;
  generated_at: string;
  created_at: string;
  updated_at: string;
}

/** The subset of JobRead used to label a letter. */
interface JobLabel {
  id: number;
  title: string;
  company_name?: string | null;
}

function CoverLettersContent() {
  const [letters, setLetters] = useState<CoverLetter[]>([]);
  const [jobs, setJobs] = useState<Record<number, JobLabel>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [savingId, setSavingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      // This endpoint returns a bare JSON array, not a paginated envelope.
      const rows = await api<CoverLetter[]>("/api/v1/cover-letters/me");
      const list = Array.isArray(rows) ? rows : [];
      setLetters(list);

      // Labels live on the job record, so resolve each referenced job once.
      const jobIds = Array.from(new Set(list.map((row) => row.job_id))).filter(Boolean);
      if (jobIds.length) {
        const results = await Promise.allSettled(
          jobIds.map((jobId) => api<JobLabel>(`/api/v1/jobs/${jobId}`)),
        );
        const map: Record<number, JobLabel> = {};
        results.forEach((result) => {
          if (result.status === "fulfilled") map[result.value.id] = result.value;
        });
        setJobs(map);
      } else {
        setJobs({});
      }
    } catch (err) {
      setLetters([]);
      setError(err instanceof ApiError ? err.detail : "Cover letters could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  function startEdit(letter: CoverLetter) {
    setEditingId(letter.id);
    setDraft(letter.content);
    setNotice("");
    setError("");
  }

  function cancelEdit() {
    setEditingId(null);
    setDraft("");
  }

  async function saveEdit(letter: CoverLetter) {
    if (!draft.trim()) {
      setError("A cover letter body cannot be empty.");
      return;
    }
    setSavingId(letter.id);
    setError("");
    setNotice("");
    try {
      // POST upserts on (user_id, job_id), so this persists the edited body.
      const updated = await api<CoverLetter>("/api/v1/cover-letters", {
        method: "POST",
        body: JSON.stringify({
          job_id: letter.job_id,
          resume_id: letter.resume_id ?? null,
          content: draft,
          version: letter.version || "v1",
        }),
      });
      setLetters((rows) => rows.map((row) => (row.id === letter.id ? updated : row)));
      setEditingId(null);
      setDraft("");
      setNotice("Cover letter updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Cover letter could not be saved.");
    } finally {
      setSavingId(null);
    }
  }

  async function copyToClipboard(letter: CoverLetter) {
    setError("");
    try {
      await navigator.clipboard.writeText(letter.content);
      setCopiedId(letter.id);
      window.setTimeout(() => setCopiedId((id) => (id === letter.id ? null : id)), 2000);
    } catch {
      setError("Your browser blocked clipboard access. Use Download .txt instead.");
    }
  }

  function downloadTxt(letter: CoverLetter) {
    const job = jobs[letter.job_id];
    const safeTitle = (job?.title || `job-${letter.job_id}`)
      .replace(/[^a-z0-9]+/gi, "-")
      .replace(/^-+|-+$/g, "")
      .toLowerCase();
    const blob = new Blob([letter.content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `cover-letter-${safeTitle || "draft"}.txt`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <>
      <PageHeader
        title="Cover letters"
        description="Letters drafted from your profile and a specific job. Edit the body, copy it, or download it as plain text."
        actions={
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => void load()} className={buttonSecondary} disabled={loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Refresh
            </button>
            <Link href="/jobs" className={buttonPrimary}>
              <FileSignature className="h-4 w-4" aria-hidden="true" />
              Generate from a job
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
        <Loading label="Loading cover letters…" />
      ) : letters.length === 0 ? (
        <Card>
          <EmptyState
            title="No cover letters yet"
            description="Open a job and choose “Generate cover letter”. The draft is written from your saved profile and that job description, then stored here."
            action={
              <Link href="/jobs" className={`${buttonPrimary} mt-2`}>
                <FileSignature className="h-4 w-4" aria-hidden="true" />
                Go to Discover Jobs
              </Link>
            }
          />
        </Card>
      ) : (
        <ul className="space-y-3">
          {letters.map((letter) => {
            const job = jobs[letter.job_id];
            const editing = editingId === letter.id;
            return (
              <li key={letter.id}>
                <Card className="p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate font-medium text-slate-900">
                        {job?.title || `Job #${letter.job_id}`}
                      </p>
                      <p className="truncate text-sm text-slate-600">
                        {job?.company_name || "Company not recorded"}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                        <Badge tone={letter.status === "final" ? "green" : "slate"}>{letter.status}</Badge>
                        <span>Version {letter.version}</span>
                        <span>
                          · Created {(letter.created_at || letter.generated_at || "").slice(0, 10) || "unknown"}
                        </span>
                        {letter.updated_at && letter.updated_at.slice(0, 10) !== (letter.created_at || "").slice(0, 10) ? (
                          <span>· Edited {letter.updated_at.slice(0, 10)}</span>
                        ) : null}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {editing ? (
                        <>
                          <button
                            type="button"
                            onClick={() => void saveEdit(letter)}
                            disabled={savingId === letter.id}
                            className={buttonPrimary}
                          >
                            {savingId === letter.id ? (
                              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                            ) : (
                              <Save className="h-4 w-4" aria-hidden="true" />
                            )}
                            {savingId === letter.id ? "Saving…" : "Save"}
                          </button>
                          <button type="button" onClick={cancelEdit} className={buttonSecondary}>
                            <X className="h-4 w-4" aria-hidden="true" />
                            Cancel
                          </button>
                        </>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => startEdit(letter)}
                            className={buttonSecondary}
                            aria-label={`Edit cover letter for ${job?.title || `job ${letter.job_id}`}`}
                          >
                            <Pencil className="h-4 w-4" aria-hidden="true" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => void copyToClipboard(letter)}
                            className={buttonSecondary}
                            aria-label={`Copy cover letter for ${job?.title || `job ${letter.job_id}`}`}
                          >
                            {copiedId === letter.id ? (
                              <Check className="h-4 w-4 text-emerald-600" aria-hidden="true" />
                            ) : (
                              <ClipboardCopy className="h-4 w-4" aria-hidden="true" />
                            )}
                            {copiedId === letter.id ? "Copied" : "Copy"}
                          </button>
                          <button
                            type="button"
                            onClick={() => downloadTxt(letter)}
                            className={buttonSecondary}
                            aria-label={`Download cover letter for ${job?.title || `job ${letter.job_id}`} as text`}
                          >
                            <Download className="h-4 w-4" aria-hidden="true" />
                            .txt
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  <div className="mt-3">
                    {editing ? (
                      <label className="block">
                        <span className="mb-1 block text-xs font-medium text-slate-600">Cover letter body</span>
                        <textarea
                          rows={12}
                          value={draft}
                          onChange={(event) => setDraft(event.target.value)}
                          className={`${inputClass} w-full font-mono text-xs leading-relaxed`}
                        />
                      </label>
                    ) : (
                      <p className="whitespace-pre-line rounded-lg bg-slate-50 p-3 text-sm leading-relaxed text-slate-700">
                        {letter.content.length > 700
                          ? `${letter.content.slice(0, 700).trimEnd()}…`
                          : letter.content}
                      </p>
                    )}
                  </div>
                </Card>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

export default function CoverLettersPage() {
  return (
    <AppShell>
      <CoverLettersContent />
    </AppShell>
  );
}
