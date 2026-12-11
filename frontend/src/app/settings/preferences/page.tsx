"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  CircleSlash,
  Loader2,
  Mail,
  RefreshCw,
  Save,
  SlidersHorizontal,
  Undo2,
  UserRound,
} from "lucide-react";
import { AppShell } from "@/components/app-shell";
import {
  Badge,
  Card,
  ErrorBanner,
  Loading,
  PageHeader,
  buttonPrimary,
  buttonSecondary,
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/**
 * The full editable preference surface from backend/app/schemas/preferences.py
 * :: PreferencesUpdate. Every field here is backed by a real endpoint.
 */
interface PreferenceForm {
  preferred_locations: string;
  target_designations: string;
  min_salary: string;
  max_salary: string;
  remote_allowed: boolean;
  employment_types: string;
  seniority: string;
  max_job_age_days: string;
  required_skills: string;
  company_exclusions: string;
  industry_exclusions: string;
  required_technologies: string;
  min_experience: string;
  max_experience: string;
  auto_apply: boolean;
  approval_required: boolean;
}

const emptyForm: PreferenceForm = {
  preferred_locations: "",
  target_designations: "",
  min_salary: "",
  max_salary: "",
  remote_allowed: false,
  employment_types: "",
  seniority: "",
  max_job_age_days: "",
  required_skills: "",
  company_exclusions: "",
  industry_exclusions: "",
  required_technologies: "",
  min_experience: "",
  max_experience: "",
  auto_apply: false,
  approval_required: true,
};

function toNumberOrNull(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

function toText(value: string | null | undefined): string {
  return value ?? "";
}

function PreferencesContent() {
  const auth = useAuth();
  const [form, setForm] = useState<PreferenceForm>(emptyForm);
  const [snapshot, setSnapshot] = useState<PreferenceForm | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [feedbackSeq, setFeedbackSeq] = useState(0);
  const feedbackRef = useRef<HTMLDivElement | null>(null);

  // Feedback is published at the top of the page; keep it visible and focusable.
  useEffect(() => {
    if (!feedbackSeq) return;
    const element = feedbackRef.current;
    if (!element) return;
    element.scrollIntoView({ block: "center", behavior: "smooth" });
    element.focus({ preventScroll: true });
  }, [feedbackSeq]);

  function fail(message: string) {
    setError(message);
    setNotice("");
    setFeedbackSeq((value) => value + 1);
  }

  function succeed(message: string) {
    setNotice(message);
    setError("");
    setFeedbackSeq((value) => value + 1);
  }

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    setLoadFailed(false);
    try {
      const result = await api<{
        preferred_locations?: string | null;
        target_designations?: string | null;
        min_salary?: number | null;
        max_salary?: number | null;
        remote_allowed?: boolean;
        employment_types?: string | null;
        seniority?: string | null;
        max_job_age_days?: number | null;
        required_skills?: string | null;
        company_exclusions?: string | null;
        industry_exclusions?: string | null;
        required_technologies?: string | null;
        min_experience?: number | null;
        max_experience?: number | null;
        auto_apply?: boolean;
        approval_required?: boolean;
      }>("/api/v1/users/me/preferences");

      const loaded: PreferenceForm = {
        preferred_locations: toText(result.preferred_locations),
        target_designations: toText(result.target_designations),
        min_salary: result.min_salary === null || result.min_salary === undefined ? "" : String(result.min_salary),
        max_salary: result.max_salary === null || result.max_salary === undefined ? "" : String(result.max_salary),
        remote_allowed: result.remote_allowed === true,
        employment_types: toText(result.employment_types),
        seniority: toText(result.seniority),
        max_job_age_days:
          result.max_job_age_days === null || result.max_job_age_days === undefined
            ? ""
            : String(result.max_job_age_days),
        required_skills: toText(result.required_skills),
        company_exclusions: toText(result.company_exclusions),
        industry_exclusions: toText(result.industry_exclusions),
        required_technologies: toText(result.required_technologies),
        min_experience: result.min_experience === null || result.min_experience === undefined ? "" : String(result.min_experience),
        max_experience: result.max_experience === null || result.max_experience === undefined ? "" : String(result.max_experience),
        // Autopilot stays human-controlled; the UI never enables it.
        auto_apply: false,
        approval_required: result.approval_required !== false,
      };
      setForm(loaded);
      setSnapshot(loaded);
    } catch (err) {
      setLoadFailed(true);
      setError(err instanceof ApiError ? err.detail : "Job preferences could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (loadFailed) {
      fail("Preferences could not be loaded, so saving is disabled. Retry first.");
      return;
    }

    const minSalary = toNumberOrNull(form.min_salary);
    const maxSalary = toNumberOrNull(form.max_salary);
    if (minSalary !== null && maxSalary !== null && minSalary > maxSalary) {
      fail("Minimum salary cannot be greater than maximum salary.");
      return;
    }
    const minExperience = toNumberOrNull(form.min_experience);
    const maxExperience = toNumberOrNull(form.max_experience);
    if (minExperience !== null && maxExperience !== null && minExperience > maxExperience) {
      fail("Minimum experience cannot be greater than maximum experience.");
      return;
    }
    const maxAge = toNumberOrNull(form.max_job_age_days);
    if (maxAge !== null && (maxAge < 1 || maxAge > 30)) {
      fail("Maximum job age must be between 1 and 30 days.");
      return;
    }

    setSaving(true);
    try {
      await api("/api/v1/users/me/preferences", {
        method: "PUT",
        body: JSON.stringify({
          preferred_locations: form.preferred_locations,
          target_designations: form.target_designations,
          min_salary: minSalary,
          max_salary: maxSalary,
          remote_allowed: form.remote_allowed,
          employment_types: form.employment_types,
          seniority: form.seniority,
          max_job_age_days: maxAge,
          required_skills: form.required_skills,
          company_exclusions: form.company_exclusions,
          industry_exclusions: form.industry_exclusions,
          required_technologies: form.required_technologies,
          min_experience: minExperience,
          max_experience: maxExperience,
          auto_apply: false,
          approval_required: form.approval_required,
        }),
      });
      const saved: PreferenceForm = { ...form, auto_apply: false };
      setForm(saved);
      setSnapshot(saved);
      succeed("Job search preferences saved.");
    } catch (err) {
      fail(err instanceof ApiError ? err.detail : "Job preferences could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  function cancel() {
    if (!snapshot) return;
    setForm(snapshot);
    setError("");
    succeed("Unsaved changes reverted to the last loaded values.");
  }

  return (
    <>
      <PageHeader
        title="Settings"
        description="Job search preferences and account details. Every field on this page is stored by the backend."
        actions={
          <button type="button" onClick={() => void load()} className={buttonSecondary} disabled={loading}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </button>
        }
      />

      {error ? (
        <div ref={feedbackRef} tabIndex={-1} className="sticky top-2 z-30 outline-none">
          <ErrorBanner message={error} />
        </div>
      ) : null}
      {notice ? (
        <div ref={feedbackRef} tabIndex={-1} className="sticky top-2 z-30 outline-none">
          <p className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
            {notice}
          </p>
        </div>
      ) : null}

      {loading ? (
        <Loading label="Loading your preferences…" />
      ) : loadFailed ? (
        <Card className="p-5">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-slate-400" aria-hidden="true" />
            <h2 className="font-semibold">Preferences unavailable</h2>
          </div>
          <p className="mt-1 text-sm text-slate-600">
            Your saved preferences could not be read, so this form is hidden and saving is disabled to
            avoid overwriting them with blank values. Retry once the backend is reachable.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => void load()} className={buttonPrimary}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Retry
            </button>
            <Link href="/profile" className={buttonSecondary}>
              <UserRound className="h-4 w-4" aria-hidden="true" />
              Open my profile
            </Link>
          </div>
        </Card>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
          <Card className="p-5">
            <div className="flex items-center gap-2">
              <SlidersHorizontal className="h-4 w-4 text-indigo-600" aria-hidden="true" />
              <h2 className="font-semibold">Job search preferences</h2>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              These values feed deterministic matching, salary guardrails and discovery filters.
              AI provider and matching-weight settings live on the{" "}
              <Link href="/settings" className="font-medium text-indigo-700 hover:underline">
                AI Settings page
              </Link>
              .
            </p>

            <form onSubmit={save} className="mt-4 space-y-4">
              <fieldset>
                <legend className="text-xs font-semibold uppercase tracking-wide text-slate-500">Target roles</legend>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  <label className="block sm:col-span-2">
                    <span className="text-xs font-medium text-slate-600">Preferred job titles</span>
                    <input value={form.target_designations} onChange={(e) => setForm({ ...form, target_designations: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Data Analyst, BI Engineer" />
                    <span className="mt-1 block text-xs text-slate-400">Comma-separated. Sent as target_designations.</span>
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Seniority</span>
                    <input value={form.seniority} onChange={(e) => setForm({ ...form, seniority: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Mid level" />
                  </label>
                  <label className="flex items-center gap-2 self-end pb-2 text-xs text-slate-700">
                    <input type="checkbox" checked={form.remote_allowed} onChange={(e) => setForm({ ...form, remote_allowed: e.target.checked })} className="h-4 w-4 rounded border-slate-300" />
                    Include remote roles
                  </label>
                </div>
              </fieldset>

              <fieldset>
                <legend className="text-xs font-semibold uppercase tracking-wide text-slate-500">Locations</legend>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  <label className="block sm:col-span-2">
                    <span className="text-xs font-medium text-slate-600">Preferred locations</span>
                    <input value={form.preferred_locations} onChange={(e) => setForm({ ...form, preferred_locations: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Remote, Delhi NCR, Bengaluru" />
                  </label>
                </div>
              </fieldset>

              <fieldset>
                <legend className="text-xs font-semibold uppercase tracking-wide text-slate-500">Compensation (INR per year)</legend>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Minimum salary (INR / year)</span>
                    <input type="number" min={0} inputMode="numeric" value={form.min_salary} onChange={(e) => setForm({ ...form, min_salary: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Not set" />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Maximum salary (INR / year)</span>
                    <input type="number" min={0} inputMode="numeric" value={form.max_salary} onChange={(e) => setForm({ ...form, max_salary: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Not set" />
                  </label>
                </div>
              </fieldset>

              <fieldset>
                <legend className="text-xs font-semibold uppercase tracking-wide text-slate-500">Work preferences</legend>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Employment types</span>
                    <input value={form.employment_types} onChange={(e) => setForm({ ...form, employment_types: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Full Time, Contract" />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Maximum job age (days)</span>
                    <input type="number" min={1} max={30} value={form.max_job_age_days} onChange={(e) => setForm({ ...form, max_job_age_days: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="7" />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Minimum experience (years)</span>
                    <input type="number" min={0} max={60} value={form.min_experience} onChange={(e) => setForm({ ...form, min_experience: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Not set" />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Maximum experience (years)</span>
                    <input type="number" min={0} max={60} value={form.max_experience} onChange={(e) => setForm({ ...form, max_experience: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Not set" />
                  </label>
                </div>
              </fieldset>

              <fieldset>
                <legend className="text-xs font-semibold uppercase tracking-wide text-slate-500">Skills &amp; exclusions</legend>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  <label className="block sm:col-span-2">
                    <span className="text-xs font-medium text-slate-600">Required skills</span>
                    <input value={form.required_skills} onChange={(e) => setForm({ ...form, required_skills: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="SQL, Power BI, Python" />
                  </label>
                  <label className="block sm:col-span-2">
                    <span className="text-xs font-medium text-slate-600">Required technologies</span>
                    <input value={form.required_technologies} onChange={(e) => setForm({ ...form, required_technologies: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="SQL, DAX, T-SQL" />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Excluded companies</span>
                    <input value={form.company_exclusions} onChange={(e) => setForm({ ...form, company_exclusions: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Comma-separated" />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Excluded industries</span>
                    <input value={form.industry_exclusions} onChange={(e) => setForm({ ...form, industry_exclusions: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Comma-separated" />
                  </label>
                </div>
              </fieldset>

              <fieldset className="rounded-lg border border-slate-200 p-3">
                <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Automation guardrails</legend>
                <label className="flex items-start gap-2 text-xs text-slate-700">
                  <input type="checkbox" checked={form.approval_required} onChange={(e) => setForm({ ...form, approval_required: e.target.checked })} className="mt-0.5 h-4 w-4 rounded border-slate-300" />
                  <span>Require my approval before any application is submitted.</span>
                </label>
                <div className="mt-2 flex items-start gap-2 rounded-lg bg-slate-50 p-2">
                  <input type="checkbox" id="pref-auto-apply" checked={false} disabled readOnly className="mt-0.5 h-4 w-4 rounded border-slate-300" />
                  <label htmlFor="pref-auto-apply" className="text-xs text-slate-600">
                    Auto-apply is human-controlled and stays off. It cannot be enabled from this page.
                  </label>
                </div>
              </fieldset>

              <div className="flex flex-wrap gap-2">
                <button type="submit" disabled={saving} className={buttonPrimary}>
                  {saving ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Save className="h-4 w-4" aria-hidden="true" />}
                  {saving ? "Saving…" : "Save preferences"}
                </button>
                <button type="button" onClick={cancel} disabled={!snapshot} className={buttonSecondary}>
                  <Undo2 className="h-4 w-4" aria-hidden="true" />
                  Cancel changes
                </button>
              </div>
            </form>
          </Card>

          <div className="space-y-6">
            <Card className="p-5">
              <div className="flex items-center gap-2">
                <UserRound className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Account</h2>
              </div>
              <dl className="mt-3 space-y-2 text-sm">
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Name</dt>
                  <dd className="text-right font-medium">{auth.user?.full_name || "Not set"}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Email</dt>
                  <dd className="break-all text-right font-medium">{auth.user?.email || "—"}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Role</dt>
                  <dd className="text-right"><Badge>{auth.user?.role || "user"}</Badge></dd>
                </div>
              </dl>
              <p className="mt-3 text-xs text-slate-500">
                Edit your name, contact details and professional summary on the profile page.
              </p>
              <Link href="/profile" className={`${buttonSecondary} mt-3`}>
                <UserRound className="h-4 w-4" aria-hidden="true" />
                Open my profile
              </Link>
            </Card>

            <Card className="p-5">
              <div className="flex items-center gap-2">
                <Mail className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Account security</h2>
              </div>
              <p className="mt-1 text-sm text-slate-500">
                Change your password and configure AI providers on the AI Settings page.
              </p>
              <Link href="/settings" className={`${buttonSecondary} mt-3`}>
                <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
                Open AI Settings
              </Link>
            </Card>

            <Card className="border-dashed p-5">
              <div className="flex items-center gap-2">
                <CircleSlash className="h-4 w-4 text-slate-400" aria-hidden="true" />
                <h2 className="font-semibold text-slate-700">Not yet connected</h2>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                These items have no backend endpoint yet. They are shown so nothing is silently missing —
                saving is disabled and no success is simulated.
              </p>
              <ul className="mt-3 space-y-2 text-sm text-slate-500">
                <li className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2">
                  <span>Theme &amp; appearance</span>
                  <Badge tone="slate">no endpoint</Badge>
                </li>
                <li className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2">
                  <span>Language &amp; timezone</span>
                  <Badge tone="slate">no endpoint</Badge>
                </li>
                <li className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2">
                  <span>Data export &amp; deletion</span>
                  <Badge tone="slate">no endpoint</Badge>
                </li>
              </ul>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

export default function PreferencesPage() {
  return (
    <AppShell>
      <PreferencesContent />
    </AppShell>
  );
}
