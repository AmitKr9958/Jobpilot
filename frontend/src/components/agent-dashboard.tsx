"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  Database,
  FileCheck2,
  KeyRound,
  Loader2,
  PauseCircle,
  Play,
  RefreshCw,
  Settings2,
  ShieldAlert,
  Square,
  Table2,
  Trash2,
} from "lucide-react";
import { ApiError, api } from "@/lib/api";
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

/* -------------------------------------------------------------------------- */
/* Types (mirror backend/app/services/agent/service.py DTOs)                   */
/* -------------------------------------------------------------------------- */
interface WorkerStatus {
  running: boolean;
  status: string;
  pid?: number | null;
  paused: boolean;
  emergency_stop: boolean;
  heartbeat_age_seconds?: number | null;
  last_job_id?: number | null;
  started_at?: string | null;
}

interface SheetsStatus {
  configured: boolean;
  connected: boolean;
  spreadsheet_id?: string | null;
  tab?: string | null;
  last_sync_at?: string | null;
  last_error?: string | null;
  mode: string;
}

interface AgentSettings {
  auto_submit: boolean;
  auto_submit_confirmed?: boolean;
  headless: boolean;
  ai_model?: string | null;
  max_attempts: number;
  daily_submission_limit: number;
  sheets_tab?: string | null;
  sheets_enabled: boolean;
  sheets_spreadsheet_id?: string | null;
  browser_timeout_seconds: number;
}

interface AgentStatus {
  worker: WorkerStatus;
  sheets: SheetsStatus;
  browser: { healthy: boolean; url?: string; mode?: string; error?: string; chrome_available?: boolean };
  ai: { model?: string | null; provider?: string | null; available: boolean; detail?: string | null };
  stats: Record<string, number>;
  settings: AgentSettings;
}

interface AgentJob {
  id: number;
  company?: string | null;
  title?: string | null;
  url: string;
  location?: string | null;
  status: string;
  priority?: number | null;
  match_score?: number | null;
  attempts?: number | null;
  last_error?: string | null;
  application_reference?: string | null;
  external_job_id?: string | null;
  created_at?: string | null;
}

interface AgentApplication {
  id: number;
  agent_job_id: number;
  status: string;
  ats_platform?: string | null;
  confirmation_reference?: string | null;
  confirmation_text?: string | null;
  submitted_at?: string | null;
  error_details?: string | null;
  job?: { id: number; company?: string; title?: string; url?: string } | null;
}

interface ApplicationDetail {
  application: AgentApplication;
  job?: AgentJob | null;
  attempts: { id: number; attempt_no: number; action: string; result: string; error?: string | null; started_at?: string | null }[];
  questions: { id: number; question_text?: string | null; label?: string | null; field_type: string; required: boolean; category?: string | null; answer?: { answer_text?: string | null; status: string; generated_by?: string } | null }[];
  answers: { question_id: number; answer_text?: string | null; status: string; generated_by?: string; confidence?: number | null }[];
  missing: { id: number; question_text?: string | null; reason?: string | null; resolved: boolean; created_at?: string | null }[];
}

interface MissingInfo {
  id: number;
  question_text?: string | null;
  reason?: string | null;
  application_id?: number | null;
  resolved: boolean;
  resolution_answer?: string | null;
  created_at?: string | null;
}

interface Fact {
  id: number;
  category: string;
  key: string;
  value: unknown;
  display_value: string;
  status: string;
  confidence?: number | null;
  source_document?: string | null;
  verified_at?: string | null;
  approved_at?: string | null;
}

interface ActivityRow {
  id: number;
  level: string;
  event: string;
  message?: string | null;
  created_at?: string | null;
}

const FACT_STATUS_TONE: Record<string, "green" | "amber" | "red" | "slate" | "indigo"> = {
  VERIFIED: "green",
  USER_APPROVED: "indigo",
  INFERRED: "amber",
  NEEDS_USER_INPUT: "red",
  CONFLICTING_INFORMATION: "red",
  EXPIRED: "slate",
};

