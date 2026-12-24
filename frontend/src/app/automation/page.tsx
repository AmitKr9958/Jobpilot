"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Bell,
  BellOff,
  CheckCheck,
  Clock,
  Loader2,
  Play,
  Plus,
  RefreshCw,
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

interface ScheduledJob {
  id: number;
  job_type: string;
  cron_expression: string;
  timezone: string;
  status?: string;
  is_active: boolean;
  last_run_at?: string | null;
  next_run_at?: string | null;
  created_at: string;
}

interface ScheduledJobRun {
  id: number;
  scheduled_job_id: number;
  status: string;
  started_at: string;
  completed_at?: string | null;
  affected_count: number;
  error_message?: string | null;
}

interface NotificationItem {
  id: number;
  channel: string;
  title: string;
  body?: string | null;
  severity: string;
  is_read: boolean;
  created_at: string;
}

interface SavedSearch {
  id: number;
  name: string;
  query: string;
  filters_json?: string | null;
  created_at: string;
}

const JOB_TYPES = [
  { id: "send_job_alerts", label: "Job alert digest (daily/weekly in-app digest)" },
  { id: "refresh_saved_jobs", label: "Saved jobs status refresh (open/closed check)" },
  { id: "score_boost", label: "Recompute match scores for recent jobs" },
  { id: "cleanup_expired", label: "Clean up expired jobs and old data (admin only)" },
];

const CRON_PRESETS = [
  { label: "Every day at 09:00", cron: "0 9 * * *" },
  { label: "Every 6 hours", cron: "0 */6 * * *" },
  { label: "Weekdays at 08:30", cron: "30 8 * * 1-5" },
  { label: "Weekly on Monday at 09:00", cron: "0 9 * * 1" },
];

