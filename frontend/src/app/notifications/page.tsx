"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bell,
  BellOff,
  CheckCheck,
  Loader2,
  Mail,
  RefreshCw,
  Smartphone,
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

/** Mirrors backend/app/schemas/others.py :: NotificationRead. */
interface NotificationRow {
  id: number;
  user_id: number;
  channel: string;
  title: string;
  body?: string | null;
  severity: string;
  is_read: boolean;
  is_dismissed: boolean;
  created_at: string;
  updated_at: string;
}

/** Mirrors backend/app/schemas/others.py :: NotificationPreferenceRead. */
interface NotificationPreference {
  id: number;
  user_id: number;
  channel: string;
  is_enabled: boolean;
  frequency: string;
  created_at: string;
  updated_at: string;
}

/** The backend validates exactly these two channels. */
const CHANNELS = [
  { id: "in_app", label: "In-app notifications", icon: Smartphone },
  { id: "email", label: "Email notifications", icon: Mail },
] as const;

const FREQUENCY_OPTIONS = ["immediate", "daily", "weekly"];

function severityTone(severity: string): "red" | "amber" | "indigo" | "slate" | "green" {
  switch (severity?.toLowerCase()) {
    case "error":
    case "critical":
    case "danger":
      return "red";
    case "warning":
    case "warn":
      return "amber";
    case "success":
      return "green";
    case "info":
      return "indigo";
    default:
      return "slate";
  }
}

