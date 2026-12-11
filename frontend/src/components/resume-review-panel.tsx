"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, Loader2, RefreshCw, Save, Trash2, X } from "lucide-react";
import {
  Badge,
  Card,
  EmptyState,
  ErrorBanner,
  Loading,
  buttonPrimary,
  buttonSecondary,
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

/** One employment entry as stored by the parser/correction endpoint. */
export interface ParsedExperience {
  company: string;
  designation: string;
  start_date: string | null;
  end_date: string | null;
  is_current: boolean;
  date_confidence?: string;
  location?: string;
  responsibilities?: string[];
  achievements?: string[];
  technologies?: string[];
  projects?: string[];
  metrics?: string[];
}

interface ParsedSections {
  summary?: string;
  skills?: string[];
  experience?: ParsedExperience[];
  education?: Array<Record<string, unknown>>;
  certifications?: string[];
  projects?: string[];
  awards?: string[];
  languages?: string[];
  publications?: string[];
}

interface SectionsResponse {
  extraction_method?: string;
  total_experience?: {
    summary?: string;
    total_months?: number;
    uncertain?: boolean;
    calculation?: string;
  };
  /** New keyed shape returned by GET /resumes/{id}/sections. */
  structured?: ParsedSections;
  /** Legacy row list: [{section_type, content, ...}]. */
  sections?: ParsedSections | Array<{ section_type: string; content: unknown }>;
}

interface ResumeSummary {
  id: number;
  title: string;
  file_type: string;
}

interface Props {
  resume: ResumeSummary;
  onClose: () => void;
  onNotice?: (message: string) => void;
}

const EMPTY_ENTRY: ParsedExperience = {
  company: "",
  designation: "",
  start_date: "",
  end_date: "",
  is_current: false,
  location: "",
  responsibilities: [],
  achievements: [],
  technologies: [],
};

function joinList(value: string[] | undefined): string {
  return (value || []).join("\n");
}

function splitList(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function formatMonth(value?: string | null): string {
  return value || "Unknown";
}

/**
 * Résumé review & correction.
 *
 * Shows the *structured* employment history extracted from the uploaded
 * document in chronological order and lets the user correct it. Saving writes
 * only the `experience` section; the uploaded original is never modified.
 */
export function ResumeReviewPanel({ resume, onClose, onNotice }: Props) {
  const [sections, setSections] = useState<ParsedSections | null>(null);
  const [meta, setMeta] = useState<{
    extraction_method?: string;
    total_experience?: SectionsResponse["total_experience"];
  }>({});
  const [entries, setEntries] = useState<ParsedExperience[]>([]);
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState<ParsedExperience>({ ...EMPTY_ENTRY });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [reparsing, setReparsing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api<SectionsResponse>(`/api/v1/resumes/${resume.id}/sections`);
      // The API returns both the legacy row list (`sections`) and a keyed
      // `structured` object. Prefer the keyed shape, but fall back to
      // reassembling it from the rows so older backends keep working.
      let parsed: ParsedSections = {};
      if (result.structured && typeof result.structured === "object") {
        parsed = result.structured;
      } else if (Array.isArray(result.sections)) {
        const assembled: Record<string, unknown> = {};
        for (const row of result.sections) {
          if (row && typeof row === "object" && "section_type" in row) {
            assembled[String(row.section_type)] = row.content;
          }
        }
        parsed = assembled as ParsedSections;
      } else if (result.sections && typeof result.sections === "object") {
        parsed = result.sections;
      }
      setSections(parsed);
      setEntries(Array.isArray(parsed.experience) ? parsed.experience : []);
      setMeta({
        extraction_method: result.extraction_method,
        total_experience: result.total_experience,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Extracted sections could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [resume.id]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const sortedEntries = useMemo(() => {
    return entries
      .map((entry, index) => ({ entry, index }))
      .sort((a, b) => {
        const left = a.entry.start_date || "0000";
        const right = b.entry.start_date || "0000";
        return right.localeCompare(left);
      });
  }, [entries]);

  function startEdit(index: number) {
    setEditing(index);
    setDraft({ ...EMPTY_ENTRY, ...entries[index] });
    setError("");
    setNotice("");
  }

  function cancelEdit() {
    setEditing(null);
    setDraft({ ...EMPTY_ENTRY });
  }

  function applyDraft() {
    if (!draft.company.trim() && !draft.designation.trim()) {
      setError("A company or a designation is required.");
      return;
    }
    if (
      (draft.start_date && !/^\d{4}(-\d{2})?$/.test(draft.start_date)) ||
      (draft.end_date && !/^\d{4}(-\d{2})?$/.test(draft.end_date))
    ) {
      setError("Dates must be YYYY or YYYY-MM (or empty).");
      return;
    }
    setEntries((current) => current.map((entry, i) => (i === editing ? { ...draft } : entry)));
    cancelEdit();
  }

  function removeEntry(index: number) {
    setEntries((current) => current.filter((_, i) => i !== index));
    setNotice("Entry removed from the draft. Save to persist.");
  }

  function addEntry() {
    setEntries((current) => [...current, { ...EMPTY_ENTRY }]);
    setEditing(entries.length);
    setDraft({ ...EMPTY_ENTRY });
  }

  async function save() {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const payload = {
        entries: entries.map((entry) => ({
          company: entry.company || "",
          designation: entry.designation || "",
          start_date: entry.start_date || null,
          end_date: entry.is_current ? null : entry.end_date || null,
          is_current: Boolean(entry.is_current),
          location: entry.location || "",
          responsibilities: entry.responsibilities || [],
          achievements: entry.achievements || [],
          technologies: entry.technologies || [],
          projects: entry.projects || [],
          metrics: entry.metrics || [],
        })),
      };
      const result = await api<{ experience: ParsedExperience[]; experience_count: number }>(
        `/api/v1/resumes/${resume.id}/sections/experience`,
        { method: "PUT", body: JSON.stringify(payload) },
      );
      setEntries(result.experience || []);
      setNotice(`Employment history saved (${result.experience_count} roles).`);
      onNotice?.("Employment history saved.");
      setEditing(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Employment history could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  async function reparse() {
    setReparsing(true);
    setError("");
    setNotice("");
    try {
      const result = await api<{
        sections?: ParsedSections;
        experience_count?: number;
        extraction_method?: string;
        total_experience?: SectionsResponse["total_experience"];
      }>(`/api/v1/resumes/${resume.id}/reparse`, { method: "POST" });
      const parsed = result.sections || {};
      setSections(parsed);
      setEntries(Array.isArray(parsed.experience) ? parsed.experience : []);
      setMeta({
        extraction_method: result.extraction_method,
        total_experience: result.total_experience,
      });
      setNotice(
        `Re-parsed the original document (${result.experience_count ?? 0} roles found). ` +
          "The original file was not changed.",
      );
      setEditing(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "The document could not be re-parsed.");
    } finally {
      setReparsing(false);
    }
  }

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">Extracted résumé review — {resume.title}</h2>
          <p className="mt-1 text-xs text-slate-500">
            {resume.file_type.toUpperCase()} · {meta.extraction_method || "heuristic"} · the original
            upload is never modified
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => void reparse()} disabled={reparsing} className={buttonSecondary}>
            {reparsing ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <RefreshCw className="h-4 w-4" aria-hidden="true" />}
            Re-parse
          </button>
          <button type="button" onClick={onClose} className={buttonSecondary} aria-label="Close review">
            <X className="h-4 w-4" aria-hidden="true" /> Close
          </button>
        </div>
      </div>

      {error ? <div className="mt-3"><ErrorBanner message={error} /></div> : null}
      {notice ? (
        <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {notice}
        </p>
      ) : null}

      {loading ? (
        <Loading label="Loading extracted sections…" />
      ) : (
        <>
          {sections?.summary ? (
            <div className="mt-4">
              <h3 className="text-sm font-semibold text-slate-700">Professional summary</h3>
              <p className="mt-1 text-sm text-slate-600">{sections.summary}</p>
            </div>
          ) : null}

          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-700">Employment history</h3>
              {meta.total_experience?.summary ? (
                <Badge tone={meta.total_experience.uncertain ? "amber" : "green"}>
                  {meta.total_experience.summary}
                  {meta.total_experience.uncertain ? " (some dates uncertain)" : ""}
                </Badge>
              ) : null}
            </div>
            {meta.total_experience?.calculation ? (
              <p className="mt-1 text-xs text-slate-500">{meta.total_experience.calculation}</p>
            ) : null}

            {sortedEntries.length === 0 ? (
              <div className="mt-3">
                <EmptyState
                  title="No employment history extracted"
                  description="Add a role manually, or check the original document's formatting and re-parse."
                  action={
                    <button type="button" onClick={addEntry} className={buttonPrimary}>
                      Add employment
                    </button>
                  }
                />
              </div>
            ) : (
              <ol className="mt-3 space-y-2">
                {sortedEntries.map(({ entry, index }) => (
                  <li key={`${entry.company}-${entry.start_date}-${index}`} className="rounded-lg border border-slate-200 bg-white p-3">
                    {editing === index ? (
                      <div className="grid gap-2 sm:grid-cols-2">
                        <label className="block">
                          <span className="text-xs font-medium text-slate-600">Company</span>
                          <input value={draft.company} onChange={(e) => setDraft({ ...draft, company: e.target.value })} className={`${inputClass} mt-1 w-full`} />
                        </label>
                        <label className="block">
                          <span className="text-xs font-medium text-slate-600">Designation</span>
                          <input value={draft.designation} onChange={(e) => setDraft({ ...draft, designation: e.target.value })} className={`${inputClass} mt-1 w-full`} />
                        </label>
                        <label className="block">
                          <span className="text-xs font-medium text-slate-600">Start (YYYY or YYYY-MM)</span>
                          <input value={draft.start_date || ""} onChange={(e) => setDraft({ ...draft, start_date: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="2022-03" />
                        </label>
                        <label className="block">
                          <span className="text-xs font-medium text-slate-600">End (YYYY or YYYY-MM)</span>
                          <input value={draft.end_date || ""} disabled={draft.is_current} onChange={(e) => setDraft({ ...draft, end_date: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="2026-05" />
                        </label>
                        <label className="flex items-center gap-2 text-xs text-slate-700 sm:col-span-2">
                          <input type="checkbox" checked={draft.is_current} onChange={(e) => setDraft({ ...draft, is_current: e.target.checked, end_date: e.target.checked ? "" : draft.end_date })} />
                          I currently work here
                        </label>
                        <label className="block sm:col-span-2">
                          <span className="text-xs font-medium text-slate-600">Location</span>
                          <input value={draft.location || ""} onChange={(e) => setDraft({ ...draft, location: e.target.value })} className={`${inputClass} mt-1 w-full`} />
                        </label>
                        <label className="block sm:col-span-2">
                          <span className="text-xs font-medium text-slate-600">Responsibilities (one per line)</span>
                          <textarea rows={3} value={joinList(draft.responsibilities)} onChange={(e) => setDraft({ ...draft, responsibilities: splitList(e.target.value) })} className={`${inputClass} mt-1 w-full`} />
                        </label>
                        <label className="block sm:col-span-2">
                          <span className="text-xs font-medium text-slate-600">Achievements (one per line)</span>
                          <textarea rows={2} value={joinList(draft.achievements)} onChange={(e) => setDraft({ ...draft, achievements: splitList(e.target.value) })} className={`${inputClass} mt-1 w-full`} />
                        </label>
                        <label className="block sm:col-span-2">
                          <span className="text-xs font-medium text-slate-600">Technologies (comma separated)</span>
                          <input
                            value={(draft.technologies || []).join(", ")}
                            onChange={(e) => setDraft({ ...draft, technologies: e.target.value.split(",").map((t) => t.trim()).filter(Boolean) })}
                            className={`${inputClass} mt-1 w-full`}
                          />
                        </label>
                        <div className="flex flex-wrap gap-2 sm:col-span-2">
                          <button type="button" onClick={applyDraft} className={buttonPrimary}>
                            <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Apply changes
                          </button>
                          <button type="button" onClick={cancelEdit} className={buttonSecondary}>Cancel</button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-medium text-slate-900">{entry.designation || "Role not extracted"}</p>
                          <p className="text-sm text-slate-600">{entry.company || "Company not extracted"}</p>
                          <p className="mt-0.5 text-xs text-slate-500">
                            {formatMonth(entry.start_date)} → {entry.is_current ? "Present" : formatMonth(entry.end_date)}
                            {entry.location ? ` · ${entry.location}` : ""}
                            {entry.date_confidence ? ` · ${entry.date_confidence}` : ""}
                          </p>
                          {(entry.technologies || []).length > 0 ? (
                            <p className="mt-1 text-xs text-slate-600">
                              <span className="font-medium">Technologies:</span> {(entry.technologies || []).join(", ")}
                            </p>
                          ) : null}
                          {(entry.metrics || []).length > 0 ? (
                            <p className="mt-1 text-xs text-slate-600">
                              <span className="font-medium">Metrics:</span> {(entry.metrics || []).join(", ")}
                            </p>
                          ) : null}
                          {(entry.responsibilities || []).length > 0 ? (
                            <ul className="mt-1 list-inside list-disc text-xs text-slate-600">
                              {(entry.responsibilities || []).slice(0, 3).map((item, i) => (
                                <li key={i}>{item}</li>
                              ))}
                            </ul>
                          ) : null}
                        </div>
                        <div className="flex gap-1">
                          <button type="button" onClick={() => startEdit(index)} className={buttonSecondary}>Edit</button>
                          <button
                            type="button"
                            onClick={() => removeEntry(index)}
                            aria-label={`Remove ${entry.designation || "role"}`}
                            className="inline-flex items-center gap-1 rounded-lg bg-rose-50 px-2 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100"
                          >
                            <Trash2 className="h-3 w-3" aria-hidden="true" /> Remove
                          </button>
                        </div>
                      </div>
                    )}
                  </li>
                ))}
              </ol>
            )}

            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={addEntry} className={buttonSecondary}>
                Add employment
              </button>
              <button type="button" onClick={() => void save()} disabled={saving} className={buttonPrimary}>
                {saving ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Save className="h-4 w-4" aria-hidden="true" />}
                Save employment history
              </button>
            </div>
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {(["skills", "education", "certifications", "projects", "awards", "languages", "publications"] as const).map((key) => {
              const value = sections?.[key];
              if (!value || (Array.isArray(value) && value.length === 0)) return null;
              return (
                <div key={key} className="rounded-lg border border-slate-200 p-3">
                  <h3 className="text-sm font-semibold capitalize text-slate-700">{key}</h3>
                  <pre className="jp-scrollbar mt-1 max-h-36 overflow-auto whitespace-pre-wrap text-xs text-slate-600">
                    {Array.isArray(value)
                      ? value
                          .map((item) => (typeof item === "string" ? item : JSON.stringify(item)))
                          .join("\n")
                      : String(value)}
                  </pre>
                </div>
              );
            })}
          </div>
        </>
      )}
    </Card>
  );
}