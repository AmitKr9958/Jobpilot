"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  BriefcaseBusiness,
  CheckCircle2,
  FileText,
  GraduationCap,
  Loader2,
  Plus,
  Save,
  Target,
  Trash2,
  Undo2,
  Wallet,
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

interface Profile {
  full_name: string;
  email?: string | null;
  phone?: string | null;
  location?: string | null;
  linkedin_url?: string | null;
  portfolio_url?: string | null;
  headline?: string | null;
  total_experience_years?: number | null;
  relevant_experience_years?: number | null;
  bio_summary?: string | null;
}

interface Preferences {
  preferred_locations: string;
  target_designations: string;
  min_salary: string;
  max_salary: string;
  remote_allowed: boolean;
  employment_types: string;
  seniority: string;
  max_job_age_days: string;
  auto_apply: boolean;
}

interface ResumeDoc {
  id: number;
  title: string;
  file_type: string;
  status: string;
  word_count?: number | null;
  created_at?: string | null;
}

interface WorkItem { id: number; company: string; designation: string; location?: string | null; start_date?: string | null; end_date?: string | null; current: boolean; responsibilities?: string | null; achievements?: string | null; }
interface EducationItem { id: number; school: string; degree: string; field_of_study?: string | null; start_date?: string | null; end_date?: string | null; }
interface SkillItem { id: number; name: string; category?: string | null; proficiency: number; }
interface CertificationItem { id: number; name: string; issuer?: string | null; issue_date?: string | null; }

type Collection = "work" | "education" | "skills" | "certifications";

const empty: Profile = { full_name: "", email: "", phone: "", location: "", headline: "", bio_summary: "", linkedin_url: "", portfolio_url: "" };
const emptyWork = { company: "", designation: "", location: "", start_date: "", end_date: "", current: false };
const emptyEdu = { school: "", degree: "", field_of_study: "", start_date: "", end_date: "" };
const emptyCert = { name: "", issuer: "", issue_date: "" };

const emptyPreferences: Preferences = {
  preferred_locations: "",
  target_designations: "",
  min_salary: "",
  max_salary: "",
  remote_allowed: false,
  employment_types: "",
  seniority: "",
  max_job_age_days: "",
  auto_apply: false,
};

/** Snapshot of everything the editor loaded, used by "Cancel changes". */
interface Snapshot {
  profile: Profile;
  preferences: Preferences;
}

function toNumberOrNull(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const HTTP_URL_PATTERN = /^https?:\/\/[^\s/]+\.[^\s]+/i;

/** Only used to point the user at the offending control; the API re-validates. */
function validateProfileForm(profile: Profile): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!profile.full_name.trim()) errors.full_name = "Full name is required.";
  if (profile.email && profile.email.trim() && !EMAIL_PATTERN.test(profile.email.trim())) {
    errors.email = "Enter a valid email address, e.g. name@example.com.";
  }
  for (const [key, label] of [
    ["linkedin_url", "LinkedIn URL"],
    ["portfolio_url", "Portfolio URL"],
  ] as const) {
    const value = profile[key];
    if (value && value.trim() && !HTTP_URL_PATTERN.test(value.trim())) {
      errors[key] = `${label} must start with http:// or https://`;
    }
  }
  if (profile.total_experience_years !== null && profile.total_experience_years !== undefined) {
    const years = Number(profile.total_experience_years);
    if (!Number.isInteger(years) || years < 0 || years > 60) {
      errors.total_experience_years = "Enter whole years between 0 and 60.";
    }
  }
  return errors;
}

function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) return null;
  return (
    <p id={id} className="mt-1 text-xs font-medium text-rose-700">
      {message}
    </p>
  );
}