function NotificationsContent() {
  const [items, setItems] = useState<NotificationRow[]>([]);
  const [preferences, setPreferences] = useState<Record<string, NotificationPreference>>({});
  const [loading, setLoading] = useState(true);
  const [busyIds, setBusyIds] = useState<number[]>([]);
  const [markingAll, setMarkingAll] = useState(false);
  const [savingChannel, setSavingChannel] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [prefsError, setPrefsError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    const [listResult, prefResult] = await Promise.allSettled([
      // Returns a bare JSON array, not a paginated envelope.
      api<NotificationRow[]>("/api/v1/notifications"),
      api<NotificationPreference[]>("/api/v1/notifications/pref"),
    ]);

    if (listResult.status === "fulfilled") {
      setItems(Array.isArray(listResult.value) ? listResult.value : []);
    } else {
      setItems([]);
      setError(
        listResult.reason instanceof ApiError
          ? listResult.reason.detail
          : "Notifications could not be loaded.",
      );
    }

    if (prefResult.status === "fulfilled") {
      const map: Record<string, NotificationPreference> = {};
      for (const pref of prefResult.value || []) map[pref.channel] = pref;
      setPreferences(map);
      setPrefsError("");
    } else {
      setPreferences({});
      setPrefsError(
        prefResult.reason instanceof ApiError
          ? prefResult.reason.detail
          : "Stored notification preferences could not be loaded.",
      );
    }

    setLoading(false);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const unreadCount = useMemo(() => items.filter((item) => !item.is_read).length, [items]);

  async function markRead(row: NotificationRow) {
    if (row.is_read) return;
    setBusyIds((ids) => [...ids, row.id]);
    setError("");
    try {
      const updated = await api<NotificationRow>(`/api/v1/notifications/${row.id}/read`, {
        method: "POST",
      });
      setItems((rows) => rows.map((item) => (item.id === row.id ? updated : item)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Notification could not be marked read.");
    } finally {
      setBusyIds((ids) => ids.filter((id) => id !== row.id));
    }
  }

  async function markAllRead() {
    setMarkingAll(true);
    setError("");
    setNotice("");
    try {
      const result = await api<{ marked_read: number }>("/api/v1/notifications/read-all", {
        method: "POST",
      });
      setItems((rows) => rows.map((row) => ({ ...row, is_read: true })));
      setNotice(
        result?.marked_read
          ? `${result.marked_read} notification${result.marked_read === 1 ? "" : "s"} marked read.`
          : "Everything was already read.",
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Notifications could not be marked read.");
    } finally {
      setMarkingAll(false);
    }
  }

  async function savePreference(channel: string, patch: { is_enabled?: boolean; frequency?: string }) {
    const current = preferences[channel];
    const enabled = patch.is_enabled !== undefined ? patch.is_enabled : (current?.is_enabled ?? true);
    const frequency = patch.frequency !== undefined ? patch.frequency : (current?.frequency || "immediate");
    setSavingChannel(channel);
    setError("");
    setNotice("");
    try {
      const updated = await api<NotificationPreference>(`/api/v1/notifications/pref/${channel}`, {
        method: "PUT",
        body: JSON.stringify({ is_enabled: enabled, frequency }),
      });
      setPreferences((map) => ({ ...map, [channel]: updated }));
      setNotice(`${channel === "email" ? "Email" : "In-app"} notification preferences saved.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Notification preference could not be saved.");
    } finally {
      setSavingChannel(null);
    }
  }

  return (
    <>
      <PageHeader
        title="Notifications"
        description="Alerts about matches, applications and interviews. Marking a notification read does not change any application."
        actions={
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => void load()} className={buttonSecondary} disabled={loading}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => void markAllRead()}
              disabled={markingAll || loading || unreadCount === 0}
              className={buttonPrimary}
            >
              {markingAll ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <CheckCheck className="h-4 w-4" aria-hidden="true" />
              )}
              {markingAll ? "Marking…" : "Mark all read"}
            </button>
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
        <Loading label="Loading notifications…" />
      ) : (
        <div className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-[1.6fr_1fr]">
            <Card>
              <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
                <div className="flex items-center gap-2">
                  <Bell className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                  <h2 className="font-semibold">Inbox</h2>
                  {unreadCount > 0 ? <Badge tone="indigo">{unreadCount} unread</Badge> : <Badge tone="slate">all read</Badge>}
                </div>
              </div>
              {items.length === 0 ? (
                <EmptyState
                  title="No notifications"
                  description="When a saved job matches, an application status changes, or an interview is scheduled, the alert appears here."
                />
              ) : (
                <ul className="divide-y divide-slate-100">
                  {items.map((row) => (
                    <li key={row.id} className={`px-4 py-3 ${row.is_read ? "" : "bg-indigo-50/40"}`}>
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <p className={`truncate text-sm ${row.is_read ? "text-slate-700" : "font-semibold text-slate-900"}`}>
                              {row.title}
                            </p>
                            {!row.is_read ? <Badge tone="indigo">new</Badge> : null}
                            <Badge tone={severityTone(row.severity)}>{row.severity}</Badge>
                            <Badge>{row.channel}</Badge>
                          </div>
                          {row.body ? (
                            <p className="mt-1 whitespace-pre-line text-sm text-slate-600">{row.body}</p>
                          ) : null}
                          <p className="mt-1 text-xs text-slate-400">
                            {(row.created_at || "").replace("T", " ").slice(0, 16) || "Unknown time"}
                          </p>
                        </div>
                        {!row.is_read ? (
                          <button
                            type="button"
                            onClick={() => void markRead(row)}
                            disabled={busyIds.includes(row.id)}
                            className={buttonSecondary}
                            aria-label={`Mark “${row.title}” as read`}
                          >
                            {busyIds.includes(row.id) ? (
                              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                            ) : (
                              <CheckCheck className="h-4 w-4" aria-hidden="true" />
                            )}
                            Mark read
                          </button>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="p-4">
              <div className="flex items-center gap-2">
                <BellOff className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Notification preferences</h2>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Per-channel delivery. Changes are saved immediately to the backend.
              </p>
              {prefsError ? (
                <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900" role="status">
                  Your saved notification preferences could not be loaded ({prefsError}). The toggles below show defaults,
                  not stored values — changing one will create/update that preference.
                </p>
              ) : null}
              <div className="mt-3 space-y-4">
                {CHANNELS.map((channel) => {
                  const pref = preferences[channel.id];
                  const enabled = pref?.is_enabled ?? true;
                  const frequency = pref?.frequency || "immediate";
                  const options = FREQUENCY_OPTIONS.includes(frequency)
                    ? FREQUENCY_OPTIONS
                    : [frequency, ...FREQUENCY_OPTIONS];
                  const Icon = channel.icon;
                  return (
                    <div key={channel.id} className="rounded-lg border border-slate-200 p-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-2 text-sm font-medium text-slate-800">
                          <Icon className="h-4 w-4 text-slate-500" aria-hidden="true" />
                          {channel.label}
                        </span>
                        <button
                          type="button"
                          onClick={() => void savePreference(channel.id, { is_enabled: !enabled })}
                          disabled={savingChannel === channel.id}
                          aria-pressed={enabled}
                          aria-label={`${enabled ? "Disable" : "Enable"} ${channel.label.toLowerCase()}`}
                          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium transition disabled:opacity-50 ${
                            enabled
                              ? "bg-emerald-100 text-emerald-800 hover:bg-emerald-200"
                              : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                          }`}
                        >
                          {savingChannel === channel.id ? (
                            <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                          ) : null}
                          {enabled ? "On" : "Off"}
                        </button>
                      </div>
                      <label className="mt-2 block">
                        <span className="text-xs font-medium text-slate-600">Frequency</span>
                        <select
                          value={frequency}
                          onChange={(event) => void savePreference(channel.id, { frequency: event.target.value })}
                          disabled={savingChannel === channel.id || !enabled}
                          className={`${inputClass} mt-1 w-full`}
                        >
                          {options.map((option) => (
                            <option key={option} value={option}>{option}</option>
                          ))}
                        </select>
                      </label>
                      {!pref ? (
                        <p className="mt-1 text-[11px] text-slate-400">
                          No stored preference yet — saving creates one.
                        </p>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

export default function NotificationsPage() {
  return (
    <AppShell>
      <NotificationsContent />
    </AppShell>
  );
}
