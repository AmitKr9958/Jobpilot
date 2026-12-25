"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  ArrowUpRight,
  Bookmark,
  BookmarkCheck,
  Bot,
  BriefcaseBusiness,
  ExternalLink,
  Filter,
  Loader2,
  MapPin,
  Search,
  Sparkles,
  Target,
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
import { generateViaLocalBridge, getHostedAIConsent } from "@/lib/extension-bridge";

interface Job {
  id: number;
  title: string;
  company_name?: string | null;
  location?: string | null;
  remote_allowed: boolean;
  employment_type?: string | null;
  salary_range?: string | null;
  seniority?: string | null;
  job_description?: string | null;
  url: string;
  source: string;
  posted_date?: string | null;
  created_at?: string | null;
  source_reviewed?: boolean;
  job_status: string;
}

interface MatchResult {
  match_score: number;
  match_percent: number;
  subscores: {
    skills_match: number;
    experience_match: number;
    education_match?: number;
    skills_matched?: string | null;
    skills_missing?: string | null;
    rationale?: string | null;
    recommendation?: string | null;
  };
}

interface DiscoverResponse {
  jobs: Job[];
  created: number;
  existing: number;
  unavailable: { source: string; reason: string }[];
  sources: Record<string, number>;
  attribution: string[];
}

const SOURCE_OPTIONS = [
  { id: "arbeitnow", label: "Arbeitnow" },
  { id: "remotive", label: "Remotive" },
  { id: "himalayas", label: "Himalayas (remote)" },
  { id: "adzuna", label: "Adzuna (key required)" },
];

function salary(job: Job) {
  return job.salary_range || "Not provided";
}