function ProfileContent() {
  const [profile, setProfile] = useState<Profile>(empty);
  const [preferences, setPreferences] = useState<Preferences>(emptyPreferences);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [resumes, setResumes] = useState<ResumeDoc[]>([]);
  const [work, setWork] = useState<WorkItem[]>([]);
  const [education, setEducation] = useState<EducationItem[]>([]);
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [certs, setCerts] = useState<CertificationItem[]>([]);
  const [skillName, setSkillName] = useState("");
  const [workForm, setWorkForm] = useState(emptyWork);
  const [eduForm, setEduForm] = useState(emptyEdu);
  const [certForm, setCertForm] = useState(emptyCert);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [savingPreferences, setSavingPreferences] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [profileMissing, setProfileMissing] = useState(false);
  const [workFormError, setWorkFormError] = useState("");
  const [feedbackSeq, setFeedbackSeq] = useState(0);
  const feedbackRef = useRef<HTMLDivElement | null>(null);

  const fail = useCallback((message: string) => {
    setError(message);
    setNotice("");
    setFeedbackSeq((value) => value + 1);
  }, []);

  const succeed = useCallback((message: string) => {
    setNotice(message);
    setError("");
    setFeedbackSeq((value) => value + 1);
  }, []);

  // Make feedback impossible to miss: pin the banner, scroll it into view and
  // move focus to it whenever a new message is published.
  useEffect(() => {
    if (!feedbackSeq) return;
    const element = feedbackRef.current;
    if (!element) return;
    element.scrollIntoView({ block: "center", behavior: "smooth" });
    element.focus({ preventScroll: true });
  }, [feedbackSeq]);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    const [p, w, e, s, c, pref, res] = await Promise.allSettled([
      api<Profile>("/api/v1/users/me/profile"),
      api<{ items: WorkItem[] }>("/api/v1/users/me/work-experience"),
      api<{ items: EducationItem[] }>("/api/v1/users/me/education"),
      api<{ items: SkillItem[] }>("/api/v1/users/me/skills"),
      api<{ items: CertificationItem[] }>("/api/v1/users/me/certifications"),
      api<{
        preferred_locations?: string | null;
        target_designations?: string | null;
        min_salary?: number | null;
        max_salary?: number | null;
        remote_allowed?: boolean;
        employment_types?: string | null;
        seniority?: string | null;
        max_job_age_days?: number | null;
        auto_apply?: boolean;
      }>("/api/v1/users/me/preferences"),
      api<{ items: ResumeDoc[] }>("/api/v1/resumes?is_master=true"),
    ]);

    const profileNotFound =
      p.status === "rejected" && p.reason instanceof ApiError && p.reason.status === 404;
    setProfileMissing(profileNotFound);

    const loadedProfile: Profile = p.status === "fulfilled" ? { ...empty, ...p.value } : empty;
    const loadedPreferences: Preferences =
      pref.status === "fulfilled"
        ? {
            preferred_locations: pref.value.preferred_locations ?? "",
            target_designations: pref.value.target_designations ?? "",
            min_salary:
              pref.value.min_salary === null || pref.value.min_salary === undefined
                ? ""
                : String(pref.value.min_salary),
            max_salary:
              pref.value.max_salary === null || pref.value.max_salary === undefined
                ? ""
                : String(pref.value.max_salary),
            remote_allowed: pref.value.remote_allowed === true,
            employment_types: pref.value.employment_types ?? "",
            seniority: pref.value.seniority ?? "",
            max_job_age_days:
              pref.value.max_job_age_days === null || pref.value.max_job_age_days === undefined
                ? ""
                : String(pref.value.max_job_age_days),
            auto_apply: pref.value.auto_apply === true,
          }
        : emptyPreferences;

    setProfile(loadedProfile);
    setPreferences(loadedPreferences);
    setSnapshot({ profile: loadedProfile, preferences: loadedPreferences });
    if (w.status === "fulfilled") setWork(w.value.items || []);
    if (e.status === "fulfilled") setEducation(e.value.items || []);
    if (s.status === "fulfilled") setSkills(s.value.items || []);
    if (c.status === "fulfilled") setCerts(c.value.items || []);
    if (res.status === "fulfilled") setResumes(res.value.items || []);

    const failures = [p, w, e, s, c, pref, res].filter(
      (result): result is PromiseRejectedResult => result.status === "rejected",
    );
    const meaningful = failures.filter(
      (result) => !(result.reason instanceof ApiError && result.reason.status === 404),
    );
    if (meaningful.length) {
      setError(
        meaningful[0].reason instanceof ApiError
          ? meaningful[0].reason.detail
          : "Some of your profile data could not be loaded.",
      );
      setFeedbackSeq((value) => value + 1);
    }
    setLoading(false);
  }, []);

  useEffect(() => { const t = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(t); }, [load]);

  /** Refresh one collection without touching the unsaved main/preferences forms. */
  const refreshCollection = useCallback(async (collection: Collection) => {
    try {
      if (collection === "work") {
        const result = await api<{ items: WorkItem[] }>("/api/v1/users/me/work-experience");
        setWork(result.items || []);
      } else if (collection === "education") {
        const result = await api<{ items: EducationItem[] }>("/api/v1/users/me/education");
        setEducation(result.items || []);
      } else if (collection === "skills") {
        const result = await api<{ items: SkillItem[] }>("/api/v1/users/me/skills");
        setSkills(result.items || []);
      } else {
        const result = await api<{ items: CertificationItem[] }>("/api/v1/users/me/certifications");
        setCerts(result.items || []);
      }
    } catch {
      // The write itself succeeded; keep the on-screen list and let the next
      // load reconcile rather than reporting a misleading failure.
    }
  }, []);

  function focusFirstInvalidField() {
    window.requestAnimationFrame(() => {
      const field = document.querySelector<HTMLElement>('[aria-invalid="true"]');
      if (!field) return;
      field.scrollIntoView({ block: "center", behavior: "smooth" });
      field.focus({ preventScroll: true });
    });
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const errors = validateProfileForm(profile);
    setFieldErrors(errors);
    if (Object.keys(errors).length) {
      fail("Please fix the highlighted fields and save again.");
      focusFirstInvalidField();
      return;
    }
    setSaving(true); setError(""); setNotice("");
    try {
      await api<Profile>("/api/v1/users/me/profile", {
        method: "PUT",
        body: JSON.stringify({
          ...profile,
          total_experience_years: profile.total_experience_years === null || profile.total_experience_years === undefined || (profile.total_experience_years as unknown as string) === "" ? null : Number(profile.total_experience_years),
          relevant_experience_years: profile.relevant_experience_years === null || profile.relevant_experience_years === undefined || (profile.relevant_experience_years as unknown as string) === "" ? null : Number(profile.relevant_experience_years),
        }),
      });
      setSnapshot((prev) => ({ profile, preferences: prev?.preferences ?? preferences }));
      setProfileMissing(false);
      succeed("Profile saved.");
    } catch (err) {
      fail(err instanceof ApiError ? err.detail : "Profile could not be saved.");
    } finally { setSaving(false); }
  }

  async function savePreferences(event: React.FormEvent) {
    event.preventDefault();
    const minSalary = toNumberOrNull(preferences.min_salary);
    const maxSalary = toNumberOrNull(preferences.max_salary);
    if (minSalary !== null && maxSalary !== null && minSalary > maxSalary) {
      fail("Minimum salary cannot be greater than maximum salary.");
      return;
    }
    const maxAge = toNumberOrNull(preferences.max_job_age_days);
    if (maxAge !== null && (maxAge < 1 || maxAge > 30)) {
      fail("Maximum job age must be between 1 and 30 days.");
      return;
    }
    setSavingPreferences(true); setError(""); setNotice("");
    try {
      await api("/api/v1/users/me/preferences", {
        method: "PUT",
        body: JSON.stringify({
          preferred_locations: preferences.preferred_locations,
          target_designations: preferences.target_designations,
          min_salary: minSalary,
          max_salary: maxSalary,
          remote_allowed: preferences.remote_allowed,
          employment_types: preferences.employment_types,
          seniority: preferences.seniority,
          max_job_age_days: maxAge,
          // Autopilot stays human-controlled: this page never enables it.
          auto_apply: false,
        }),
      });
      setPreferences((prev) => ({ ...prev, auto_apply: false }));
      setSnapshot((prev) => ({
        profile: prev?.profile ?? profile,
        preferences: { ...preferences, auto_apply: false },
      }));
      succeed("Job preferences saved.");
    } catch (err) {
      fail(err instanceof ApiError ? err.detail : "Job preferences could not be saved.");
    } finally { setSavingPreferences(false); }
  }

  function cancelProfileChanges() {
    if (!snapshot) return;
    setProfile(snapshot.profile);
    setPreferences(snapshot.preferences);
    setFieldErrors({});
    setWorkFormError("");
    setError("");
    succeed("Unsaved changes reverted to the last loaded values.");
  }

  async function addSkill(event: React.FormEvent) {
    event.preventDefault();
    if (!skillName.trim()) return;
    try {
      await api("/api/v1/users/me/skills", { method: "POST", body: JSON.stringify({ name: skillName.trim(), proficiency: 3 }) });
      setSkillName("");
      await refreshCollection("skills");
      succeed("Skill added.");
    } catch (err) { fail(err instanceof ApiError ? err.detail : "Skill could not be added."); }
  }

  async function addWork(event: React.FormEvent) {
    event.preventDefault();
    setWorkFormError("");
    if (!workForm.company.trim() || !workForm.designation.trim()) {
      setWorkFormError("Company and designation are required.");
      fail("Company and designation are required.");
      return;
    }
    if (workForm.start_date && workForm.end_date && workForm.end_date < workForm.start_date) {
      setWorkFormError("End date cannot be earlier than the start date.");
      fail("End date cannot be earlier than the start date.");
      return;
    }
    try {
      await api("/api/v1/users/me/work-experience", { method: "POST", body: JSON.stringify({ ...workForm, location: workForm.location || null, start_date: workForm.start_date || null, end_date: workForm.current ? null : workForm.end_date || null }) });
      setWorkForm(emptyWork);
      await refreshCollection("work");
      succeed("Employment history saved.");
    } catch (err) { fail(err instanceof ApiError ? err.detail : "Experience could not be saved."); }
  }

  async function addEducation(event: React.FormEvent) {
    event.preventDefault();
    if (!eduForm.school.trim() || !eduForm.degree.trim()) { fail("School and degree are required."); return; }
    if (eduForm.start_date && eduForm.end_date && eduForm.end_date < eduForm.start_date) {
      fail("Education end date cannot be earlier than the start date.");
      return;
    }
    try {
      await api("/api/v1/users/me/education", { method: "POST", body: JSON.stringify({ ...eduForm, start_date: eduForm.start_date || null, end_date: eduForm.end_date || null }) });
      setEduForm(emptyEdu);
      await refreshCollection("education");
      succeed("Education saved.");
    } catch (err) { fail(err instanceof ApiError ? err.detail : "Education could not be saved."); }
  }

  async function addCertification(event: React.FormEvent) {
    event.preventDefault();
    if (!certForm.name.trim()) { fail("Certification name is required."); return; }
    try {
      await api("/api/v1/users/me/certifications", { method: "POST", body: JSON.stringify({ ...certForm, issuer: certForm.issuer || null, issue_date: certForm.issue_date || null }) });
      setCertForm(emptyCert);
      await refreshCollection("certifications");
      succeed("Certification saved.");
    } catch (err) { fail(err instanceof ApiError ? err.detail : "Certification could not be saved."); }
  }

  async function remove(path: string, id: number, key: string, collection: Collection) {
    try {
      await api(`${path}/${id}`, { method: "DELETE" });
      await refreshCollection(collection);
      succeed(`${key} removed.`);
    }
    catch (err) { fail(err instanceof ApiError ? err.detail : `${key} could not be removed.`); }
  }

  /**
   * Completion is computed only from records this account actually has.
   * An item counts when real, non-empty data exists — never a placeholder.
   */
  const completionItems = useMemo(
    () => [
      { key: "name", label: "Full name", done: Boolean(profile.full_name?.trim()) },
      { key: "email", label: "Email address", done: Boolean(profile.email?.trim()) },
      { key: "phone", label: "Phone number", done: Boolean(profile.phone?.trim()) },
      { key: "location", label: "Location", done: Boolean(profile.location?.trim()) },
      { key: "headline", label: "Professional headline", done: Boolean(profile.headline?.trim()) },
      { key: "summary", label: "Professional summary", done: Boolean(profile.bio_summary?.trim()) },
      {
        key: "experience",
        label: "Total experience",
        // 0 years is not "experience" — require a positive, finite number.
        done:
          profile.total_experience_years !== null &&
          profile.total_experience_years !== undefined &&
          Number.isFinite(Number(profile.total_experience_years)) &&
          Number(profile.total_experience_years) > 0,
      },
      { key: "employment", label: "Employment history", done: work.length > 0 },
      { key: "skills", label: "At least one skill", done: skills.length > 0 },
      { key: "education", label: "Education", done: education.length > 0 },
      { key: "certifications", label: "Certifications", done: certs.length > 0 },
      {
        key: "titles",
        label: "Preferred job titles",
        done: Boolean(preferences.target_designations.trim()),
      },
      {
        key: "locations",
        label: "Preferred locations",
        done: Boolean(preferences.preferred_locations.trim()),
      },
      {
        key: "salary",
        label: "Salary expectations",
        done: Boolean(preferences.min_salary.trim() || preferences.max_salary.trim()),
      },
      {
        key: "workPrefs",
        label: "Work preferences",
        done: Boolean(preferences.employment_types.trim() || preferences.seniority.trim()),
      },
      { key: "resume", label: "Résumé uploaded", done: resumes.length > 0 },
    ],
    [certs.length, education.length, preferences.employment_types, preferences.max_salary, preferences.min_salary, preferences.preferred_locations, preferences.seniority, preferences.target_designations, profile, resumes.length, skills.length, work.length],
  );

  const completedCount = completionItems.filter((item) => item.done).length;
  const completionPct = Math.round((completedCount / completionItems.length) * 100);
  const missingItems = completionItems.filter((item) => !item.done);

  return (
    <>
      <PageHeader title="My profile" description="Your personal and professional information. Nothing is fabricated; edit anything extracted from your résumé." />
      {(error || notice) ? (
        <div ref={feedbackRef} tabIndex={-1} className="sticky top-2 z-30 space-y-2 outline-none">
          {error ? <ErrorBanner message={error} /> : null}
          {notice ? <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">{notice}</p> : null}
        </div>
      ) : null}
      {profileMissing ? (
        <div className="mb-4 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm text-indigo-900" role="status">
          You do not have a saved profile yet. Add your name and details below — saving creates your profile.
        </div>
      ) : null}
      {loading ? <Loading label="Loading your profile…" /> : (
        <>
          <Card className="mb-6 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-sm font-medium text-slate-700">Profile completion</p>
                <p className="text-xs text-slate-500">
                  {completedCount} of {completionItems.length} items complete — add the missing facts to improve matches.
                </p>
              </div>
              <Badge tone={completionPct >= 80 ? "green" : "amber"}>{completionPct}%</Badge>
            </div>
            <div
              className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100"
              role="progressbar"
              aria-valuenow={completionPct}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Profile completion percentage"
            >
              <div className="h-full rounded-full bg-indigo-600" style={{ width: `${completionPct}%` }} />
            </div>
            {missingItems.length ? (
              <div className="mt-3">
                <p className="text-xs font-medium text-slate-600">Still missing</p>
                <ul className="mt-1 flex flex-wrap gap-1.5">
                  {missingItems.map((item) => (
                    <li key={item.key} className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                      {item.label}
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="mt-3 flex items-center gap-1.5 text-xs text-emerald-700">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                Every profile item is complete.
              </p>
            )}
          </Card>

          <div className="grid gap-6 xl:grid-cols-2">
            <Card className="p-5">
              <h2 className="font-semibold">Personal &amp; professional information</h2>
              <form onSubmit={save} noValidate className="mt-3 grid gap-3 sm:grid-cols-2">
                <label className="block" htmlFor="profile-full-name">
                  <span className="text-xs font-medium text-slate-600">Full name *</span>
                  <input
                    id="profile-full-name"
                    name="full_name"
                    autoComplete="name"
                    value={profile.full_name}
                    onChange={(e) => setProfile({ ...profile, full_name: e.target.value })}
                    aria-invalid={Boolean(fieldErrors.full_name)}
                    aria-describedby={fieldErrors.full_name ? "profile-full-name-error" : undefined}
                    className={`${inputClass} mt-1 w-full`}
                  />
                  <FieldError id="profile-full-name-error" message={fieldErrors.full_name} />
                </label>
                <label className="block" htmlFor="profile-email">
                  <span className="text-xs font-medium text-slate-600">Email</span>
                  <input
                    id="profile-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    value={profile.email || ""}
                    onChange={(e) => setProfile({ ...profile, email: e.target.value })}
                    aria-invalid={Boolean(fieldErrors.email)}
                    aria-describedby={fieldErrors.email ? "profile-email-error" : undefined}
                    className={`${inputClass} mt-1 w-full`}
                  />
                  <FieldError id="profile-email-error" message={fieldErrors.email} />
                </label>
                <label className="block" htmlFor="profile-phone">
                  <span className="text-xs font-medium text-slate-600">Phone</span>
                  <input
                    id="profile-phone"
                    name="phone"
                    type="tel"
                    autoComplete="tel"
                    value={profile.phone || ""}
                    onChange={(e) => setProfile({ ...profile, phone: e.target.value })}
                    className={`${inputClass} mt-1 w-full`}
                  />
                </label>
                <label className="block" htmlFor="profile-location">
                  <span className="text-xs font-medium text-slate-600">Location</span>
                  <input
                    id="profile-location"
                    name="location"
                    autoComplete="address-level2"
                    value={profile.location || ""}
                    onChange={(e) => setProfile({ ...profile, location: e.target.value })}
                    className={`${inputClass} mt-1 w-full`}
                  />
                </label>
                <label className="block" htmlFor="profile-headline">
                  <span className="text-xs font-medium text-slate-600">Professional headline</span>
                  <input
                    id="profile-headline"
                    name="headline"
                    value={profile.headline || ""}
                    onChange={(e) => setProfile({ ...profile, headline: e.target.value })}
                    className={`${inputClass} mt-1 w-full`}
                    placeholder="Senior Data Analyst"
                  />
                </label>
                <label className="block" htmlFor="profile-experience">
                  <span className="text-xs font-medium text-slate-600">Total experience (years)</span>
                  <input
                    id="profile-experience"
                    name="total_experience_years"
                    type="number"
                    min={0}
                    max={60}
                    step={1}
                    value={profile.total_experience_years ?? ""}
                    onChange={(e) => setProfile({ ...profile, total_experience_years: e.target.value === "" ? null : Number(e.target.value) })}
                    aria-invalid={Boolean(fieldErrors.total_experience_years)}
                    aria-describedby={fieldErrors.total_experience_years ? "profile-experience-error" : undefined}
                    className={`${inputClass} mt-1 w-full`}
                  />
                  <FieldError id="profile-experience-error" message={fieldErrors.total_experience_years} />
                </label>
                <label className="block sm:col-span-2" htmlFor="profile-linkedin">
                  <span className="text-xs font-medium text-slate-600">LinkedIn URL</span>
                  <input
                    id="profile-linkedin"
                    name="linkedin_url"
                    type="url"
                    value={profile.linkedin_url || ""}
                    onChange={(e) => setProfile({ ...profile, linkedin_url: e.target.value })}
                    aria-invalid={Boolean(fieldErrors.linkedin_url)}
                    aria-describedby={fieldErrors.linkedin_url ? "profile-linkedin-error" : undefined}
                    className={`${inputClass} mt-1 w-full`}
                    placeholder="https://www.linkedin.com/in/…"
                  />
                  <FieldError id="profile-linkedin-error" message={fieldErrors.linkedin_url} />
                </label>
                <label className="block sm:col-span-2" htmlFor="profile-portfolio">
                  <span className="text-xs font-medium text-slate-600">Portfolio URL</span>
                  <input
                    id="profile-portfolio"
                    name="portfolio_url"
                    type="url"
                    value={profile.portfolio_url || ""}
                    onChange={(e) => setProfile({ ...profile, portfolio_url: e.target.value })}
                    aria-invalid={Boolean(fieldErrors.portfolio_url)}
                    aria-describedby={fieldErrors.portfolio_url ? "profile-portfolio-error" : undefined}
                    className={`${inputClass} mt-1 w-full`}
                    placeholder="https://…"
                  />
                  <FieldError id="profile-portfolio-error" message={fieldErrors.portfolio_url} />
                </label>
                <label className="block sm:col-span-2" htmlFor="profile-summary">
                  <span className="text-xs font-medium text-slate-600">Professional summary</span>
                  <textarea
                    id="profile-summary"
                    name="bio_summary"
                    rows={4}
                    value={profile.bio_summary || ""}
                    onChange={(e) => setProfile({ ...profile, bio_summary: e.target.value })}
                    className={`${inputClass} mt-1 w-full`}
                  />
                </label>
                <div className="sm:col-span-2 flex flex-wrap gap-2">
                  <button type="submit" disabled={saving} className={buttonPrimary}>{saving ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Save className="h-4 w-4" aria-hidden="true" />}{saving ? "Saving…" : "Save changes"}</button>
                  <button type="button" onClick={cancelProfileChanges} disabled={!snapshot} className={buttonSecondary}><Undo2 className="h-4 w-4" aria-hidden="true" />Cancel changes</button>
                </div>
                <p className="sm:col-span-2 text-xs text-slate-400">
                  Cancel changes restores the values from the last load; it does not touch saved records.
                </p>
              </form>
            </Card>

            <div className="space-y-6">
              <Card className="p-5">
                <h2 className="flex items-center gap-2 font-semibold"><Target className="h-4 w-4 text-indigo-600" aria-hidden="true" />Preferred job titles</h2>
                <p className="mt-1 text-xs text-slate-500">Comma-separated target roles. These drive job matching and recommendations.</p>
                <form onSubmit={savePreferences} className="mt-3 space-y-3">
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Preferred job titles</span>
                    <input value={preferences.target_designations} onChange={(e) => setPreferences({ ...preferences, target_designations: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Data Analyst, BI Engineer, Backend Engineer" />
                  </label>
                  <label className="block">
                    <span className="text-xs font-medium text-slate-600">Preferred locations</span>
                    <input value={preferences.preferred_locations} onChange={(e) => setPreferences({ ...preferences, preferred_locations: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Remote, Delhi NCR, Bengaluru" />
                  </label>

                  <fieldset className="rounded-lg border border-slate-200 p-3">
                    <legend className="flex items-center gap-1.5 px-1 text-xs font-medium text-slate-600"><Wallet className="h-3.5 w-3.5" aria-hidden="true" />Salary expectations (INR per year)</legend>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <label className="block">
                        <span className="text-xs font-medium text-slate-600">Minimum salary (INR / year)</span>
                        <input type="number" min={0} step={1} inputMode="numeric" value={preferences.min_salary} onChange={(e) => setPreferences({ ...preferences, min_salary: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Not set" />
                      </label>
                      <label className="block">
                        <span className="text-xs font-medium text-slate-600">Maximum salary (INR / year)</span>
                        <input type="number" min={0} step={1} inputMode="numeric" value={preferences.max_salary} onChange={(e) => setPreferences({ ...preferences, max_salary: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Not set" />
                      </label>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400">Whole rupees per year, e.g. 600000. Stored as an integer.</p>
                  </fieldset>

                  <fieldset className="rounded-lg border border-slate-200 p-3">
                    <legend className="px-1 text-xs font-medium text-slate-600">Work preferences</legend>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <label className="block">
                        <span className="text-xs font-medium text-slate-600">Employment types</span>
                        <input value={preferences.employment_types} onChange={(e) => setPreferences({ ...preferences, employment_types: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Full Time, Contract" />
                      </label>
                      <label className="block">
                        <span className="text-xs font-medium text-slate-600">Seniority</span>
                        <input value={preferences.seniority} onChange={(e) => setPreferences({ ...preferences, seniority: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="Mid level" />
                      </label>
                      <label className="block">
                        <span className="text-xs font-medium text-slate-600">Maximum job age (days)</span>
                        <input type="number" min={1} max={30} value={preferences.max_job_age_days} onChange={(e) => setPreferences({ ...preferences, max_job_age_days: e.target.value })} className={`${inputClass} mt-1 w-full`} placeholder="7" />
                      </label>
                      <label className="flex items-center gap-2 self-end pb-2 text-xs text-slate-700">
                        <input type="checkbox" checked={preferences.remote_allowed} onChange={(e) => setPreferences({ ...preferences, remote_allowed: e.target.checked })} className="h-4 w-4 rounded border-slate-300" />
                        Include remote roles
                      </label>
                    </div>
                    <div className="mt-2 flex items-start gap-2 rounded-lg bg-slate-50 p-2">
                      <input type="checkbox" id="auto-apply-human" checked={false} disabled readOnly className="mt-0.5 h-4 w-4 rounded border-slate-300" />
                      <label htmlFor="auto-apply-human" className="text-xs text-slate-600">
                        Auto-apply is always human-controlled and stays off. Nothing is submitted without your confirmation.
                        {preferences.auto_apply ? " The backend currently has it enabled — save to turn it off." : ""}
                      </label>
                    </div>
                  </fieldset>

                  <div className="flex flex-wrap gap-2">
                    <button type="submit" disabled={savingPreferences} className={buttonPrimary}>
                      {savingPreferences ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Save className="h-4 w-4" aria-hidden="true" />}
                      {savingPreferences ? "Saving…" : "Save preferences"}
                    </button>
                    <button type="button" onClick={cancelProfileChanges} disabled={!snapshot} className={buttonSecondary}>
                      <Undo2 className="h-4 w-4" aria-hidden="true" />Cancel changes
                    </button>
                  </div>
                </form>
              </Card>

              <Card className="p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 font-semibold"><FileText className="h-4 w-4 text-indigo-600" aria-hidden="true" />Résumé documents</h2>
                  <Link href="/resume" className="text-sm font-medium text-indigo-700 hover:underline">Open Résumé Studio</Link>
                </div>
                {resumes.length === 0 ? (
                  <EmptyState
                    title="No résumé uploaded"
                    description="Upload a résumé so matching, tailoring and autofill have real content to work from."
                    action={<Link href="/resume" className={`${buttonPrimary} mt-2`}>Upload a résumé</Link>}
                  />
                ) : (
                  <ul className="mt-3 divide-y divide-slate-100">
                    {resumes.map((doc) => (
                      <li key={doc.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium text-slate-900">{doc.title}</p>
                          <p className="text-xs text-slate-500">
                            {doc.file_type?.toUpperCase() || "FILE"}
                            {doc.word_count ? ` · ${doc.word_count} words` : ""}
                            {doc.created_at ? ` · ${doc.created_at.slice(0, 10)}` : ""}
                          </p>
                        </div>
                        <Badge tone={doc.status === "ready" ? "green" : "slate"}>{doc.status}</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card className="p-5">
                <h2 className="font-semibold">Skills</h2>
                <form onSubmit={addSkill} className="mt-3 flex gap-2">
                  <label className="block w-full">
                    <span className="sr-only">Add a skill</span>
                    <input value={skillName} onChange={(e) => setSkillName(e.target.value)} placeholder="Add a skill" className={`${inputClass} w-full`} />
                  </label>
                  <button type="submit" className={buttonPrimary}><Plus className="h-4 w-4" aria-hidden="true" />Add</button>
                </form>
                {skills.length ? (
                  <ul className="mt-3 flex flex-wrap gap-2">
                    {skills.map((skill) => (
                      <li key={skill.id} className="flex items-center gap-1 rounded-full bg-slate-100 py-0.5 pl-2 pr-1 text-xs">
                        {skill.name}
                        <button type="button" onClick={() => void remove("/api/v1/users/me/skills", skill.id, "Skill", "skills")} aria-label={`Remove ${skill.name}`} className="inline-flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-rose-50 hover:text-rose-600"><Trash2 className="h-3.5 w-3.5" aria-hidden="true" /></button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="mt-3 text-sm text-slate-500">No skills yet.</p>}
              </Card>

              <Card className="p-5">
                <h2 className="flex items-center gap-2 font-semibold"><BriefcaseBusiness className="h-4 w-4 text-indigo-600" aria-hidden="true" />Employment history</h2>
                {work.length === 0 ? <EmptyState title="No employment history" description="Add roles manually or upload a résumé in Résumé Studio." /> : (
                  <ul className="mt-3 space-y-2">
                    {work.map((item) => (
                      <li key={item.id} className="rounded-lg border border-slate-100 p-3 text-sm">
                        <div className="flex justify-between gap-2">
                          <div className="min-w-0"><p className="font-medium text-slate-900">{item.designation}</p><p className="text-slate-600">{item.company}</p><p className="text-xs text-slate-500">{item.start_date || "Unknown"} → {item.current ? "Present" : item.end_date || "Unknown"}{item.location ? ` · ${item.location}` : ""}</p></div>
                          <button type="button" onClick={() => void remove("/api/v1/users/me/work-experience", item.id, "Experience", "work")} aria-label="Remove experience" className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-600"><Trash2 className="h-4 w-4" aria-hidden="true" /></button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
                <form onSubmit={addWork} className="mt-4 grid gap-2 sm:grid-cols-2">
                  <label className="block"><span className="sr-only">Company</span><input placeholder="Company" value={workForm.company} onChange={(e) => setWorkForm({ ...workForm, company: e.target.value })} aria-invalid={Boolean(workFormError)} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">Designation</span><input placeholder="Designation" value={workForm.designation} onChange={(e) => setWorkForm({ ...workForm, designation: e.target.value })} aria-invalid={Boolean(workFormError)} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">Start date</span><input type="date" value={workForm.start_date} onChange={(e) => setWorkForm({ ...workForm, start_date: e.target.value })} aria-invalid={Boolean(workFormError)} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">End date</span><input type="date" value={workForm.end_date} onChange={(e) => setWorkForm({ ...workForm, end_date: e.target.value })} aria-invalid={Boolean(workFormError)} className={inputClass} disabled={workForm.current} /></label>
                  <label className="flex items-center gap-2 text-xs text-slate-600 sm:col-span-2"><input type="checkbox" checked={workForm.current} onChange={(e) => setWorkForm({ ...workForm, current: e.target.checked, end_date: e.target.checked ? "" : workForm.end_date })} /> I currently work here</label>
                  {workFormError ? <p role="alert" className="sm:col-span-2 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-xs font-medium text-rose-800">{workFormError}</p> : null}
                  <button type="submit" className={`${buttonSecondary} sm:col-span-2`}><Plus className="h-4 w-4" aria-hidden="true" />Add employment</button>
                </form>
              </Card>

              <Card className="p-5">
                <h2 className="flex items-center gap-2 font-semibold"><GraduationCap className="h-4 w-4 text-indigo-600" aria-hidden="true" />Education</h2>
                {education.length ? (
                  <ul className="mt-3 space-y-2 text-sm">
                    {education.map((item) => (
                      <li key={item.id} className="flex items-start justify-between gap-2 rounded-lg border border-slate-100 p-3">
                        <div className="min-w-0"><p className="font-medium">{item.degree}</p><p className="text-slate-600">{item.school}</p><p className="text-xs text-slate-500">{item.start_date || "Unknown"} → {item.end_date || "Unknown"}</p></div>
                        <button type="button" onClick={() => void remove("/api/v1/users/me/education", item.id, "Education", "education")} aria-label="Remove education" className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-600"><Trash2 className="h-4 w-4" aria-hidden="true" /></button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="mt-2 text-sm text-slate-500">No education entries.</p>}
                <form onSubmit={addEducation} className="mt-4 grid gap-2 sm:grid-cols-2">
                  <label className="block"><span className="sr-only">School</span><input placeholder="School" value={eduForm.school} onChange={(e) => setEduForm({ ...eduForm, school: e.target.value })} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">Degree</span><input placeholder="Degree" value={eduForm.degree} onChange={(e) => setEduForm({ ...eduForm, degree: e.target.value })} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">Field of study</span><input placeholder="Field of study" value={eduForm.field_of_study} onChange={(e) => setEduForm({ ...eduForm, field_of_study: e.target.value })} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">Start date</span><input type="date" value={eduForm.start_date} onChange={(e) => setEduForm({ ...eduForm, start_date: e.target.value })} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">End date</span><input type="date" value={eduForm.end_date} onChange={(e) => setEduForm({ ...eduForm, end_date: e.target.value })} className={inputClass} /></label>
                  <button type="submit" className={`${buttonSecondary} sm:col-span-2`}><Plus className="h-4 w-4" aria-hidden="true" />Add education</button>
                </form>
              </Card>

              <Card className="p-5">
                <h2 className="font-semibold">Certifications</h2>
                {certs.length ? (
                  <ul className="mt-3 space-y-2 text-sm">
                    {certs.map((item) => (
                      <li key={item.id} className="flex items-start justify-between gap-2 rounded-lg border border-slate-100 p-3">
                        <div className="min-w-0"><p className="font-medium">{item.name}</p><p className="text-slate-600">{item.issuer || "Issuer not provided"}{item.issue_date ? ` · ${item.issue_date}` : ""}</p></div>
                        <button type="button" onClick={() => void remove("/api/v1/users/me/certifications", item.id, "Certification", "certifications")} aria-label="Remove certification" className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-600"><Trash2 className="h-4 w-4" aria-hidden="true" /></button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="mt-2 text-sm text-slate-500">No certifications.</p>}
                <form onSubmit={addCertification} className="mt-4 grid gap-2 sm:grid-cols-2">
                  <label className="block"><span className="sr-only">Certification name</span><input placeholder="Certification name" value={certForm.name} onChange={(e) => setCertForm({ ...certForm, name: e.target.value })} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">Issuer</span><input placeholder="Issuer" value={certForm.issuer} onChange={(e) => setCertForm({ ...certForm, issuer: e.target.value })} className={inputClass} /></label>
                  <label className="block"><span className="sr-only">Issue date</span><input type="date" value={certForm.issue_date} onChange={(e) => setCertForm({ ...certForm, issue_date: e.target.value })} className={inputClass} /></label>
                  <button type="submit" className={`${buttonSecondary} sm:col-span-2`}><Plus className="h-4 w-4" aria-hidden="true" />Add certification</button>
                </form>
              </Card>
            </div>
          </div>
        </>
      )}
    </>
  );
}

export default function ProfilePage() {
  return <AppShell><ProfileContent /></AppShell>;
}
