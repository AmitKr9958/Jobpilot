"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, ExternalLink, ListPlus, Loader2, Play, RefreshCw } from "lucide-react";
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

interface ParsedRow {
  url: string;
  portal_type: string;
  company?: string | null;
}

interface ParseResult {
  total: number;
  by_portal: Record<string, number>;
  items: ParsedRow[];
}

interface QueueResult {
  parsed: number;
  created: number;
  updated: number;
  skipped: number;
  errors: { row?: string; error?: string }[];
  by_portal: Record<string, number>;
}

interface QueueItem {
  id: number;
  url: string;
  company?: string | null;
  title?: string | null;
  portal_type: string;
  status: string;
}

interface OpenResult {
  status?: string;
  page?: { title?: string; captcha_detected?: boolean; login_required?: boolean };
}

const STATUS_TONE: Record<string, "green" | "amber" | "red" | "slate"> = {
  ready: "green",
  prepared: "green",
  paused_human: "amber",
  blocked_human: "amber",
  awaiting_input: "amber",
  manual_followup: "amber",
  submitted: "slate",
  verified: "green",
};

export default function QueuePage() {
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<ParseResult | null>(null);
  const [queued, setQueued] = useState<QueueResult | null>(null);
  const [items, setItems] = useState<QueueItem[]>([]);
  const [busy, setBusy] = useState<"parse" | "queue" | "open" | "refresh" | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    setBusy("refresh");
    try {
      const data = await api<{ items: QueueItem[] }>("/api/v1/agent/assisted/queue?limit=200");
      setItems(data.items ?? []);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not read the queue");
    } finally {
      setBusy(null);
    }
  }, []);

  useEffect(() => {
    // Defer the first load to the next tick: loading sets state, and React's lint
    // rule forbids a synchronous setState during the effect body.
    const timer = window.setTimeout(() => {
      void loadQueue();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadQueue]);

  const summary = useMemo(() => Object.entries(preview?.by_portal ?? {}), [preview]);

  const onParse = async () => {
    if (!text.trim()) return;
    setBusy("parse");
    setError(null);
    setQueued(null);
    try {
      setPreview(
        await api<ParseResult>("/api/v1/links/parse", {
          method: "POST",
          body: JSON.stringify({ text }),
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not parse those links");
    } finally {
      setBusy(null);
    }
  };

  const onQueue = async () => {
    if (!text.trim()) return;
    setBusy("queue");
    setError(null);
    try {
      const result = await api<QueueResult>("/api/v1/links/queue", {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      setQueued(result);
      setMessage(`Queued: ${result.created} new, ${result.updated} already present.`);
      await loadQueue();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not queue those links");
    } finally {
      setBusy(null);
    }
  };

  const onOpen = async (item: QueueItem) => {
    setBusy("open");
    setError(null);
    try {
      const result = await api<OpenResult>(`/api/v1/agent/assisted/items/${item.id}/open`, { method: "POST" });
      const page = result.page ?? {};
      const flags = [
        page.captcha_detected ? "CAPTCHA wall" : null,
        page.login_required ? "login required" : null,
      ].filter(Boolean);
      setMessage(
        `Opened “${page.title || item.url}” — ${flags.length ? flags.join(", ") : "no anti-bot wall"}. Nothing was filled or submitted.`,
      );
      await loadQueue();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not open that application");
    } finally {
      setBusy(null);
    }
  };

  return (
    <AppShell>
      <PageHeader
        title="Bulk apply queue"
        description="Paste job links once. They are classified, deduplicated and queued for the human-assisted workflow — open, review, then submit yourself."
        actions={
          <button type="button" className={buttonSecondary} onClick={() => void loadQueue()} disabled={busy !== null}>
            {busy === "refresh" ? <Loader2 className="mr-1 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-1 h-4 w-4" />}
            Refresh queue
          </button>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}
      {message ? (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {message}
        </div>
      ) : null}

      <Card className="p-5">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <ListPlus className="h-4 w-4" /> Paste links
        </div>
        <p className="mt-1 text-xs text-slate-500">
          One URL per line. Tracking parameters are stripped and duplicates collapse, so reposting a list is safe.
        </p>
        <textarea
          className={`${inputClass} mt-3 min-h-[140px] font-mono text-xs`}
          placeholder={"https://boards.greenhouse.io/acme/jobs/123\nhttps://jobs.lever.co/acme/abc-def"}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" className={buttonSecondary} onClick={() => void onParse()} disabled={busy !== null || !text.trim()}>
            {busy === "parse" ? <Loader2 className="mr-1 h-4 w-4 animate-spin" /> : null}
            Preview {preview ? `(${preview.total})` : ""}
          </button>
          <button type="button" className={buttonPrimary} onClick={() => void onQueue()} disabled={busy !== null || !text.trim()}>
            {busy === "queue" ? <Loader2 className="mr-1 h-4 w-4 animate-spin" /> : null}
            Queue them
          </button>
        </div>

        {preview ? (
          <div className="mt-4 rounded-lg border border-slate-200 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold">{preview.total} unique link(s)</span>
              {summary.map(([portal, count]) => (
                <Badge key={portal} tone="slate">
                  {portal}: {count}
                </Badge>
              ))}
            </div>
            <ul className="mt-2 space-y-1 text-xs text-slate-600">
              {preview.items.slice(0, 8).map((row) => (
                <li key={row.url} className="flex items-center justify-between gap-2">
                  <span className="truncate">{row.url}</span>
                  <span className="shrink-0 text-slate-400">{row.company || row.portal_type}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {queued ? (
          <div className="mt-3 rounded-lg border border-slate-200 p-3 text-xs text-slate-600">
            {queued.created} created · {queued.updated} already present · {queued.skipped} skipped
            {queued.errors.length ? ` · ${queued.errors.length} error(s)` : ""}
            {queued.errors.length ? (
              <div className="mt-1 flex items-start gap-1 text-amber-700">
                <AlertTriangle className="mt-0.5 h-3 w-3" />
                <span>{queued.errors.map((e) => e.error).filter(Boolean).slice(0, 3).join("; ")}</span>
              </div>
            ) : null}
          </div>
        ) : null}
      </Card>

      <Card className="mt-4 p-5">
        <h2 className="text-sm font-semibold">Queue ({items.length})</h2>
        {busy === "refresh" && items.length === 0 ? (
          <Loading label="Reading the queue…" />
        ) : items.length === 0 ? (
          <EmptyState title="Nothing queued yet" description="Paste links above to start the queue." />
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-2 pr-3 font-medium">Role</th>
                  <th className="py-2 pr-3 font-medium">Company</th>
                  <th className="py-2 pr-3 font-medium">Portal</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 font-medium">Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id} className="border-t border-slate-100">
                    <td className="max-w-[240px] truncate py-2 pr-3">
                      <a className="hover:underline" href={item.url} target="_blank" rel="noreferrer">
                        {item.title || item.url}
                      </a>
                    </td>
                    <td className="py-2 pr-3">{item.company || "—"}</td>
                    <td className="py-2 pr-3">{item.portal_type}</td>
                    <td className="py-2 pr-3">
                      <Badge tone={STATUS_TONE[item.status] ?? "slate"}>{item.status}</Badge>
                    </td>
                    <td className="py-2">
                      <div className="flex gap-1">
                        <button
                          type="button"
                          className={buttonSecondary}
                          onClick={() => void onOpen(item)}
                          disabled={busy !== null}
                        >
                          {busy === "open" ? <Loader2 className="mr-1 h-3 w-3 animate-spin" /> : <Play className="mr-1 h-3 w-3" />}
                          Open
                        </button>
                        <a className={buttonSecondary} href={item.url} target="_blank" rel="noreferrer">
                          <ExternalLink className="mr-1 h-3 w-3" />
                          Posting
                        </a>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </AppShell>
  );
}