function labelForKey(key: string): string {
  return key
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

/** Renders an arbitrary AI response as readable text/lists instead of raw JSON. */
function ReadableValue({ value }: { value: unknown }): ReactNode {
  if (value === null || value === undefined || value === "") {
    return <span className="text-slate-400">Not provided</span>;
  }
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-slate-400">None</span>;
    return (
      <ul className="mt-1 list-inside list-disc space-y-0.5">
        {value.map((item, index) => (
          <li key={index}>
            {item && typeof item === "object" ? <ReadableValue value={item} /> : String(item)}
          </li>
        ))}
      </ul>
    );
  }
  if (typeof value === "object") {
    return (
      <dl className="mt-1 space-y-1 border-l border-slate-200 pl-2">
        {Object.entries(value as Record<string, unknown>).map(([key, nested]) => (
          <div key={key}>
            <dt className="text-[11px] font-medium text-slate-500">{labelForKey(key)}</dt>
            <dd>
              <ReadableValue value={nested} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  if (typeof value === "number") return <span className="tabular-nums">{value}</span>;
  if (typeof value === "boolean") return <span>{value ? "Yes" : "No"}</span>;
  return <span className="whitespace-pre-wrap">{String(value)}</span>;
}

const ANALYSIS_FIELD_ORDER = [
  "match_score",
  "match_percent",
  "score",
  "rationale",
  "summary",
  "analysis",
  "matched_skills",
  "skills_matched",
  "missing_skills",
  "skills_missing",
  "recommendation",
  "recommendations",
  "strengths",
  "gaps",
];

function AssistantStructuredResult({
  mode,
  data,
}: {
  mode: "analyze" | "skills_gap";
  data: Record<string, unknown>;
}) {
  const entries = Object.entries(data);
  const ordered = [
    ...ANALYSIS_FIELD_ORDER.flatMap((key) => entries.filter(([entryKey]) => entryKey === key)),
    ...entries.filter(([entryKey]) => !ANALYSIS_FIELD_ORDER.includes(entryKey)),
  ];
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
        {mode === "analyze" ? "Job analysis" : "Skills gap"}
      </p>
      <dl className="mt-2 space-y-2">
        {ordered.map(([key, value]) => (
          <div key={key}>
            <dt className="text-xs font-medium text-slate-600">{labelForKey(key)}</dt>
            <dd className="text-sm text-slate-800">
              <ReadableValue value={value} />
            </dd>
          </div>
        ))}
      </dl>
      <details className="mt-2 border-t border-slate-200 pt-2">
        <summary className="cursor-pointer text-[11px] font-medium text-slate-500">
          Raw response (all fields)
        </summary>
        <pre className="jp-scrollbar mt-1 max-h-56 overflow-auto rounded bg-white p-2 text-[11px] text-slate-600">
          {JSON.stringify(data, null, 2)}
        </pre>
      </details>
    </div>
  );
}

function JobsContent() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [keywords, setKeywords] = useState("");
  const [location, setLocation] = useState("");
  const [remoteOnly, setRemoteOnly] = useState(false);
  const [employmentType, setEmploymentType] = useState("");
  const [sources, setSources] = useState<string[]>([
    "arbeitnow",
    "remotive",
    "himalayas",
  ]);
  const [selected, setSelected] = useState<Job | null>(null);
  const [match, setMatch] = useState<MatchResult | null>(null);
  const [coverLetter, setCoverLetter] = useState("");
  const [coverBusy, setCoverBusy] = useState(false);
  const [savedIds, setSavedIds] = useState<Set<number>>(new Set());
  const [savedOnly, setSavedOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [totalJobs, setTotalJobs] = useState(0);
  const [copilotTab, setCopilotTab] = useState<"cover" | "screening" | "interview" | "assistant">("cover");
  const [screeningQs, setScreeningQs] = useState(
    "Why are you interested in this role?\nDescribe a relevant project and your impact.",
  );
  const [screeningAnswers, setScreeningAnswers] = useState<string[]>([]);
  const [copilotText, setCopilotText] = useState("");
  const [copilotBusy, setCopilotBusy] = useState(false);
  const [seniorityFilter, setSeniorityFilter] = useState("");
  const [savedSearches, setSavedSearches] = useState<{ id: number; name: string; query: string; filters_json?: string | null }[]>([]);
  const [recentJobs, setRecentJobs] = useState<Job[]>([]);
  const [assistantPrompt, setAssistantPrompt] = useState("What skills should I emphasize for this role?");
  const [assistantOutput, setAssistantOutput] = useState("");
  const [assistantData, setAssistantData] = useState<{
    mode: "analyze" | "skills_gap";
    data: Record<string, unknown>;
  } | null>(null);
  const [batchScores, setBatchScores] = useState<Record<number, MatchResult>>({});
  const [atsBoardToken, setAtsBoardToken] = useState("");

  const runBatchMatch = useCallback(async (items: Job[]) => {
    const ids = items.map((j) => j.id).slice(0, 50);
    if (ids.length === 0) return;
    try {
      const res = await api<{ matches: (MatchResult & { job_id: number })[] }>(
        "/api/v1/jobs/match/batch",
        {
          method: "POST",
          body: JSON.stringify({ job_ids: ids, recompute: false }),
        },
      );
      if (Array.isArray(res?.matches)) {
        setBatchScores((prev) => {
          const next = { ...prev };
          for (const m of res.matches) next[m.job_id] = m;
          return next;
        });
      }
    } catch {
      // Optional batch pre-scoring should never block browsing
    }
  }, []);

  const loadRegistry = useCallback(async (targetPage = 1) => {
    setLoading(true);
    setError("");
    try {
      const [jobsResult, savedResult, searchesResult, recentResult] = await Promise.all([
        api<{ items: Job[]; total: number }>(`/api/v1/jobs?page=${targetPage}&page_size=25`),
        api<{ items: { job_id: number }[] }>("/api/v1/saved-jobs"),
        api<{ id: number; name: string; query: string; filters_json?: string | null }[]>("/api/v1/search-history/saved").catch(() => []),
        api<{ job: Job; viewed_at: string }[]>("/api/v1/jobs/recent/me?limit=5").catch(() => []),
      ]);
      setJobs(jobsResult.items);
      setTotalJobs(jobsResult.total);
      setPage(targetPage);
      setSavedIds(new Set(savedResult.items.map((item) => item.job_id)));
      setSavedSearches(Array.isArray(searchesResult) ? searchesResult : []);
      setRecentJobs(Array.isArray(recentResult) ? recentResult.map((r) => r.job).filter(Boolean) : []);
      void runBatchMatch(jobsResult.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load the job registry.");
    } finally {
      setLoading(false);
    }
  }, [runBatchMatch]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadRegistry(), 0);
    return () => window.clearTimeout(timer);
  }, [loadRegistry]);

  async function discover() {
    setWorking("discover");
    setError("");
    setNotice("");
    try {
      const combinedSources = [...sources];
      const extraSlug = atsBoardToken.trim();
      if (extraSlug) combinedSources.push(extraSlug);
      const result = await api<DiscoverResponse>(
        "/api/v1/jobs/discover",
        {
          method: "POST",
          body: JSON.stringify({
            keywords,
            location,
            sources: combinedSources.slice(0, 5),
            limit: 50,
          }),
        },
        90_000,
      );
      setPage(1);
      setJobs(result.jobs);
      void runBatchMatch(result.jobs);
      const unavailable = result.unavailable
        .map((item) => `${item.source}: ${item.reason}`)
        .join(" · ");
      setNotice(
        `Fetched ${result.jobs.length} live records (${result.created} new, ${result.existing} already tracked).` +
          (unavailable ? ` Unavailable — ${unavailable}` : ""),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Live discovery failed.");
    } finally {
      setWorking("");
    }
  }

  async function filterRegistry() {
    setWorking("filter");
    setError("");
    setNotice("");
    try {
      const result = await api<Job[]>("/api/v1/jobs/search", {
        method: "POST",
        body: JSON.stringify({
          keywords: keywords || null,
          location: location || null,
          remote: remoteOnly ? true : null,
          employment_type: employmentType || null,
        }),
      });
      setPage(1);
      setJobs(result);
      setTotalJobs(result.length);
      setNotice(`${result.length} matching records in your registry.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Search failed.");
    } finally {
      setWorking("");
    }
  }

  async function saveCurrentSearch() {
    const label = keywords.trim() || location.trim() || "Saved Job Search";
    setError("");
    try {
      await api("/api/v1/search-history/saved", {
        method: "POST",
        body: JSON.stringify({
          name: label.slice(0, 80),
          query: keywords.trim(),
          filters_json: JSON.stringify({
            keywords: keywords.trim(),
            location: location.trim(),
            remote_only: remoteOnly,
            employment_type: employmentType.trim(),
          }),
          is_alert_enabled: false,
        }),
      });
      const res = await api<{ id: number; name: string; query: string; filters_json?: string | null }[]>("/api/v1/search-history/saved");
      setSavedSearches(Array.isArray(res) ? res : []);
      setNotice(`Saved search "${label}".`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save search.");
    }
  }

  async function deleteSavedSearch(id: number) {
    try {
      await api(`/api/v1/search-history/saved/${id}`, { method: "DELETE" });
      setSavedSearches((curr) => curr.filter((s) => s.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not delete saved search.");
    }
  }

  async function runMatch(job: Job) {
    setSelected(job);
    setMatch(null);
    setCoverLetter("");
    setAssistantOutput("");
    setWorking(`match-${job.id}`);
    setError("");
    try {
      const [result] = await Promise.all([
        api<MatchResult>(`/api/v1/jobs/${job.id}/match`, { method: "GET" }),
        api(`/api/v1/jobs/${job.id}/view`, { method: "POST" }).catch(() => null),
      ]);
      setMatch(result);
      setRecentJobs((prev) => [job, ...prev.filter((j) => j.id !== job.id)].slice(0, 5));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Match calculation failed.");
    } finally {
      setWorking("");
    }
  }

  async function createApplication(job: Job) {
    setWorking(`apply-${job.id}`);
    setError("");
    try {
      await api(`/api/v1/applications`, {
        method: "POST",
        body: JSON.stringify({
          job_id: job.id,
          application_url: job.url,
          status: "Review Required",
          reviewed: false,
        }),
      });
      setNotice(`Application record created for “${job.title}”. Nothing was submitted.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create application record.");
    } finally {
      setWorking("");
    }
  }

  async function toggleSaved(job: Job) {
    const isSaved = savedIds.has(job.id);
    setWorking(`save-${job.id}`);
    setError("");
    try {
      if (isSaved) {
        await api(`/api/v1/saved-jobs/${job.id}`, { method: "DELETE" });
        setSavedIds((current) => {
          const next = new Set(current);
          next.delete(job.id);
          return next;
        });
        setNotice(`Removed “${job.title}” from saved jobs.`);
      } else {
        await api("/api/v1/saved-jobs", {
          method: "POST",
          body: JSON.stringify({ job_id: job.id }),
        });
        setSavedIds((current) => new Set(current).add(job.id));
        setNotice(`Saved “${job.title}”. Nothing was submitted.`);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not update saved jobs.");
    } finally {
      setWorking("");
    }
  }

  async function draftCoverLetter(job: Job, useLocalBridge = false) {
    if (!job.job_description) {
      setError("This source did not provide a description, so a tailored letter is not possible.");
      return;
    }
    setCoverBusy(true);
    setError("");
    try {
      if (useLocalBridge) {
        const res = await generateViaLocalBridge(
          "cover_letter",
          "Write a concise, factual 3-paragraph cover letter. Do not invent facts.",
          `Job: ${job.title} at ${job.company_name || "the company"}\nDescription: ${job.job_description.slice(0, 6000)}`,
          180_000,
        );
        setCoverLetter(res.content);
      } else {
        const result = await api<{ content: string }>(
          `/api/v1/cover-letters/${job.id}/generate`,
          {
            method: "POST",
            body: JSON.stringify({
              job_title: job.title,
              job_description: job.job_description,
              hosted_consent: getHostedAIConsent(),
            }),
          },
          320_000,
        );
        setCoverLetter(result.content);
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
            ? err.message
            : "Cover letter generation failed.",
      );
    } finally {
      setCoverBusy(false);
    }
  }

  async function draftScreening(job: Job) {
    const questions = screeningQs
      .split("\n")
      .map((q) => q.trim())
      .filter(Boolean);
    if (!questions.length) {
      setError("Enter at least one screening question.");
      return;
    }
    setCopilotBusy(true);
    setError("");
    try {
      const answers = await api<string[]>(
        `/api/v1/screening/${job.id}/draft-answers`,
        {
          method: "POST",
          body: JSON.stringify({
            job_title: job.title,
            job_description: job.job_description || job.title,
            questions,
            hosted_consent: getHostedAIConsent(),
          }),
        },
        320_000,
      );
      setScreeningAnswers(answers);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not draft screening answers.");
    } finally {
      setCopilotBusy(false);
    }
  }

  async function runLocalCopilot(job: Job, kind: "interview_prep" | "recruiter_message") {
    setCopilotBusy(true);
    setError("");
    setCopilotText("");
    try {
      const prompt =
        kind === "interview_prep"
          ? `Create 5 targeted technical + behavioral interview prep questions and concise talking points for:\nRole: ${job.title}\nCompany: ${job.company_name || "Unknown"}\nDescription: ${(job.job_description || "").slice(0, 4000)}`
          : `Draft a short, polite 4-sentence LinkedIn/email outreach message to a recruiter for:\nRole: ${job.title}\nCompany: ${job.company_name || "Unknown"}\nDescription: ${(job.job_description || "").slice(0, 3000)}`;
      try {
        const res = await generateViaLocalBridge(
          kind === "interview_prep" ? "interview_prep" : "career_assistant",
          "You are a factual, concise career copilot. Never invent candidate credentials.",
          prompt,
          180_000,
        );
        setCopilotText(res.content);
        return;
      } catch (bridgeErr) {
        if (kind === "interview_prep") {
          const backendRes = await api<{ questions?: string[]; prep?: string; analysis?: string }>(
            "/api/v1/ai/interview-prep",
            {
              method: "POST",
              body: JSON.stringify({
                job_id: job.id,
                job_title: job.title,
                job_description: (job.job_description || "").slice(0, 4000),
                hosted_consent: getHostedAIConsent(),
              }),
            },
            200_000,
          );
          setCopilotText(
            backendRes.prep ||
              backendRes.analysis ||
              (Array.isArray(backendRes.questions)
                ? backendRes.questions.join("\n")
                : JSON.stringify(backendRes, null, 2)),
          );
          return;
        }
        throw bridgeErr;
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local AI bridge unavailable. Check AI & settings.");
    } finally {
      setCopilotBusy(false);
    }
  }

  async function runAssistantAction(job: Job, mode: "analyze" | "skills_gap" | "ask") {
    setCopilotBusy(true);
    setError("");
    setAssistantOutput("");
    setAssistantData(null);
    const hostedConsent = getHostedAIConsent();
    try {
      if (mode === "analyze") {
        const res = await api<Record<string, unknown>>(
          "/api/v1/ai/analyze-job",
          {
            method: "POST",
            body: JSON.stringify({
              job_id: job.id,
              job_title: job.title,
              job_description: job.job_description || job.title,
              hosted_consent: hostedConsent,
            }),
          },
          320_000,
        );
        setAssistantData({ mode: "analyze", data: res || {} });
      } else if (mode === "skills_gap") {
        const res = await api<Record<string, unknown>>(
          "/api/v1/ai/skills-gap",
          {
            method: "POST",
            body: JSON.stringify({
              job_id: job.id,
              job_title: job.title,
              job_description: job.job_description || job.title,
              hosted_consent: hostedConsent,
            }),
          },
          320_000,
        );
        setAssistantData({ mode: "skills_gap", data: res || {} });
      } else {
        const res = await api<{ reply?: string; content?: string; answer?: string }>(
          "/api/v1/ai/career-assistant",
          {
            method: "POST",
            body: JSON.stringify({
              message: assistantPrompt,
              job_id: job.id,
              hosted_consent: hostedConsent,
            }),
          },
          320_000,
        );
        const text = res.reply || res.content || res.answer;
        if (text) {
          setAssistantOutput(text);
        } else {
          setAssistantData({ mode: "analyze", data: (res || {}) as Record<string, unknown> });
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "AI Assistant request failed.");
    } finally {
      setCopilotBusy(false);
    }
  }

  const visibleJobs = useMemo(
    () =>
      jobs.filter((j) => {
        if (savedOnly && !savedIds.has(j.id)) return false;
        if (seniorityFilter && !(j.seniority || "").toLowerCase().includes(seniorityFilter.toLowerCase())) {
          return false;
        }
        return true;
      }),
    [jobs, savedIds, savedOnly, seniorityFilter],
  );

  const selectedDescription = useMemo(
    () =>
      (selected?.job_description || "")
        .replace(/<[^>]+>/g, " ")
        .replace(/&nbsp;/gi, " ")
        .replace(/&amp;/gi, "&")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, 1200),
    [selected],
  );

  return (
    <>
      <PageHeader
        title="Find jobs"
        description="Search public sources or your local registry. Records keep their original source link and never invent salary data."
      />

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {notice}
        </div>
      ) : null}

      <Card className="mb-6 p-4">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          <label className="block xl:col-span-2">
            <span className="mb-1 block text-sm font-medium text-slate-700">Keywords</span>
            <input
              value={keywords}
              onChange={(event) => setKeywords(event.target.value)}
              className={inputClass}
              placeholder="Power BI, data analyst, SQL…"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-sm font-medium text-slate-700">Location</span>
            <input
              value={location}
              onChange={(event) => setLocation(event.target.value)}
              className={inputClass}
              placeholder="India, Remote, Delhi…"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-sm font-medium text-slate-700">Employment type</span>
            <input
              value={employmentType}
              onChange={(event) => setEmploymentType(event.target.value)}
              className={inputClass}
              placeholder="Full time, contract…"
            />
          </label>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={remoteOnly}
              onChange={(event) => setRemoteOnly(event.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            Remote only
          </label>
          <div className="flex flex-wrap gap-3">
            {SOURCE_OPTIONS.map((source) => (
              <label key={source.id} className="flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={sources.includes(source.id)}
                  onChange={(event) =>
                    setSources((current) =>
                      event.target.checked
                        ? [...new Set([...current, source.id])]
                        : current.filter((item) => item !== source.id),
                    )
                  }
                  className="h-4 w-4 rounded border-slate-300"
                />
                {source.label}
              </label>
            ))}
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <span>Public ATS board:</span>
            <input
              value={atsBoardToken}
              onChange={(e) => setAtsBoardToken(e.target.value)}
              placeholder="greenhouse:slug or lever:slug"
              className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs"
            />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void discover()}
            disabled={working !== "" || sources.length === 0}
            className={buttonPrimary}
          >
            {working === "discover" ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            )}
            Discover live jobs
          </button>
          <button
            type="button"
            onClick={() => void filterRegistry()}
            disabled={working !== ""}
            className={buttonSecondary}
          >
            {working === "filter" ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Filter className="h-4 w-4" aria-hidden="true" />
            )}
            Filter registry
          </button>
          <button type="button" onClick={() => void loadRegistry(1)} className={buttonSecondary}>
            <Search className="h-4 w-4" aria-hidden="true" />
            Latest records
          </button>
          <button
            type="button"
            onClick={() => setSavedOnly((v) => !v)}
            className={savedOnly ? buttonPrimary : buttonSecondary}
          >
            <BookmarkCheck className="h-4 w-4" aria-hidden="true" />
            {savedOnly ? `Saved only (${visibleJobs.length})` : `Saved (${savedIds.size})`}
          </button>
          <button type="button" onClick={() => void saveCurrentSearch()} className={buttonSecondary}>
            <Bookmark className="h-4 w-4" aria-hidden="true" />
            Save search
          </button>
          <select
            aria-label="Seniority filter"
            value={seniorityFilter}
            onChange={(e) => setSeniorityFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm"
          >
            <option value="">All seniority</option>
            <option value="Junior">Junior</option>
            <option value="Mid">Mid</option>
            <option value="Senior">Senior</option>
            <option value="Lead">Lead / Staff</option>
          </select>
        </div>
        {(savedSearches.length > 0 || recentJobs.length > 0) ? (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3 text-xs">
            {savedSearches.map((s) => (
              <span key={s.id} className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-1 text-indigo-800">
                <button
                  type="button"
                  onClick={() => {
                    try {
                      const f = JSON.parse(s.filters_json || "{}") as Record<string, unknown>;
                      setKeywords(String(f.keywords ?? s.query ?? ""));
                      setLocation(String(f.location ?? ""));
                      setRemoteOnly(Boolean(f.remote_only));
                      setEmploymentType(String(f.employment_type ?? ""));
                    } catch {
                      setKeywords(s.query || "");
                    }
                  }}
                  className="hover:underline"
                >
                  {s.name}
                </button>
                <button type="button" aria-label={`Delete saved search ${s.name}`} onClick={() => void deleteSavedSearch(s.id)} className="text-indigo-500 hover:text-indigo-900">
                  ×
                </button>
              </span>
            ))}
            {recentJobs.length > 0 ? (
              <span className="inline-flex items-center gap-1.5 text-slate-500">
                Recent:
                {recentJobs.slice(0, 3).map((rj) => (
                  <button key={rj.id} type="button" onClick={() => void runMatch(rj)} className="rounded bg-slate-100 px-2 py-0.5 text-slate-700 hover:bg-slate-200">
                    {rj.title}
                  </button>
                ))}
              </span>
            ) : null}
          </div>
        ) : null}
      </Card>

      {loading ? (
        <Loading label="Loading job registry…" />
      ) : jobs.length === 0 ? (
        <Card>
          <EmptyState
            title="No jobs yet"
            description="Run Discover live jobs. If a source is unavailable, the reason is shown above instead of substituting fake listings."
            action={
              page > 1 ? (
                <button
                  type="button"
                  onClick={() => void loadRegistry(page - 1)}
                  className={buttonSecondary}
                >
                  Back to previous page
                </button>
              ) : undefined
            }
          />
        </Card>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1.3fr_1fr]">
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
              <h2 className="font-semibold">Results</h2>
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <span>
                  {visibleJobs.length} shown{Math.max(totalJobs, visibleJobs.length) ? ` · ${Math.max(totalJobs, visibleJobs.length)} total` : ""}
                </span>
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => void loadRegistry(page - 1)}
                  className="rounded border border-slate-300 px-2 py-0.5 disabled:opacity-40"
                >
                  Prev
                </button>
                <span>p.{page}</span>
                <button
                  type="button"
                  disabled={page * 25 >= totalJobs || jobs.length < 25}
                  onClick={() => void loadRegistry(page + 1)}
                  className="rounded border border-slate-300 px-2 py-0.5 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
            <ul className="divide-y divide-slate-100">
              {visibleJobs.map((job) => (
                <li key={job.id} className="px-4 py-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-medium text-slate-900">{job.title}</p>
                        {batchScores[job.id] ? (
                          <Badge
                            tone={
                              batchScores[job.id].match_percent >= 70
                                ? "green"
                                : batchScores[job.id].match_percent >= 40
                                  ? "amber"
                                  : "slate"
                            }
                          >
                            {Math.round(batchScores[job.id].match_percent)}% ·{" "}
                            {batchScores[job.id].subscores?.recommendation || "review"}
                          </Badge>
                        ) : null}
                      </div>
                      <p className="text-sm text-slate-600">
                        {job.company_name || "Company not provided"}
                      </p>
                      <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="h-3 w-3" aria-hidden="true" />
                          {job.location || "Not provided"}
                        </span>
                        <span>·</span>
                        <span>{salary(job)}</span>
                        {job.posted_date ? (
                          <>
                            <span>·</span>
                            <span>Posted {job.posted_date}</span>
                          </>
                        ) : null}
                        {job.created_at ? (
                          <>
                            <span>·</span>
                            <span>First discovered {job.created_at.slice(0, 10)}</span>
                          </>
                        ) : null}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Badge tone="indigo">{job.source}</Badge>
                      {job.source_reviewed ? <Badge tone="green">Source checked</Badge> : null}
                      {job.remote_allowed ? <Badge tone="green">Remote</Badge> : null}
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void toggleSaved(job)}
                      disabled={working === `save-${job.id}`}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      {savedIds.has(job.id) ? (
                        <BookmarkCheck className="h-3 w-3 text-emerald-600" aria-hidden="true" />
                      ) : (
                        <Bookmark className="h-3 w-3" aria-hidden="true" />
                      )}
                      {savedIds.has(job.id) ? "Saved" : "Save"}
                    </button>
                    <button
                      type="button"
                      disabled={working === `match-${job.id}`}
                      onClick={() => void runMatch(job)}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      {working === `match-${job.id}` ? (
                        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                      ) : (
                        <Target className="h-3 w-3" aria-hidden="true" />
                      )}
                      Match
                    </button>
                    <button
                      type="button"
                      disabled={working === `apply-${job.id}`}
                      onClick={() => void createApplication(job)}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      <BriefcaseBusiness className="h-3 w-3" aria-hidden="true" />
                      Track
                    </button>
                    <a
                      href={job.url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      Source
                    </a>
                    <Link
                      href={`/resume?jobId=${job.id}`}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-indigo-700 hover:bg-indigo-50"
                    >
                      Tailor
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          </Card>

          <div className="space-y-6">
            <Card className="p-4">
              <h2 className="font-semibold">Match details</h2>
              {!selected ? (
                <p className="mt-2 text-sm text-slate-500">
                  Choose Match on a job to calculate the explainable score from your profile.
                </p>
              ) : (
                <div className="mt-3">
                  <p className="text-sm font-medium text-slate-900">{selected.title}</p>
                  <p className="text-xs text-slate-500">
                    {selected.company_name || "Company not provided"}
                  </p>
                  {working === `match-${selected.id}` ? (
                    <div className="mt-4 flex items-center gap-2 text-sm text-slate-500">
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                      Scoring…
                    </div>
                  ) : match ? (
                    <div className="mt-4">
                      <div className="flex items-baseline gap-2">
                        <span className="text-3xl font-semibold tabular-nums">
                          {Math.round(match.match_percent)}%
                        </span>
                        <Badge
                          tone={
                            match.match_percent >= 70
                              ? "green"
                              : match.match_percent >= 40
                                ? "amber"
                                : "red"
                          }
                        >
                          {match.subscores.recommendation || "review"}
                        </Badge>
                      </div>
                      <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100">
                        <div
                          className="h-full rounded-full bg-indigo-600"
                          style={{ width: `${Math.min(100, Math.max(0, match.match_percent))}%` }}
                        />
                      </div>
                      <dl className="mt-4 space-y-2 text-sm">
                        <div className="flex justify-between gap-3">
                          <dt className="text-slate-500">Skills</dt>
                          <dd className="font-medium">{Math.round(match.subscores.skills_match * 100)}%</dd>
                        </div>
                        <div className="flex justify-between gap-3">
                          <dt className="text-slate-500">Experience</dt>
                          <dd className="font-medium">{Math.round(match.subscores.experience_match * 100)}%</dd>
                        </div>
                        <div className="flex justify-between gap-3">
                          <dt className="text-slate-500">Education</dt>
                          <dd className="font-medium">
                            {Math.round((match.subscores.education_match ?? 0) * 100)}%
                          </dd>
                        </div>
                      </dl>
                      {match.subscores.rationale ? (
                        <p className="mt-3 text-xs text-slate-500">{match.subscores.rationale}</p>
                      ) : null}
                      {match.subscores.skills_matched ? (
                        <p className="mt-3 text-xs text-emerald-700">
                          Matched: {match.subscores.skills_matched}
                        </p>
                      ) : null}
                      {match.subscores.skills_missing ? (
                        <p className="mt-1 text-xs text-amber-700">
                          Gaps: {match.subscores.skills_missing}
                        </p>
                      ) : null}
                    </div>
                  ) : (
                    <p className="mt-2 text-sm text-slate-500">No score loaded.</p>
                  )}
                </div>
              )}
            </Card>

            {selected ? (
              <Card className="p-4">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Bot className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                    <h2 className="font-semibold">AI Copilot</h2>
                  </div>
                  <div className="flex flex-wrap gap-1 text-xs">
                    {(["cover", "screening", "interview", "assistant"] as const).map((tab) => (
                      <button
                        key={tab}
                        type="button"
                        onClick={() => setCopilotTab(tab)}
                        className={`rounded px-2 py-1 font-medium ${
                          copilotTab === tab ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {tab === "cover"
                          ? "Cover letter"
                          : tab === "screening"
                            ? "Screening"
                            : tab === "interview"
                              ? "Prep & Outreach"
                              : "JobPilot Assistant"}
                      </button>
                    ))}
                  </div>
                </div>
                <p className="mt-2 max-h-24 overflow-y-auto rounded-lg bg-slate-50 p-2 text-xs text-slate-600">
                  {selectedDescription || "No description was supplied by this source."}
                </p>

                {copilotTab === "cover" ? (
                  <div className="mt-3 space-y-2">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <button
                        type="button"
                        onClick={() => void draftCoverLetter(selected, false)}
                        disabled={coverBusy}
                        className={buttonPrimary}
                      >
                        {coverBusy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Sparkles className="h-4 w-4" aria-hidden="true" />}
                        {coverBusy ? "Generating…" : "Draft (backend AI)"}
                      </button>
                      <button
                        type="button"
                        onClick={() => void draftCoverLetter(selected, true)}
                        disabled={coverBusy}
                        className={buttonSecondary}
                      >
                        Draft (Local Bridge)
                      </button>
                    </div>
                    {coverLetter ? (
                      <div>
                        <textarea
                          value={coverLetter}
                          onChange={(e) => setCoverLetter(e.target.value)}
                          rows={10}
                          className={`${inputClass} jp-scrollbar font-mono text-xs`}
                          aria-label="Generated cover letter"
                        />
                        <a
                          href={`data:text/plain;charset=utf-8,${encodeURIComponent(coverLetter)}`}
                          download={`cover-letter-${selected.id}.txt`}
                          className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-indigo-700 hover:underline"
                        >
                          <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                          Download text
                        </a>
                      </div>
                    ) : null}
                  </div>
                ) : copilotTab === "screening" ? (
                  <div className="mt-3 space-y-2">
                    <textarea
                      rows={3}
                      value={screeningQs}
                      onChange={(e) => setScreeningQs(e.target.value)}
                      className={inputClass}
                      placeholder="One screening question per line…"
                      aria-label="Screening questions"
                    />
                    <button
                      type="button"
                      onClick={() => void draftScreening(selected)}
                      disabled={copilotBusy}
                      className={`${buttonPrimary} w-full`}
                    >
                      {copilotBusy ? "Drafting answers…" : "Draft screening answers"}
                    </button>
                    {screeningAnswers.length ? (
                      <ul className="space-y-2 rounded-lg bg-slate-50 p-2 text-xs text-slate-700">
                        {screeningAnswers.map((ans, idx) => (
                          <li key={idx} className="border-b border-slate-200 pb-1 last:border-b-0">
                            <strong>A{idx + 1}:</strong> {ans}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ) : copilotTab === "interview" ? (
                  <div className="mt-3 space-y-2">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <button
                        type="button"
                        onClick={() => void runLocalCopilot(selected, "interview_prep")}
                        disabled={copilotBusy}
                        className={buttonPrimary}
                      >
                        Interview prep
                      </button>
                      <button
                        type="button"
                        onClick={() => void runLocalCopilot(selected, "recruiter_message")}
                        disabled={copilotBusy}
                        className={buttonSecondary}
                      >
                        Recruiter outreach
                      </button>
                    </div>
                    {copilotText ? (
                      <textarea
                        readOnly
                        rows={10}
                        value={copilotText}
                        className={`${inputClass} jp-scrollbar font-mono text-xs`}
                        aria-label="Copilot output"
                      />
                    ) : null}
                  </div>
                ) : (
                  <div className="mt-3 space-y-2">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <button
                        type="button"
                        onClick={() => void runAssistantAction(selected, "analyze")}
                        disabled={copilotBusy}
                        className={buttonSecondary}
                      >
                        Analyze JD
                      </button>
                      <button
                        type="button"
                        onClick={() => void runAssistantAction(selected, "skills_gap")}
                        disabled={copilotBusy}
                        className={buttonSecondary}
                      >
                        Skills Gap
                      </button>
                    </div>
                    <input
                      value={assistantPrompt}
                      onChange={(e) => setAssistantPrompt(e.target.value)}
                      className={inputClass}
                      aria-label="Ask career assistant"
                      placeholder="Ask JobPilot career assistant about this role…"
                    />
                    <button
                      type="button"
                      onClick={() => void runAssistantAction(selected, "ask")}
                      disabled={copilotBusy || !assistantPrompt.trim()}
                      className={`${buttonPrimary} w-full`}
                    >
                      {copilotBusy ? "Thinking…" : "Ask Career Assistant"}
                    </button>
                    {assistantData ? (
                      <AssistantStructuredResult mode={assistantData.mode} data={assistantData.data} />
                    ) : assistantOutput ? (
                      <textarea
                        readOnly
                        rows={8}
                        value={assistantOutput}
                        className={`${inputClass} jp-scrollbar font-mono text-xs`}
                        aria-label="Assistant output"
                      />
                    ) : null}
                  </div>
                )}
              </Card>
            ) : null}
          </div>
        </div>
      )}
    </>
  );
}

export default function JobsPage() {
  return (
    <AppShell>
      <JobsContent />
    </AppShell>
  );
}
