"use client";

import { useCallback, useEffect, useState } from "react";
import { Download, FileText, Loader2, Save } from "lucide-react";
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

interface Application {
  id: number;
  job_id: number;
  job_title?: string | null;
  job_company?: string | null;
  application_url?: string | null;
  status: string;
  submission_date?: string | null;
  reviewed: boolean;
  notes?: string | null;
  reminder_at?: string | null;
  reminder_note?: string | null;
  created_at: string;
}

interface InterviewRecord {
  id: number;
  job_id?: number | null;
  application_id?: number | null;
  stage: string;
  status: string;
  scheduled_date?: string | null;
  interviewer?: string | null;
  notes?: string | null;
}

const STATUSES = [
  "Saved",
  "Interested",
  "Review Required",
  "Applied",
  "Screening",
  "Interview",
  "Assessment",
  "Offer",
  "Rejected",
  "Withdrawn",
];

interface ReminderItem {
  id: number;
  job_title?: string | null;
  job_company?: string | null;
  status: string;
  reminder_at?: string | null;
  interview_at?: string | null;
}

function ApplicationsContent() {
  const [applications, setApplications] = useState<Application[]>([]);
  const [statusFilter, setStatusFilter] = useState("All");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [remDates, setRemDates] = useState<Record<number, string>>({});
  const [confirming, setConfirming] = useState<Record<number, boolean>>({});
  const [eventsMap, setEventsMap] = useState<Record<number, { id: number; event_type: string; payload?: string | null; created_at: string }[]>>({});
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [interviews, setInterviews] = useState<InterviewRecord[]>([]);
  const [newInterview, setNewInterview] = useState({ appId: "", stage: "technical", scheduled_date: "", interviewer: "" });
  const [interviewBusy, setInterviewBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [result, remResult, intResult] = await Promise.all([
        api<{ items: Application[] }>("/api/v1/applications?page=1&page_size=100"),
        api<ReminderItem[]>("/api/v1/applications/reminders/upcoming?days=30"),
        api<InterviewRecord[]>("/api/v1/interviews"),
      ]);
      setApplications(result.items);
      setReminders(remResult);
      setInterviews(Array.isArray(intResult) ? intResult : []);
      setNotes(
        Object.fromEntries(result.items.map((item) => [item.id, item.notes || ""])),
      );
      setRemDates(
        Object.fromEntries(result.items.map((item) => [item.id, item.reminder_at ? item.reminder_at.slice(0, 10) : ""])),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load applications.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function update(application: Application, changes: Partial<Application>) {
    setBusyId(application.id);
    setError("");
    setNotice("");
    try {
      const updated = await api<Application>(`/api/v1/applications/${application.id}`, {
        method: "PUT",
        body: JSON.stringify(changes),
      });
      setApplications((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      const remResult = await api<ReminderItem[]>("/api/v1/applications/reminders/upcoming?days=30").catch(() => null);
      if (remResult) setReminders(remResult);
      setNotice("Application updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Update failed.");
    } finally {
      setBusyId(null);
    }
  }

  async function submit(application: Application) {
    if (!confirming[application.id]) {
      setError("Tick the confirmation box before recording a submission.");
      return;
    }
    setBusyId(application.id);
    setError("");
    setNotice("");
    try {
      const updated = await api<Application>(
        `/api/v1/applications/${application.id}/submit?confirm=true`,
        { method: "PUT" },
      );
      setApplications((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setNotice("Submission recorded after human confirmation.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Submission could not be recorded.");
    } finally {
      setBusyId(null);
    }
  }

  async function addInterview(event: React.FormEvent) {
    event.preventDefault();
    const app = applications.find((a) => String(a.id) === newInterview.appId);
    if (!app) {
      setError("Select an application first to schedule an interview.");
      return;
    }
    setInterviewBusy(true);
    setError("");
    try {
      const created = await api<InterviewRecord>("/api/v1/interviews", {
        method: "POST",
        body: JSON.stringify({
          job_id: app.job_id,
          application_id: app.id,
          stage: newInterview.stage,
          scheduled_date: newInterview.scheduled_date || null,
          interviewer: newInterview.interviewer || null,
        }),
      });
      setInterviews((prev) => [created, ...prev]);
      setNewInterview({ appId: "", stage: "technical", scheduled_date: "", interviewer: "" });
      setNotice("Interview round recorded.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not record interview.");
    } finally {
      setInterviewBusy(false);
    }
  }

  async function updateInterviewStatus(id: number, status: string) {
    try {
      const updated = await api<InterviewRecord>(`/api/v1/interviews/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setInterviews((prev) => prev.map((it) => (it.id === id ? updated : it)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not update interview.");
    }
  }

  async function removeInterview(id: number) {
    try {
      await api(`/api/v1/interviews/${id}`, { method: "DELETE" });
      setInterviews((prev) => prev.filter((it) => it.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not delete interview.");
    }
  }

  async function loadEvents(appId: number) {
    if (eventsMap[appId]) {
      setEventsMap((curr) => {
        const next = { ...curr };
        delete next[appId];
        return next;
      });
      return;
    }
    try {
      const items = await api<{ id: number; event_type: string; payload?: string | null; created_at: string }[]>(
        `/api/v1/applications/${appId}/events`,
      );
      setEventsMap((curr) => ({ ...curr, [appId]: items }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load application history.");
    }
  }

  function exportCsv() {
    const header = ["id", "job_title", "company", "status", "reviewed", "created_at"];
    const rows = filtered.map((item) => [
      item.id,
      item.job_title || "",
      item.job_company || "",
      item.status,
      item.reviewed,
      item.created_at,
    ]);
    const escapeCsvCell = (value: unknown) => {
      const s = String(value ?? "");
      const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
      return `"${safe.replace(/"/g, '""')}"`;
    };
    const csv = [header, ...rows]
      .map((row) => row.map(escapeCsvCell).join(","))
      .join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "jobpilot-applications.csv";
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
  }

  const filtered =
    statusFilter === "All"
      ? applications
      : applications.filter((item) => item.status === statusFilter);

  return (
    <>
      <PageHeader
        title="Applications"
        description="A deliberate record of what you sent. JobPilot never submits an application on its own."
        actions={
          <button type="button" onClick={exportCsv} disabled={filtered.length === 0} className={buttonSecondary}>
            <Download className="h-4 w-4" aria-hidden="true" />
            Export CSV
          </button>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {notice}
        </div>
      ) : null}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <label htmlFor="status-filter" className="text-sm font-medium text-slate-700">
          Status
        </label>
        <select
          id="status-filter"
          value={statusFilter}
          onChange={(event) => setStatusFilter(event.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
        >
          <option>All</option>
          {STATUSES.map((status) => (
            <option key={status}>{status}</option>
          ))}
        </select>
        <span className="text-sm text-slate-500">{filtered.length} shown</span>
      </div>

      {reminders.length > 0 ? (
        <Card className="mb-4 p-4">
          <h2 className="text-sm font-semibold text-slate-900">Upcoming follow-ups &amp; interviews ({reminders.length})</h2>
          <ul className="mt-2 space-y-1 text-xs text-slate-600">
            {reminders.map((rem) => (
              <li key={rem.id}>
                <span className="font-medium text-slate-800">{rem.job_title || `App #${rem.id}`}</span>
                {rem.job_company ? ` (${rem.job_company})` : ""} · {rem.status}
                {rem.reminder_at ? ` · Reminder: ${rem.reminder_at.slice(0, 10)}` : ""}
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <Card className="mb-4 p-4">
        <h2 className="text-sm font-semibold text-slate-900">Interview tracker ({interviews.length})</h2>
        {applications.length > 0 ? (
          <form onSubmit={addInterview} className="mt-3 grid gap-2 sm:grid-cols-5">
            <select
              required
              aria-label="Interview application"
              value={newInterview.appId}
              onChange={(e) => setNewInterview((c) => ({ ...c, appId: e.target.value }))}
              className={inputClass}
            >
              <option value="">Select application…</option>
              {applications.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.job_title || `Job #${a.job_id}`}
                </option>
              ))}
            </select>
            <select
              aria-label="Interview stage"
              value={newInterview.stage}
              onChange={(e) => setNewInterview((c) => ({ ...c, stage: e.target.value }))}
              className={inputClass}
            >
              <option value="phone">Phone</option>
              <option value="technical">Technical</option>
              <option value="panel">Panel</option>
              <option value="final">Final</option>
            </select>
            <input
              type="date"
              aria-label="Interview date"
              value={newInterview.scheduled_date}
              onChange={(e) => setNewInterview((c) => ({ ...c, scheduled_date: e.target.value }))}
              className={inputClass}
            />
            <input
              placeholder="Interviewer"
              aria-label="Interviewer name"
              value={newInterview.interviewer}
              onChange={(e) => setNewInterview((c) => ({ ...c, interviewer: e.target.value }))}
              className={inputClass}
            />
            <button type="submit" disabled={interviewBusy} className={buttonPrimary}>
              {interviewBusy ? "Saving…" : "Add interview"}
            </button>
          </form>
        ) : null}
        {interviews.length > 0 ? (
          <ul className="mt-3 divide-y divide-slate-100 text-xs">
            {interviews.map((it) => {
              const linkedApp = applications.find((a) => a.id === it.application_id || a.job_id === it.job_id);
              const jobLabel = linkedApp?.job_title || (it.job_id ? `Job #${it.job_id}` : "Interview");
              return (
              <li key={it.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <strong className="uppercase">{it.stage}</strong>
                  {" · "}{jobLabel}{linkedApp?.job_company ? ` (${linkedApp.job_company})` : ""}
                  {it.scheduled_date ? ` · ${it.scheduled_date}` : ""}
                  {it.interviewer ? ` · ${it.interviewer}` : ""}
                </span>
                <div className="flex items-center gap-2">
                  <select
                    aria-label={`Interview ${it.id} status`}
                    value={it.status}
                    onChange={(e) => void updateInterviewStatus(it.id, e.target.value)}
                    className="rounded border border-slate-300 bg-white px-2 py-1"
                  >
                    <option value="upcoming">upcoming</option>
                    <option value="completed">completed</option>
                    <option value="passed">passed</option>
                    <option value="failed">failed</option>
                    <option value="declined">declined</option>
                  </select>
                  <button
                    type="button"
                    onClick={() => void removeInterview(it.id)}
                    className="text-rose-600 hover:underline"
                  >
                    Remove
                  </button>
                </div>
              </li>
              );
            })}
          </ul>
        ) : (
          <p className="mt-2 text-xs text-slate-500">No interview stages recorded yet.</p>
        )}
      </Card>

      {loading ? (
        <Loading label="Loading applications…" />
      ) : filtered.length === 0 ? (
        <Card>
          <EmptyState
            title="No application records"
            description="Open Find jobs, review a real listing and choose Track to create a record. You can update its status here as the process moves."
          />
        </Card>
      ) : (
        <div className="space-y-3">
          {filtered.map((application) => (
            <Card key={application.id} className="p-4">
              <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <FileText className="h-4 w-4 text-slate-400" aria-hidden="true" />
                    <h2 className="font-medium text-slate-900">
                      {application.job_title || `Job #${application.job_id}`}
                    </h2>
                    <Badge
                      tone={
                        application.status === "Offer"
                          ? "green"
                          : application.status === "Rejected"
                            ? "red"
                            : application.status === "Applied"
                              ? "indigo"
                              : "slate"
                      }
                    >
                      {application.status}
                    </Badge>
                    {application.reviewed ? <Badge tone="green">reviewed</Badge> : null}
                  </div>
                  <p className="mt-1 text-sm text-slate-500">
                    {application.job_company || "Company not recorded"} · Created{" "}
                    {application.created_at.slice(0, 10)}
                    {application.submission_date
                      ? ` · Submitted ${application.submission_date}`
                      : ""}
                  </p>
                  {application.application_url ? (
                    <a
                      href={application.application_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="mt-1 inline-block text-xs font-medium text-indigo-700 hover:underline"
                    >
                      Open original job page
                    </a>
                  ) : null}
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <label className="sr-only" htmlFor={`status-${application.id}`}>
                    Update status
                  </label>
                  <select
                    id={`status-${application.id}`}
                    value={application.status}
                    onChange={(event) =>
                      void update(application, { status: event.target.value })
                    }
                    disabled={busyId === application.id}
                    className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm"
                  >
                    {STATUSES.map((status) => (
                      <option key={status}>{status}</option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() =>
                      void update(application, {
                        notes: notes[application.id] || "",
                        reminder_at: remDates[application.id] ? `${remDates[application.id]}T09:00:00Z` : null,
                      } as Partial<Application>)
                    }
                    disabled={busyId === application.id}
                    className={buttonSecondary}
                  >
                    <Save className="h-4 w-4" aria-hidden="true" />
                    Save notes
                  </button>
                  {!application.reviewed ? (
                    <button
                      type="button"
                      onClick={() => void update(application, { reviewed: true })}
                      disabled={busyId === application.id}
                      className={buttonSecondary}
                    >
                      Mark reviewed
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => void loadEvents(application.id)}
                    className={buttonSecondary}
                  >
                    {eventsMap[application.id] ? "Hide history" : "History"}
                  </button>
                </div>
              </div>

              {eventsMap[application.id] ? (
                <ul className="mt-3 space-y-1 rounded-lg border border-slate-200 bg-slate-50 p-2 text-xs text-slate-600">
                  {eventsMap[application.id].length === 0 ? (
                    <li>No recorded events yet.</li>
                  ) : (
                    eventsMap[application.id].map((ev) => (
                      <li key={ev.id}>
                        <span className="font-medium text-slate-800">{ev.event_type}</span> ·{" "}
                        {ev.created_at.slice(0, 10)}
                        {ev.payload ? ` — ${ev.payload}` : ""}
                      </li>
                    ))
                  )}
                </ul>
              ) : null}

              <div className="mt-3 grid gap-2 sm:grid-cols-[1fr_auto]">
                <label className="block">
                  <span className="sr-only">Notes</span>
                  <textarea
                    rows={2}
                    value={notes[application.id] || ""}
                    onChange={(event) =>
                      setNotes((current) => ({
                        ...current,
                        [application.id]: event.target.value,
                      }))
                    }
                    className={inputClass}
                    placeholder="Interview notes, contacts, next action…"
                  />
                </label>
                <label className="block">
                  <span className="block text-[11px] font-medium text-slate-500">Follow-up reminder</span>
                  <input
                    type="date"
                    aria-label={`Follow-up reminder ${application.id}`}
                    value={remDates[application.id] || ""}
                    onChange={(e) =>
                      setRemDates((c) => ({ ...c, [application.id]: e.target.value }))
                    }
                    className={`${inputClass} mt-1 w-auto`}
                  />
                </label>
              </div>

              <div className="mt-3 flex flex-col gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-start gap-2">
                  <input
                    id={`confirm-${application.id}`}
                    type="checkbox"
                    checked={Boolean(confirming[application.id])}
                    onChange={(event) =>
                      setConfirming((current) => ({
                        ...current,
                        [application.id]: event.target.checked,
                      }))
                    }
                    className="mt-1 h-4 w-4 rounded border-amber-300"
                  />
                  <label htmlFor={`confirm-${application.id}`} className="text-xs text-amber-900">
                    I reviewed the real form and confirm this submission happened outside
                    JobPilot. This only records it.
                  </label>
                </div>
                <button
                  type="button"
                  onClick={() => void submit(application)}
                  disabled={
                    busyId === application.id ||
                    (application.status === "Applied" && Boolean(application.submission_date)) ||
                    !application.reviewed ||
                    !confirming[application.id]
                  }
                  className={buttonPrimary}
                >
                  {busyId === application.id ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : null}
                  Record submission
                </button>
              </div>
              {!application.reviewed ? (
                <p className="mt-2 text-xs text-slate-500">
                  Click Mark reviewed and tick the confirmation box above before recording a
                  submission.
                </p>
              ) : !confirming[application.id] &&
                !(application.status === "Applied" && Boolean(application.submission_date)) ? (
                <p className="mt-2 text-xs text-slate-500">
                  Tick the confirmation box above to enable Record submission.
                </p>
              ) : null}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

export default function ApplicationsPage() {
  return (
    <AppShell>
      <ApplicationsContent />
    </AppShell>
  );
}