function AutomationContent() {
  const [schedules, setSchedules] = useState<ScheduledJob[]>([]);
  const [runsMap, setRunsMap] = useState<Record<number, ScheduledJobRun[]>>({});
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [savedSearches, setSavedSearches] = useState<SavedSearch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [jobType, setJobType] = useState("send_job_alerts");
  const [cronExpression, setCronExpression] = useState("0 9 * * *");
  const [timezone, setTimezone] = useState("UTC");
  const [creating, setCreating] = useState(false);

  const [notifChannel, setNotifChannel] = useState("in_app");
  const [notifEnabled, setNotifEnabled] = useState(true);
  const [notifFrequency, setNotifFrequency] = useState("daily");
  const [savingPref, setSavingPref] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    const [schedRes, notifRes, searchRes, prefRes] = await Promise.allSettled([
      api<ScheduledJob[]>("/api/v1/automation/scheduled-jobs?active_only=false"),
      api<NotificationItem[]>("/api/v1/notifications"),
      api<SavedSearch[]>("/api/v1/search-history/saved"),
      api<{ channel: string; is_enabled: boolean; frequency: string }[]>("/api/v1/notifications/pref"),
    ]);
    if (schedRes.status === "fulfilled") setSchedules(schedRes.value);
    if (notifRes.status === "fulfilled") setNotifications(notifRes.value);
    if (searchRes.status === "fulfilled") setSavedSearches(searchRes.value);
    if (prefRes.status === "fulfilled" && Array.isArray(prefRes.value) && prefRes.value.length > 0) {
      const current = prefRes.value.find((p) => p.channel === notifChannel) || prefRes.value[0];
      if (current) {
        setNotifChannel(current.channel);
        setNotifEnabled(current.is_enabled);
        setNotifFrequency(current.frequency);
      }
    }

    const rejected = [schedRes, notifRes].find((r) => r.status === "rejected");
    if (rejected && rejected.status === "rejected") {
      setError(
        rejected.reason instanceof ApiError
          ? rejected.reason.detail
          : "Could not load automation and notifications.",
      );
    }
    setLoading(false);
  }, [notifChannel]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function createSchedule(event: React.FormEvent) {
    event.preventDefault();
    setCreating(true);
    setError("");
    setNotice("");
    try {
      await api<ScheduledJob>("/api/v1/automation/scheduled-jobs", {
        method: "POST",
        body: JSON.stringify({
          job_type: jobType,
          cron_expression: cronExpression.trim(),
          timezone: timezone.trim() || "UTC",
        }),
      });
      setNotice("Scheduled job created cleanly.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create schedule.");
    } finally {
      setCreating(false);
    }
  }

  async function toggleSchedule(jobId: number) {
    setError("");
    try {
      const updated = await api<ScheduledJob>(
        `/api/v1/automation/scheduled-jobs/${jobId}/toggle`,
        { method: "POST" },
      );
      setSchedules((prev) => prev.map((s) => (s.id === jobId ? updated : s)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not toggle schedule.");
    }
  }

  async function loadRuns(jobId: number) {
    if (runsMap[jobId]) {
      setRunsMap((prev) => {
        const copy = { ...prev };
        delete copy[jobId];
        return copy;
      });
      return;
    }
    try {
      const runs = await api<ScheduledJobRun[]>(
        `/api/v1/automation/scheduled-jobs/${jobId}/runs`,
      );
      setRunsMap((prev) => ({ ...prev, [jobId]: runs }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load run history.");
    }
  }

  async function markRead(notifId: number) {
    try {
      const updated = await api<NotificationItem>(
        `/api/v1/notifications/${notifId}/read`,
        { method: "POST" },
      );
      setNotifications((prev) => prev.map((n) => (n.id === notifId ? updated : n)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not mark notification read.");
    }
  }

  async function markAllRead() {
    try {
      await api<{ marked_read: number }>("/api/v1/notifications/read-all", {
        method: "POST",
      });
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not mark all notifications read.");
    }
  }

  async function saveNotificationPref(event: React.FormEvent) {
    event.preventDefault();
    setSavingPref(true);
    setError("");
    setNotice("");
    try {
      await api(`/api/v1/notifications/pref/${encodeURIComponent(notifChannel)}`, {
        method: "PUT",
        body: JSON.stringify({
          is_enabled: notifEnabled,
          frequency: notifFrequency,
        }),
      });
      setNotice(`Saved notification preferences for ${notifChannel}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save notification preferences.");
    } finally {
      setSavingPref(false);
    }
  }

  async function deleteSavedSearch(id: number) {
    try {
      await api(`/api/v1/search-history/saved/${id}`, { method: "DELETE" });
      setSavedSearches((prev) => prev.filter((s) => s.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not delete saved search.");
    }
  }

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <>
      <PageHeader
        title="Automation & alerts"
        description="Configure APScheduler background digests, saved-job refreshes, and review your in-app notifications."
        actions={
          <button type="button" onClick={() => void load()} className={buttonSecondary}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </button>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <div
          className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800"
          role="status"
        >
          {notice}
        </div>
      ) : null}

      {loading ? (
        <Loading label="Loading automation and alerts…" />
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1.2fr_1fr]">
          <div className="space-y-6">
            <Card className="p-5">
              <div className="flex items-center gap-2">
                <Clock className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Create scheduled automation</h2>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Schedules never auto-submit applications. They keep digests and match scores current.
              </p>

              <form onSubmit={createSchedule} className="mt-4 space-y-3">
                <label className="block">
                  <span className="text-xs font-medium text-slate-600">Task type</span>
                  <select
                    value={jobType}
                    onChange={(event) => setJobType(event.target.value)}
                    className={`${inputClass} mt-1`}
                  >
                    {JOB_TYPES.map((t) => (
                      <option key={t.id} value={t.id}>{t.label}</option>
                    ))}
                  </select>
                </label>

                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Cron expression (5-field)</span>
                    <input
                      type="text"
                      required
                      value={cronExpression}
                      onChange={(event) => setCronExpression(event.target.value)}
                      className={`${inputClass} mt-1 font-mono text-xs`}
                    />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Timezone (IANA)</span>
                    <input
                      type="text"
                      required
                      value={timezone}
                      onChange={(event) => setTimezone(event.target.value)}
                      className={`${inputClass} mt-1`}
                      placeholder="Asia/Kolkata or UTC"
                    />
                  </label>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {CRON_PRESETS.map((preset) => (
                    <button
                      key={preset.cron}
                      type="button"
                      onClick={() => setCronExpression(preset.cron)}
                      className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-xs text-slate-600 hover:bg-slate-100"
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>

                <button type="submit" disabled={creating} className={buttonPrimary}>
                  {creating ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Plus className="h-4 w-4" aria-hidden="true" />}
                  {creating ? "Creating…" : "Add schedule"}
                </button>
              </form>
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Configured schedules ({schedules.length})</h2>
              {schedules.length === 0 ? (
                <EmptyState
                  title="No schedules yet"
                  description="Add a daily job digest or saved-job status refresh schedule above."
                />
              ) : (
                <ul className="mt-3 divide-y divide-slate-100">
                  {schedules.map((sched) => (
                    <li key={sched.id} className="py-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-medium text-slate-900">{sched.job_type}</span>
                            <Badge tone={sched.is_active ? "green" : "slate"}>
                              {sched.is_active ? "active" : "paused"}
                            </Badge>
                            {sched.status ? <Badge tone="indigo">{sched.status}</Badge> : null}
                          </div>
                          <p className="mt-1 font-mono text-xs text-slate-500">
                            {sched.cron_expression} ({sched.timezone})
                            {sched.next_run_at ? ` · next ${sched.next_run_at.slice(0, 16).replace("T", " ")}` : ""}
                          </p>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => void toggleSchedule(sched.id)}
                            className={buttonSecondary}
                          >
                            <Play className="h-3.5 w-3.5" aria-hidden="true" />
                            {sched.is_active ? "Pause" : "Resume"}
                          </button>
                          <button
                            type="button"
                            onClick={() => void loadRuns(sched.id)}
                            className={buttonSecondary}
                          >
                            {runsMap[sched.id] ? "Hide runs" : "Runs"}
                          </button>
                        </div>
                      </div>

                      {runsMap[sched.id] ? (
                        <ul className="mt-2 space-y-1 rounded-lg border border-slate-200 bg-slate-50 p-2 text-xs text-slate-600">
                          {runsMap[sched.id].length === 0 ? (
                            <li>No execution history recorded yet.</li>
                          ) : (
                            runsMap[sched.id].map((run) => (
                              <li key={run.id} className="flex flex-wrap justify-between gap-2">
                                <span>
                                  <strong>{run.status}</strong> · {run.started_at.slice(0, 19).replace("T", " ")}
                                  {run.error_message ? ` — ${run.error_message}` : ""}
                                </span>
                                <span>{run.affected_count} processed</span>
                              </li>
                            ))
                          )}
                        </ul>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          <div className="space-y-6">
            <Card className="p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Bell className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                  <h2 className="font-semibold">
                    Notifications {unreadCount > 0 ? `(${unreadCount} unread)` : ""}
                  </h2>
                </div>
                {unreadCount > 0 ? (
                  <button type="button" onClick={() => void markAllRead()} className={buttonSecondary}>
                    <CheckCheck className="h-4 w-4" aria-hidden="true" />
                    Mark all read
                  </button>
                ) : null}
              </div>

              {notifications.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">
                  No notifications yet. Scheduled digests and match alerts appear here.
                </p>
              ) : (
                <ul className="mt-3 space-y-2">
                  {notifications.map((notif) => (
                    <li
                      key={notif.id}
                      className={`rounded-lg border p-3 text-sm ${
                        notif.is_read
                          ? "border-slate-200 bg-white text-slate-600"
                          : "border-indigo-200 bg-indigo-50/50 text-slate-900"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="font-medium">{notif.title}</p>
                          {notif.body ? <p className="mt-0.5 text-xs">{notif.body}</p> : null}
                          <p className="mt-1 text-[11px] text-slate-400">
                            {notif.channel} · {notif.created_at.slice(0, 10)}
                          </p>
                        </div>
                        {!notif.is_read ? (
                          <button
                            type="button"
                            onClick={() => void markRead(notif.id)}
                            className="shrink-0 text-xs font-medium text-indigo-700 hover:underline"
                          >
                            Mark read
                          </button>
                        ) : (
                          <BellOff className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}

              <form onSubmit={saveNotificationPref} className="mt-5 border-t border-slate-200 pt-4 space-y-3">
                <h3 className="text-sm font-semibold text-slate-800">Notification delivery channel</h3>
                <div className="grid gap-2 sm:grid-cols-2">
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Channel</span>
                    <select
                      value={notifChannel}
                      onChange={(event) => setNotifChannel(event.target.value)}
                      className={`${inputClass} mt-1`}
                    >
                      <option value="in_app">In-app feed</option>
                      <option value="email">Email (when SMTP active)</option>
                    </select>
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Frequency</span>
                    <select
                      value={notifFrequency}
                      onChange={(event) => setNotifFrequency(event.target.value)}
                      className={`${inputClass} mt-1`}
                    >
                      <option value="immediate">Immediate</option>
                      <option value="daily">Daily digest</option>
                      <option value="weekly">Weekly digest</option>
                    </select>
                  </label>
                </div>
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={notifEnabled}
                    onChange={(event) => setNotifEnabled(event.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                  />
                  Enable alerts on this channel
                </label>
                <button type="submit" disabled={savingPref} className={buttonSecondary}>
                  {savingPref ? "Saving…" : "Save alert preferences"}
                </button>
              </form>
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Saved searches ({savedSearches.length})</h2>
              {savedSearches.length === 0 ? (
                <p className="mt-2 text-sm text-slate-500">
                  Save searches on Find jobs to track alerts cleanly here.
                </p>
              ) : (
                <ul className="mt-3 divide-y divide-slate-100 text-sm">
                  {savedSearches.map((s) => (
                    <li key={s.id} className="flex items-center justify-between gap-2 py-2">
                      <div className="min-w-0">
                        <p className="truncate font-medium text-slate-800">{s.name}</p>
                        <p className="truncate text-xs text-slate-500">Query: {s.query || "(all jobs)"}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => void deleteSavedSearch(s.id)}
                        className="text-xs text-red-600 hover:underline"
                      >
                        Remove
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

export default function AutomationPage() {
  return (
    <AppShell>
      <AutomationContent />
    </AppShell>
  );
}
