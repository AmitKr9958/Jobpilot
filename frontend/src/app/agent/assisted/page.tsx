"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ExternalLink,
  FileSearch,
  Loader2,
  PauseCircle,
  Play,
  RefreshCw,
  ShieldCheck,
  Table2,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/app-shell";
import {
  Badge,
  Card,
  EmptyState,
  ErrorBanner,
  Loading,
  PageHeader,
  buttonSecondary,
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface AssistedItem {
  id: number;
  external_id?: string | null;
  company?: string | null;
  title?: string | null;
  url: string;
  portal_type: string;
  match_score?: number | null;
  status: string;
  required_action?: string | null;
  blocked_reason_code?: string | null;
  verification_status: string;
  application_reference?: string | null;
  evidence_sha256?: string | null;
  manual_followup: boolean;
  missing_information: string[];
}

interface Counts {
  total: number;
  by_status: Record<string, number>;
  by_portal: Record<string, number>;
  attempted: number;
  submitted_unverified: number;
  verified: number;
  prepared: number;
  blocked_human: number;
  awaiting_input: number;
  manual_followup: number;
}

interface PreviewAnswer {
  question: string;
  required: boolean;
  answer?: string | null;
  source_fact?: string | null;
  status: string;
  blocked_reason?: string | null;
}

interface PreviewResult {
  item: AssistedItem;
  answers: PreviewAnswer[];
  prepared: number;
  total: number;
  missing: PreviewAnswer[];
  company_rule?: string | null;
}

const STATUS_TONE: Record<string, "green" | "amber" | "red" | "slate" | "indigo"> = {
  verified: "green",
  submitted: "indigo",
  prepared: "indigo",
  ready: "indigo",
  paused_human: "amber",
  blocked: "amber",
  awaiting_input: "amber",
  uncertain: "red",
  manual_followup: "slate",
  failed: "red",
  skipped: "slate",
};

const STATUSES = [
  "",
  "paused_human",
  "awaiting_input",
  "ready",
  "prepared",
  "submitted",
  "verified",
  "uncertain",
  "manual_followup",
];

const PORTALS = ["", "greenhouse", "smartrecruiters", "enterprise_login", "direct"];

function AssistedContent() {
  const [counts, setCounts] = useState<Counts | null>(null);
  const [items, setItems] = useState<AssistedItem[]>([]);
  const [status, setStatus] = useState("");
  const [portal, setPortal] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [preview, setPreview] = useState<PreviewResult | null>(null);

  const load = useCallback(async () => {
    setError("");
    const query = new URLSearchParams();
    if (status) query.set("status", status);
    if (portal) query.set("portal", portal);
    query.set("limit", "500");
    const [countsRes, queueRes] = await Promise.allSettled([
      api<Counts>("/api/v1/agent/assisted/counts"),
      api<{ items: AssistedItem[] }>(`/api/v1/agent/assisted/queue?${query.toString()}`),
    ]);
    if (countsRes.status === "fulfilled") setCounts(countsRes.value);
    else setError(countsRes.reason instanceof ApiError ? countsRes.reason.detail : "Could not load assisted counts.");
    setItems(queueRes.status === "fulfilled" ? queueRes.value.items || [] : []);
    setLoading(false);
  }, [status, portal]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function act(key: string, path: string, body?: unknown) {
    setBusy(key);
    setError("");
    setNotice("");
    try {
      const result = await api<Record<string, unknown>>(path, {
        method: "POST",
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const detail = typeof result.detail === "string" ? result.detail : JSON.stringify(result).slice(0, 300);
      setNotice(`${key.replace(/-/g, " ")}: ${detail}`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : `Could not ${key.replace(/-/g, " ")}.`);
    } finally {
      setBusy(null);
    }
  }

  const grouped = useMemo(() => counts?.by_status || {}, [counts]);

  if (loading) return <Loading label="Loading the human-assisted queueâ€¦" />;

  return (
    <>
      <PageHeader
        title="Human-assisted applications"
        description="Portal-blocked applications wait for you. Complete the CAPTCHA, DataDome check or login in Chrome, then Resume: the assistant re-checks the employer, job and form, previews only verified answers and submits only when every check passes."
      />

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <div role="status" className="mb-4 break-words rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          {notice}
        </div>
      ) : null}

      <div className="mb-3">
        <Link href="/agent" className="inline-flex items-center gap-1 text-sm font-medium text-indigo-700 hover:underline">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to the autonomous agent
        </Link>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
        {[
          ["total", "Total"],
          ["blocked_human", "Need you (CAPTCHA/login)"],
          ["prepared", "Prepared"],
          ["awaiting_input", "Awaiting info"],
          ["attempted", "Attempted"],
          ["submitted_unverified", "Submitted, unverified"],
          ["verified", "Independently verified"],
          ["manual_followup", "Follow-up / uncertain"],
        ].map(([key, label]) => (
          <Card key={key} className="p-3">
            <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</p>
            <p className="mt-1 text-xl font-semibold text-slate-900">{(counts as unknown as Record<string, number>)?.[key] ?? "â€”"}</p>
          </Card>
        ))}
      </div>

      <Card className="mt-4 p-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs font-medium text-slate-600">
            Status
            <select className={inputClass} value={status} onChange={(event) => setStatus(event.target.value)}>
              {STATUSES.map((value) => (
                <option key={value || "all"} value={value}>
                  {value || "All"}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-medium text-slate-600">
            Portal
            <select className={inputClass} value={portal} onChange={(event) => setPortal(event.target.value)}>
              {PORTALS.map((value) => (
                <option key={value || "all"} value={value}>
                  {value || "All"}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className={buttonSecondary} disabled={busy !== null} onClick={() => void load()}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
          </button>
          <span className="text-xs text-slate-500">
            {items.length} item(s) Â· {Object.entries(grouped).map(([key, value]) => `${key}: ${value}`).join(" Â· ")}
          </span>
        </div>
      </Card>

      <Card className="mt-4 p-4">
        {items.length === 0 ? (
          <EmptyState
            title="No applications in this view"
            description="Import your prepared/blocked queue from the API (POST /api/v1/agent/assisted/import) or seed the disposable fixtures for testing."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 pr-3 font-medium">Company / role</th>
                  <th className="py-1 pr-3 font-medium">Portal</th>
                  <th className="py-1 pr-3 font-medium">Match</th>
                  <th className="py-1 pr-3 font-medium">Status</th>
                  <th className="py-1 pr-3 font-medium">Required action</th>
                  <th className="py-1 pr-3 font-medium">Verification</th>
                  <th className="py-1 font-medium">Controls</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id} className="border-t border-slate-100 align-top">
                    <td className="py-2 pr-3">
                      <span className="block font-medium text-slate-800">{item.company || "â€”"}</span>
                      <span className="block max-w-[22rem] truncate text-slate-600" title={item.title || ""}>{item.title || item.url}</span>
                      {item.missing_information?.length ? (
                        <span className="mt-1 block max-w-[22rem] text-[11px] text-amber-700">{item.missing_information.join(" Â· ")}</span>
                      ) : null}
                    </td>
                    <td className="py-2 pr-3"><Badge tone="slate">{item.portal_type}</Badge></td>
                    <td className="py-2 pr-3">{item.match_score != null ? Math.round(item.match_score) : "â€”"}</td>
                    <td className="py-2 pr-3"><Badge tone={STATUS_TONE[item.status] || "slate"}>{item.status}</Badge></td>
                    <td className="py-2 pr-3 text-slate-600">{item.required_action || "â€”"}</td>
                    <td className="py-2 pr-3">
                      <Badge tone={item.verification_status === "verified" ? "green" : item.verification_status === "uncertain" ? "red" : "slate"}>
                        {item.verification_status}
                      </Badge>
                      {item.application_reference ? <span className="mt-1 block text-[11px] text-emerald-700">ref {item.application_reference}</span> : null}
                      {item.evidence_sha256 ? (
                        <span className="mt-1 block max-w-[14rem] truncate text-[10px] text-slate-500" title={item.evidence_sha256}>sha256 {item.evidence_sha256}</span>
                      ) : null}
                    </td>
                    <td className="py-2">
                      <div className="flex flex-wrap gap-x-3 gap-y-1">
                        <button type="button" disabled={busy !== null} className="inline-flex items-center gap-1 font-medium text-indigo-700 hover:underline" onClick={() => void act(`open-${item.id}`, `/api/v1/agent/assisted/items/${item.id}/open`)}>
                          <ExternalLink className="h-3 w-3" aria-hidden="true" /> Open in Chrome
                        </button>
                        <button type="button" disabled={busy !== null} className="inline-flex items-center gap-1 font-medium text-amber-700 hover:underline" onClick={() => void act(`pause-${item.id}`, `/api/v1/agent/assisted/items/${item.id}/pause`, { reason: "Paused from the dashboard" })}>
                          <PauseCircle className="h-3 w-3" aria-hidden="true" /> Pause
                        </button>
                        <button type="button" disabled={busy !== null} className="inline-flex items-center gap-1 font-medium text-indigo-700 hover:underline" onClick={() => void act(`resume-${item.id}`, `/api/v1/agent/assisted/items/${item.id}/resume`)}>
                          <Play className="h-3 w-3" aria-hidden="true" /> Resume
                        </button>
                        <button
                          type="button"
                          disabled={busy !== null}
                          className="inline-flex items-center gap-1 font-medium text-slate-700 hover:underline"
                          onClick={async () => {
                            setBusy(`preview-${item.id}`);
                            try {
                              const result = await api<PreviewResult>(`/api/v1/agent/assisted/items/${item.id}/preview`, { method: "POST" });
                              setPreview(result);
                            } catch (err) {
                              setError(err instanceof ApiError ? err.detail : "Could not preview answers.");
                            } finally {
                              setBusy(null);
                            }
                          }}
                        >
                          <FileSearch className="h-3 w-3" aria-hidden="true" /> Preview
                        </button>
                        <button type="button" disabled={busy !== null} className="inline-flex items-center gap-1 font-medium text-emerald-700 hover:underline" onClick={() => void act(`submit-${item.id}`, `/api/v1/agent/assisted/items/${item.id}/submit`)}>
                          <CheckCircle2 className="h-3 w-3" aria-hidden="true" /> Submit
                        </button>
                        <button type="button" disabled={busy !== null} className="inline-flex items-center gap-1 font-medium text-emerald-700 hover:underline" onClick={() => void act(`verify-${item.id}`, `/api/v1/agent/assisted/items/${item.id}/verify`)}>
                          <ShieldCheck className="h-3 w-3" aria-hidden="true" /> Verify
                        </button>
                        <button type="button" disabled={busy !== null} className="inline-flex items-center gap-1 font-medium text-slate-600 hover:underline" onClick={() => void act(`followup-${item.id}`, `/api/v1/agent/assisted/items/${item.id}/followup`, { note: "Manual follow-up from the dashboard" })}>
                          <AlertTriangle className="h-3 w-3" aria-hidden="true" /> Follow-up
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

      {preview ? (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true" aria-label="Answer preview">
          <div className="max-h-[85vh] w-full max-w-2xl overflow-auto rounded-xl bg-white p-5 shadow-xl">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold">Answer preview</h2>
                <p className="text-xs text-slate-500">
                  {preview.item.company} Â· {preview.item.title} Â· {preview.item.portal_type}
                </p>
              </div>
              <button type="button" className="text-slate-500 hover:underline" onClick={() => setPreview(null)}>
                Close
              </button>
            </div>
            <p className="mt-2 text-xs text-slate-600">
              {preview.prepared} of {preview.total} answers prepared from approved facts. Only approved facts are used; ambiguous questions pause the application.
            </p>
            {preview.company_rule ? <p className="mt-1 text-xs text-rose-600">{preview.company_rule}</p> : null}
            <ul className="mt-3 space-y-2 text-sm">
              {preview.answers.map((answer, index) => (
                <li key={`${answer.question}-${index}`} className="rounded border border-slate-200 p-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-slate-800">{answer.question}</span>
                    {answer.required ? <Badge tone="slate">required</Badge> : null}
                    <Badge tone={answer.status === "approved" ? "green" : answer.status === "optional_skipped" ? "slate" : "amber"}>
                      {answer.status}
                    </Badge>
                  </div>
                  {answer.answer ? <p className="mt-1 text-slate-700">{answer.answer}</p> : null}
                  {answer.source_fact ? <p className="mt-1 text-[11px] text-slate-500">source: {answer.source_fact}</p> : null}
                  {answer.blocked_reason ? <p className="mt-1 text-[11px] text-amber-700">{answer.blocked_reason}</p> : null}
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-slate-500">
              A submission is only counted as successful after the ATS confirmation is independently verified (evidence + SHA-256). A click is never counted.
            </p>
          </div>
        </div>
      ) : null}

      <p className="mt-4 text-xs text-slate-500">
        <Table2 className="mr-1 inline h-3 w-3" aria-hidden="true" />
        Pause/resume never bypasses a CAPTCHA, DataDome check or login: it only re-checks whether the legitimate application form is now accessible. Uncertain outcomes are never retried automatically.
      </p>
      {busy ? (
        <p className="mt-2 inline-flex items-center gap-2 text-xs text-slate-500">
          <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" /> Workingâ€¦
        </p>
      ) : null}
      {status === "verified" && items.length === 0 ? (
        <p className="mt-2 inline-flex items-center gap-1 text-xs text-slate-500">
          <XCircle className="h-3 w-3" aria-hidden="true" /> No verified applications yet.
        </p>
      ) : null}
    </>
  );
}

export default function AssistedApplicationsPage() {
  return (
    <AppShell>
      <AssistedContent />
    </AppShell>
  );
}

