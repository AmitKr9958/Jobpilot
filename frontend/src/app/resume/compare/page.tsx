"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, FileDiff, Loader2 } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import {
  Badge,
  Card,
  EmptyState,
  ErrorBanner,
  Loading,
  PageHeader,
  buttonPrimary,
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface ResumeItem {
  id: number;
  title: string;
  file_type?: string | null;
  created_at?: string | null;
}

interface SectionDiff {
  section: string;
  added: string[];
  removed: string[];
  modified: string[];
}

interface Warning {
  type: string;
  severity: "high" | "medium" | "low";
  detail: string;
}

interface Comparison {
  resume_a_id: number;
  resume_b_id: number;
  sections: SectionDiff[];
  warnings: Warning[];
  summary: { sections_changed: number; added: number; removed: number; modified: number; warnings: number };
  note?: string;
}

function CompareContent() {
  const [resumes, setResumes] = useState<ResumeItem[]>([]);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const payload = await api<{ items?: ResumeItem[] } | ResumeItem[]>("/api/v1/resumes");
      const items = Array.isArray(payload) ? payload : payload.items || [];
      setResumes(items);
      if (items.length >= 2) {
        setA(String(items[0].id));
        setB(String(items[1].id));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load your résumés.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function compare() {
    if (!a || !b) {
      setError("Choose two résumés to compare.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api<Comparison>(`/api/v1/resumes/${a}/compare/${b}`);
      setComparison(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not compare these résumés.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Compare résumés"
        description="Section-level differences between two of your résumés, with factual-consistency warnings. The original résumé is never modified and nothing is auto-accepted."
        actions={
          <Link href="/resume" className={buttonPrimary}>
            Back to résumé studio
          </Link>
        }
      />
      {error ? <ErrorBanner message={error} /> : null}

      {loading ? (
        <Loading label="Loading your résumés…" />
      ) : resumes.length < 2 ? (
        <Card>
          <EmptyState
            title="You need two résumés to compare"
            description="Upload another résumé (or generate a tailored version) to compare versions."
            action={
              <Link href="/resume" className={buttonPrimary}>
                Go to résumé studio
              </Link>
            }
          />
        </Card>
      ) : (
        <>
          <Card className="mb-5 p-4">
            <div className="flex flex-wrap items-end gap-3">
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">Original</span>
                <select value={a} onChange={(event) => setA(event.target.value)} className={inputClass}>
                  {resumes.map((resume) => (
                    <option key={resume.id} value={resume.id}>
                      {resume.title || `Résumé #${resume.id}`}
                    </option>
                  ))}
                </select>
              </label>
              <ArrowRight className="mb-2 h-4 w-4 text-slate-400" aria-hidden="true" />
              <label className="block">
                <span className="mb-1 block text-sm font-medium text-slate-700">Modified / tailored</span>
                <select value={b} onChange={(event) => setB(event.target.value)} className={inputClass}>
                  {resumes.map((resume) => (
                    <option key={resume.id} value={resume.id}>
                      {resume.title || `Résumé #${resume.id}`}
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" className={buttonPrimary} disabled={busy} onClick={() => void compare()}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <FileDiff className="h-4 w-4" aria-hidden="true" />}
                {busy ? "Comparing…" : "Compare"}
              </button>
            </div>
          </Card>

          {comparison ? (
            <>
              <div className="mb-4 grid gap-3 sm:grid-cols-4">
                {[
                  ["Sections changed", comparison.summary.sections_changed],
                  ["Added lines", comparison.summary.added],
                  ["Removed lines", comparison.summary.removed],
                  ["Warnings", comparison.summary.warnings],
                ].map(([label, value]) => (
                  <Card key={String(label)} className="p-3">
                    <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
                    <p className="text-2xl font-semibold text-slate-900">{value}</p>
                  </Card>
                ))}
              </div>

              {comparison.warnings.length ? (
                <Card className="mb-4 border-amber-200 bg-amber-50 p-4">
                  <h2 className="flex items-center gap-2 font-semibold text-amber-900">
                    <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                    Factual consistency warnings (review before accepting)
                  </h2>
                  <ul className="mt-2 space-y-2 text-sm text-amber-900">
                    {comparison.warnings.map((warning, index) => (
                      <li key={`${warning.type}-${index}`} className="flex flex-wrap items-start gap-2">
                        <Badge tone={warning.severity === "high" ? "red" : "amber"}>{warning.severity}</Badge>
                        <span>{warning.detail}</span>
                      </li>
                    ))}
                  </ul>
                </Card>
              ) : (
                <Card className="mb-4 p-4">
                  <p className="text-sm text-slate-600">No factual-consistency warnings detected in the extracted sections.</p>
                </Card>
              )}

              <div className="space-y-4">
                {comparison.sections.length === 0 ? (
                  <Card>
                    <EmptyState title="No differences found" description="The extracted sections of these two résumés are identical." />
                  </Card>
                ) : (
                  comparison.sections.map((section) => (
                    <Card key={section.section} className="p-4">
                      <h2 className="font-semibold capitalize text-slate-900">{section.section}</h2>
                      <div className="mt-2 grid gap-3 md:grid-cols-2">
                        <div>
                          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-rose-700">Removed / original</p>
                          {section.removed.length ? (
                            <ul className="space-y-1 text-sm">
                              {section.removed.map((line, index) => (
                                <li key={`r-${index}`} className="rounded bg-rose-50 px-2 py-1 text-rose-900">
                                  − {line}
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <p className="text-sm text-slate-500">Nothing removed</p>
                          )}
                        </div>
                        <div>
                          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-emerald-700">Added / modified</p>
                          {section.added.length ? (
                            <ul className="space-y-1 text-sm">
                              {section.added.map((line, index) => (
                                <li key={`a-${index}`} className="rounded bg-emerald-50 px-2 py-1 text-emerald-900">
                                  + {line}
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <p className="text-sm text-slate-500">Nothing added</p>
                          )}
                        </div>
                      </div>
                      {section.modified.length ? (
                        <div className="mt-3">
                          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-indigo-700">Modified</p>
                          <ul className="space-y-1 text-sm">
                            {section.modified.map((line, index) => (
                              <li key={`m-${index}`} className="rounded bg-indigo-50 px-2 py-1 text-indigo-900">
                                {line}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </Card>
                  ))
                )}
              </div>
              <p className="mt-3 text-xs text-slate-500">{comparison.note}</p>
            </>
          ) : null}
        </>
      )}
    </>
  );
}

export default function CompareResumesPage() {
  return (
    <AppShell>
      <CompareContent />
    </AppShell>
  );
}