const JOB_STATUS_TONE: Record<string, "green" | "amber" | "red" | "slate" | "indigo"> = {
  submitted: "green",
  unconfirmed: "amber",
  awaiting_input: "amber",
  ready_to_submit: "indigo",
  pending: "slate",
  processing: "indigo",
  failed: "red",
  blocked: "red",
  duplicate: "slate",
  skipped: "slate",
};

function relative(iso?: string | null): string {
  if (!iso) return "—";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "—";
  const seconds = Math.max(0, Math.round((Date.now() - then) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
  return new Date(iso).toLocaleString();
}

export function AgentDashboard() {
  const [status, setStatus] = useState<AgentStatus | null>(null);
  const [jobs, setJobs] = useState<AgentJob[]>([]);
  const [applications, setApplications] = useState<AgentApplication[]>([]);
  const [missing, setMissing] = useState<MissingInfo[]>([]);
  const [facts, setFacts] = useState<Fact[]>([]);
  const [activity, setActivity] = useState<ActivityRow[]>([]);
  const [detail, setDetail] = useState<ApplicationDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [factDraft, setFactDraft] = useState({ category: "screening_answers", key: "", value: "", status: "USER_APPROVED" });
  const [sheetId, setSheetId] = useState("");
  const [oauthCode, setOauthCode] = useState("");

  const load = useCallback(async () => {
    setError("");
    const [statusRes, jobsRes, appsRes, missingRes, factsRes, activityRes] = await Promise.allSettled([
      api<AgentStatus>("/api/v1/agent/status"),
      api<{ items: AgentJob[] }>("/api/v1/agent/jobs?limit=50"),
      api<{ items: AgentApplication[] }>("/api/v1/agent/applications?limit=50"),
      api<{ items: MissingInfo[] }>("/api/v1/agent/missing-info?resolved=false"),
      api<{ items: Fact[] }>("/api/v1/agent/knowledge"),
      api<{ items: ActivityRow[] }>("/api/v1/agent/activity?limit=30"),
    ]);
    if (statusRes.status === "fulfilled") {
      setStatus(statusRes.value);
      setSheetId(statusRes.value.sheets.spreadsheet_id || "");
    } else {
      const reason = statusRes.reason;
      setError(reason instanceof ApiError ? reason.detail : "The agent API is unavailable. Is the backend running?");
    }
    setJobs(jobsRes.status === "fulfilled" ? jobsRes.value.items || [] : []);
    setApplications(appsRes.status === "fulfilled" ? appsRes.value.items || [] : []);
    setMissing(missingRes.status === "fulfilled" ? missingRes.value.items || [] : []);
    setFacts(factsRes.status === "fulfilled" ? factsRes.value.items || [] : []);
    setActivity(activityRes.status === "fulfilled" ? activityRes.value.items || [] : []);
    setLoading(false);
  }, []);

  useEffect(() => {
    const first = window.setTimeout(() => void load(), 0);
    const timer = window.setInterval(() => void load(), 15000);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(timer);
    };
  }, [load]);

  async function act(key: string, path: string, body?: unknown, method = "POST") {
    setBusy(key);
    setError("");
    setNotice("");
    try {
      const result = await api<Record<string, unknown>>(path, {
        method,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      setNotice(`${key.replace(/-/g, " ")}: ${JSON.stringify(result).slice(0, 300)}`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : `Could not ${key.replace(/-/g, " ")}.`);
    } finally {
      setBusy(null);
    }
  }

  async function openDetail(id: number) {
    setBusy(`detail-${id}`);
    try {
      const value = await api<ApplicationDetail>(`/api/v1/agent/applications/${id}`);
      setDetail(value);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load the application.");
    } finally {
      setBusy(null);
    }
  }

  async function resolveMissing(id: number) {
    const answer = (answers[id] || "").trim();
    if (!answer) {
      setError("Type an answer before resolving.");
      return;
    }
    await act(`resolve-${id}`, `/api/v1/agent/missing-info/${id}/resolve`, { answer, approve_as_fact: true });
    setAnswers((prev) => ({ ...prev, [id]: "" }));
  }

  async function addFact() {
    if (!factDraft.key.trim() || !factDraft.value.trim()) {
      setError("A fact needs a key and a value.");
      return;
    }
    await act("add-fact", "/api/v1/agent/knowledge", factDraft);
    setFactDraft({ ...factDraft, key: "", value: "" });
  }

  const groupedFacts = useMemo(() => {
    const map = new Map<string, Fact[]>();
    for (const fact of facts) map.set(fact.category, [...(map.get(fact.category) || []), fact]);
    return [...map.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [facts]);

  if (loading) return <Loading label="Loading the application agent…" />;

  const worker = status?.worker;
  const workerRunning = Boolean(worker?.running);
  const paused = Boolean(worker?.paused);
  const emergency = Boolean(worker?.emergency_stop);
  const stats = status?.stats || {};

  return (
    <>
      <PageHeader
        title="Autonomous application agent"
        description="Reads your Google Sheets queue, fills job applications with verified facts, submits eligible ones and stops for you whenever a human decision is required. Nothing is fabricated and no CAPTCHA is bypassed."
      />

      <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
        CAPTCHA, DataDome or login-blocked applications are handled in the{" "}
        <a className="font-medium underline" href="/agent/assisted">
          human-assisted queue
        </a>
        : complete the check in Chrome, then resume, preview the verified answers and submit.
      </div>

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <div role="status" className="mb-4 min-w-0 break-words rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          {notice}
        </div>
      ) : null}

      {/* ---------------- status header ---------------- */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Card className="p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Worker</p>
            <Bot className="h-4 w-4 text-indigo-600" aria-hidden="true" />
          </div>
          <div className="mt-2 flex items-center gap-2">
            <Badge tone={emergency ? "red" : workerRunning ? "green" : paused ? "amber" : "slate"}>
              {emergency ? "emergency stop" : workerRunning ? "running" : paused ? "paused" : "stopped"}
            </Badge>
            {worker?.pid ? <span className="text-xs text-slate-500">pid {worker.pid}</span> : null}
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Heartbeat: {worker?.heartbeat_age_seconds != null ? `${worker.heartbeat_age_seconds}s ago` : "—"}
          </p>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Google Sheets</p>
            <Table2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />
          </div>
          <div className="mt-2">
            <Badge tone={status?.sheets.connected ? "green" : status?.sheets.configured ? "amber" : "slate"}>
              {status?.sheets.connected ? `connected (${status.sheets.mode})` : status?.sheets.configured ? "needs authorization" : "not configured"}
            </Badge>
          </div>
          <p className="mt-2 truncate text-xs text-slate-500" title={status?.sheets.spreadsheet_id || ""}>
            {status?.sheets.spreadsheet_id || "No spreadsheet linked"}
          </p>
          <p className="text-xs text-slate-400">Last sync: {relative(status?.sheets.last_sync_at)}</p>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Chrome / Playwright</p>
            <Play className="h-4 w-4 text-indigo-600" aria-hidden="true" />
          </div>
          <div className="mt-2">
            <Badge tone={status?.browser.healthy ? "green" : "red"}>
              {status?.browser.healthy ? "browser service online" : "browser service offline"}
            </Badge>
          </div>
          <p className="mt-2 truncate text-xs text-slate-500">{status?.browser.url}</p>
          <p className="text-xs text-slate-400">{status?.browser.chrome_available ? "Chrome detected" : "Chrome not detected"}</p>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Local AI</p>
            <Database className="h-4 w-4 text-amber-600" aria-hidden="true" />
          </div>
          <div className="mt-2">
            <Badge tone={status?.ai.available ? "green" : "amber"}>
              {status?.ai.available ? status.ai.provider || "provider ready" : "deterministic only"}
            </Badge>
          </div>
          <p className="mt-2 text-xs text-slate-500">Model: {status?.ai.model || "—"}</p>
          <p className="text-xs text-slate-400">{status?.ai.detail || ""}</p>
        </Card>
      </div>

      {/* ---------------- controls ---------------- */}
      <Card className="mt-4 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className={buttonPrimary}
            disabled={busy !== null || workerRunning || emergency}
            onClick={() => void act("start-worker", "/api/v1/agent/worker/start")}
          >
            {busy === "start-worker" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Play className="h-4 w-4" aria-hidden="true" />}
            Start worker
          </button>
          <button
            type="button"
            className={buttonSecondary}
            disabled={busy !== null || !workerRunning}
            onClick={() => void act("stop-worker", "/api/v1/agent/worker/stop")}
          >
            {busy === "stop-worker" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Square className="h-4 w-4" aria-hidden="true" />}
            Stop
          </button>
          <button
            type="button"
            className={buttonSecondary}
            disabled={busy !== null}
            onClick={() => void act(paused ? "resume-worker" : "pause-worker", paused ? "/api/v1/agent/worker/resume" : "/api/v1/agent/worker/pause", paused ? undefined : { reason: "Paused from the dashboard" })}
          >
            <PauseCircle className="h-4 w-4" aria-hidden="true" />
            {paused ? "Resume" : "Pause"}
          </button>
          <button
            type="button"
            className={buttonSecondary}
            disabled={busy !== null}
            onClick={() => {
              if (window.confirm("Emergency stop blocks every new submission until you resume. Continue?")) {
                void act("emergency-stop", "/api/v1/agent/worker/emergency-stop");
              }
            }}
          >
            <ShieldAlert className="h-4 w-4 text-rose-600" aria-hidden="true" />
            Emergency stop
          </button>
          <button
            type="button"
            className={buttonSecondary}
            disabled={busy !== null || paused || emergency}
            onClick={() => void act("run-once", "/api/v1/agent/run-once")}
          >
            {busy === "run-once" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <RefreshCw className="h-4 w-4" aria-hidden="true" />}
            Process one job now
          </button>
          <span className="text-xs text-slate-500">
            One application at a time. Automatic submission is{" "}
            {status?.settings.auto_submit && status.settings.auto_submit_confirmed !== false ? "ON" : "OFF"}.
          </span>
        </div>
      </Card>

      {/* ---------------- stats ---------------- */}
      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
        {[
          ["pending", "Pending"],
          ["processing", "Processing"],
          ["awaiting_input", "Awaiting you"],
          ["submitted", "Submitted"],
          ["unconfirmed", "Unconfirmed"],
          ["failed", "Failed"],
          ["duplicate", "Duplicates"],
          ["blocked", "Blocked"],
        ].map(([key, label]) => (
          <Card key={key} className="p-3">
            <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</p>
            <p className="mt-1 text-xl font-semibold text-slate-900">{stats[key] ?? "—"}</p>
          </Card>
        ))}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        {/* ---------------- Sheets setup ---------------- */}
        <Card className="p-4">
          <h2 className="flex items-center gap-2 font-semibold">
            <Table2 className="h-4 w-4 text-emerald-600" aria-hidden="true" /> Google Sheets queue
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            The spreadsheet is the queue and report; the local database is the authoritative record. JobPilot never asks for your Google password.
          </p>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row">
            <label className="flex-1 text-xs font-medium text-slate-600">
              Spreadsheet ID
              <input className={inputClass} value={sheetId} onChange={(event) => setSheetId(event.target.value)} placeholder="1AbCdEf…" />
            </label>
            <button
              type="button"
              className={`${buttonSecondary} self-end`}
              disabled={busy !== null || !sheetId.trim()}
              onClick={() => void act("link-sheet", "/api/v1/agent/sheets/spreadsheet", { spreadsheet_id: sheetId.trim() })}
            >
              Save
            </button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            <button
              type="button"
              className={buttonSecondary}
              onClick={async () => {
                try {
                  const result = await api<{ url: string }>("/api/v1/agent/sheets/oauth-url");
                  window.open(result.url, "_blank", "noopener,noreferrer");
                } catch (err) {
                  setError(err instanceof ApiError ? err.detail : "Could not start Google authorization.");
                }
              }}
            >
              <KeyRound className="h-4 w-4" aria-hidden="true" /> Connect with Google
            </button>
            <button type="button" className={buttonSecondary} disabled={busy !== null} onClick={() => void act("sync-sheets", "/api/v1/agent/sheets/sync")}>
              {busy === "sync-sheets" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <RefreshCw className="h-4 w-4" aria-hidden="true" />}
              Sync now
            </button>
            <button type="button" className={buttonSecondary} disabled={busy !== null} onClick={() => void act("disconnect-sheets", "/api/v1/agent/sheets/disconnect")}>
              Disconnect
            </button>
          </div>
          <div className="mt-2 flex flex-col gap-2 sm:flex-row">
            <label className="flex-1 text-xs font-medium text-slate-600">
              Authorization code from Google
              <input className={inputClass} value={oauthCode} onChange={(event) => setOauthCode(event.target.value)} placeholder="4/0Ax…" />
            </label>
            <button
              type="button"
              className={`${buttonSecondary} self-end`}
              disabled={busy !== null || !oauthCode.trim()}
              onClick={async () => {
                await act("oauth-callback", "/api/v1/agent/sheets/oauth-callback", { code: oauthCode.trim() });
                setOauthCode("");
              }}
            >
              Finish connection
            </button>
          </div>
          {status?.sheets.last_error ? <p className="mt-2 text-xs text-rose-600">{status.sheets.last_error}</p> : null}
        </Card>

        {/* ---------------- settings ---------------- */}
        <Card className="p-4">
          <h2 className="flex items-center gap-2 font-semibold">
            <Settings2 className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Execution policy
          </h2>
          {status ? (
            <div className="mt-3 space-y-3 text-sm">
              <label className="flex items-start gap-2">
                <input
                  aria-label="Automatic submission"
                  type="checkbox"
                  className="mt-1"
                  checked={status.settings.auto_submit && status.settings.auto_submit_confirmed !== false}
                  onChange={(event) => void act("auto-submit", "/api/v1/agent/settings", { auto_submit: event.target.checked }, "PUT")}
                />
                <span>
                  <span className="font-medium">Automatic submission</span>
                  <span className="block text-xs text-slate-500">
                    When on, applications that pass every validation are submitted automatically. Sensitivity: a submitted application cannot be undone.
                  </span>
                </span>
              </label>
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="text-xs font-medium text-slate-600">
                  Local model
                  <input
                    className={inputClass}
                    defaultValue={status.settings.ai_model || "qwen3.5:2b"}
                    onBlur={(event) => void act("ai-model", "/api/v1/agent/settings", { ai_model: event.target.value }, "PUT")}
                  />
                </label>
                <label className="text-xs font-medium text-slate-600">
                  Max attempts per job
                  <input
                    type="number"
                    min={1}
                    max={10}
                    className={inputClass}
                    defaultValue={status.settings.max_attempts}
                    onBlur={(event) => void act("max-attempts", "/api/v1/agent/settings", { max_attempts: Number(event.target.value) }, "PUT")}
                  />
                </label>
                <label className="text-xs font-medium text-slate-600">
                  Daily submission limit
                  <input
                    type="number"
                    min={1}
                    max={200}
                    className={inputClass}
                    defaultValue={status.settings.daily_submission_limit}
                    onBlur={(event) => void act("daily-limit", "/api/v1/agent/settings", { daily_submission_limit: Number(event.target.value) }, "PUT")}
                  />
                </label>
                <label className="flex items-center gap-2 text-xs font-medium text-slate-600">
                  <input
                    aria-label="Run Chrome headless"
                    type="checkbox"
                    checked={status.settings.headless}
                    onChange={(event) => void act("headless", "/api/v1/agent/settings", { headless: event.target.checked }, "PUT")}
                  />
                  Run Chrome headless
                </label>
              </div>
            </div>
          ) : (
            <p className="mt-2 text-sm text-slate-500">Settings unavailable until the API responds.</p>
          )}
        </Card>
      </div>

      {/* ---------------- jobs ---------------- */}
      <Card className="mt-4 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 font-semibold">
            <Table2 className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Job queue ({jobs.length})
          </h2>
          <button type="button" className={buttonSecondary} disabled={busy !== null} onClick={() => void load()}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
          </button>
        </div>
        {jobs.length === 0 ? (
          <div className="mt-3">
            <EmptyState title="No jobs queued yet" description="Add rows to your Google Sheet (Job_ID, Company, Job_Title, Job_URL, …) and press Sync now. Queued rows appear here with their status." />
          </div>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 pr-3 font-medium">Company</th>
                  <th className="py-1 pr-3 font-medium">Title</th>
                  <th className="py-1 pr-3 font-medium">Status</th>
                  <th className="py-1 pr-3 font-medium">Match</th>
                  <th className="py-1 pr-3 font-medium">Attempts</th>
                  <th className="py-1 pr-3 font-medium">Reference</th>
                  <th className="py-1 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id} className="border-t border-slate-100">
                    <td className="py-1.5 pr-3">{job.company || "—"}</td>
                    <td className="py-1.5 pr-3">
                      <span className="block max-w-[22rem] truncate" title={job.url}>{job.title || job.url}</span>
                      {job.last_error ? <span className="block max-w-[22rem] truncate text-[11px] text-rose-600" title={job.last_error}>{job.last_error}</span> : null}
                    </td>
                    <td className="py-1.5 pr-3"><Badge tone={JOB_STATUS_TONE[job.status] || "slate"}>{job.status}</Badge></td>
                    <td className="py-1.5 pr-3">{job.match_score != null ? Math.round(job.match_score) : "—"}</td>
                    <td className="py-1.5 pr-3">{job.attempts ?? 0}</td>
                    <td className="py-1.5 pr-3">{job.application_reference || "—"}</td>
                    <td className="py-1.5">
                      <div className="flex gap-2">
                        <button type="button" className="font-medium text-indigo-700 hover:underline" disabled={busy !== null} onClick={() => void act(`retry-${job.id}`, `/api/v1/agent/jobs/${job.id}/retry`)}>
                          Retry
                        </button>
                        <button type="button" className="font-medium text-slate-600 hover:underline" disabled={busy !== null} onClick={() => void act(`skip-${job.id}`, `/api/v1/agent/jobs/${job.id}`, undefined, "DELETE")}>
                          Skip
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* ---------------- missing info ---------------- */}
      <Card className="mt-4 p-4">
        <h2 className="flex items-center gap-2 font-semibold">
          <AlertTriangle className="h-4 w-4 text-amber-600" aria-hidden="true" /> Missing information ({missing.length})
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          The agent stops instead of guessing. Answer here; approved answers can be stored as knowledge facts so the same question is answered automatically next time.
        </p>
        {missing.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">Nothing waiting on you.</p>
        ) : (
          <ul className="mt-3 space-y-3">
            {missing.map((row) => (
              <li key={row.id} className="rounded-lg border border-slate-200 p-3">
                <p className="text-sm font-medium">{row.question_text || "Question"}</p>
                <p className="mt-1 text-xs text-rose-600">{row.reason || "Needs your input"}</p>
                <div className="mt-2 flex flex-col gap-2 sm:flex-row">
                  <input
                    className={inputClass}
                    value={answers[row.id] || ""}
                    onChange={(event) => setAnswers((prev) => ({ ...prev, [row.id]: event.target.value }))}
                    placeholder="Your approved answer"
                    aria-label={`Answer for ${row.question_text || "question"}`}
                  />
                  <button type="button" className={buttonPrimary} disabled={busy !== null} onClick={() => void resolveMissing(row.id)}>
                    <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Resolve + save fact
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* ---------------- applications ---------------- */}
      <Card className="mt-4 p-4">
        <h2 className="flex items-center gap-2 font-semibold">
          <FileCheck2 className="h-4 w-4 text-emerald-600" aria-hidden="true" /> Applications ({applications.length})
        </h2>
        {applications.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">No applications attempted yet.</p>
        ) : (
          <div className="mt-3 space-y-2">
            {applications.map((application) => (
              <div key={application.id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={JOB_STATUS_TONE[application.status] || "slate"}>{application.status}</Badge>
                  <span className="font-medium">{application.job?.company || "—"}</span>
                  <span className="text-slate-600">{application.job?.title || ""}</span>
                  {application.ats_platform ? <Badge tone="slate">{application.ats_platform}</Badge> : null}
                  {application.confirmation_reference ? <span className="text-xs text-emerald-700">ref {application.confirmation_reference}</span> : null}
                  <span className="ml-auto text-xs text-slate-500">{relative(application.submitted_at)}</span>
                </div>
                <div className="mt-1 flex flex-wrap gap-3 text-xs">
                  <button type="button" className="font-medium text-indigo-700 hover:underline" onClick={() => void openDetail(application.id)}>
                    Details & evidence
                  </button>
                  {application.error_details ? <span className="text-rose-600">{application.error_details.slice(0, 140)}</span> : null}
                </div>
              </div>
            ))}
          </div>
        )}
        {detail ? (
          <div className="mt-3 rounded-lg border border-indigo-200 bg-indigo-50/40 p-3 text-xs">
            <div className="flex items-center justify-between">
              <p className="font-semibold text-slate-800">Application #{detail.application.id}</p>
              <button type="button" className="text-slate-600 hover:underline" onClick={() => setDetail(null)}>Close</button>
            </div>
            <p className="mt-1 text-slate-600">
              Status: {detail.application.status} · ATS: {detail.application.ats_platform || "unknown"} · Reference: {detail.application.confirmation_reference || "—"}
            </p>
            {detail.application.confirmation_text ? (
              <p className="mt-1 line-clamp-3 text-slate-600">{detail.application.confirmation_text}</p>
            ) : null}
            <div className="mt-2 flex flex-wrap gap-2">
              <a className="font-medium text-indigo-700 hover:underline" href={`/api/v1/agent/evidence/${detail.application.id}`} download>
                Download evidence
              </a>
            </div>
            <div className="mt-2 grid gap-2 md:grid-cols-2">
              <div>
                <p className="font-semibold text-slate-700">Attempts</p>
                <ul className="mt-1 space-y-0.5">
                  {detail.attempts.map((attempt) => (
                    <li key={attempt.id}>
                      #{attempt.attempt_no} {attempt.action} → {attempt.result} {attempt.error ? `· ${attempt.error.slice(0, 90)}` : ""}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="font-semibold text-slate-700">Questions & answers</p>
                <ul className="mt-1 space-y-1">
                  {detail.questions.map((question) => (
                    <li key={question.id}>
                      <span className="text-slate-600">{question.label || question.question_text}</span>
                      <span className="ml-1">
                        <Badge tone={question.answer?.status === "approved" ? "green" : "amber"}>
                          {question.answer?.status || "unanswered"}
                        </Badge>
                      </span>
                      {question.answer?.answer_text ? <span className="block text-slate-500">{question.answer.answer_text.slice(0, 160)}</span> : null}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        ) : null}
      </Card>

      {/* ---------------- knowledge ---------------- */}
      <Card className="mt-4 p-4">
        <h2 className="flex items-center gap-2 font-semibold">
          <Database className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Professional knowledge ({facts.length} facts)
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Only <strong>VERIFIED</strong> and <strong>USER_APPROVED</strong> facts can be used in application answers. Rebuild from your profile and résumé after updating them.
        </p>
        <div className="mt-2 flex flex-wrap gap-2">
          <button type="button" className={buttonSecondary} disabled={busy !== null} onClick={() => void act("seed-knowledge", "/api/v1/agent/knowledge/seed")}>
            {busy === "seed-knowledge" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <RefreshCw className="h-4 w-4" aria-hidden="true" />}
            Rebuild from profile + résumé
          </button>
        </div>
        <div className="mt-3 grid gap-2 sm:grid-cols-4">
          <input className={inputClass} placeholder="category" value={factDraft.category} onChange={(event) => setFactDraft({ ...factDraft, category: event.target.value })} aria-label="Fact category" />
          <input className={inputClass} placeholder="key (e.g. custom_notice)" value={factDraft.key} onChange={(event) => setFactDraft({ ...factDraft, key: event.target.value })} aria-label="Fact key" />
          <input className={inputClass} placeholder="value" value={factDraft.value} onChange={(event) => setFactDraft({ ...factDraft, value: event.target.value })} aria-label="Fact value" />
          <button type="button" className={buttonPrimary} disabled={busy !== null} onClick={() => void addFact()}>
            Add fact
          </button>
        </div>
        <div className="mt-3 space-y-3">
          {groupedFacts.map(([category, rows]) => (
            <div key={category}>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{category}</p>
              <div className="mt-1 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <tbody>
                    {rows.map((fact) => (
                      <tr key={fact.id} className="border-t border-slate-100">
                        <td className="w-56 py-1 pr-3 font-medium text-slate-700">{fact.key}</td>
                        <td className="max-w-[28rem] py-1 pr-3">
                          <span className="line-clamp-2" title={String(fact.display_value || "")}>{String(fact.display_value || "—")}</span>
                        </td>
                        <td className="w-44 py-1 pr-3"><Badge tone={FACT_STATUS_TONE[fact.status] || "slate"}>{fact.status}</Badge></td>
                        <td className="w-28 py-1 pr-3 text-slate-500">{fact.source_document || "—"}</td>
                        <td className="w-20 py-1">
                          <button
                            type="button"
                            className="text-slate-500 hover:text-rose-600"
                            aria-label={`Delete fact ${fact.key}`}
                            disabled={busy !== null}
                            onClick={() => void act(`delete-fact-${fact.id}`, `/api/v1/agent/knowledge/${fact.id}`, undefined, "DELETE")}
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </div>
      </Card>

      {/* ---------------- activity ---------------- */}
      <Card className="mt-4 p-4">
        <h2 className="flex items-center gap-2 font-semibold">
          <Activity className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Recent activity
        </h2>
        {activity.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">No activity yet.</p>
        ) : (
          <ul className="mt-3 space-y-1 text-xs">
            {activity.map((row) => (
              <li key={row.id} className="flex items-start gap-2 border-t border-slate-100 py-1">
                <span className="w-20 shrink-0 text-slate-400">{relative(row.created_at)}</span>
                <Badge tone={row.level === "error" ? "red" : row.level === "warn" ? "amber" : "slate"}>{row.level}</Badge>
                <span className="shrink-0 font-medium text-slate-700">{row.event}</span>
                <span className="truncate text-slate-600" title={row.message || ""}>{row.message}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <p className="mt-4 text-xs text-slate-500">
        <Clock className="mr-1 inline h-3 w-3" aria-hidden="true" />
        Runs only while this computer is powered on, awake and online. The agent never bypasses CAPTCHA or MFA and never submits an application you did not authorize it to attempt.
      </p>
    </>
  );
}
