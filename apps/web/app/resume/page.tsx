"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Download,
  FileText,
  GitCompare,
  Loader2,
  Plus,
  Save,
  Sparkles,
  Trash2,
  Upload,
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
import { ApiError, api, downloadAuthenticatedFile } from "@/lib/api";
import { getHostedAIConsent } from "@/lib/extension-bridge";
import { ResumeReviewPanel } from "@/components/resume-review-panel";

interface Resume {
  id: number;
  title: string;
  file_type: string;
  status: string;
  word_count?: number | null;
  is_master: boolean;
  created_at?: string | null;
}

interface Profile {
  full_name: string;
  email?: string | null;
  phone?: string | null;
  location?: string | null;
  headline?: string | null;
  total_experience_years?: number | null;
  relevant_experience_years?: number | null;
  bio_summary?: string | null;
  linkedin_url?: string | null;
  portfolio_url?: string | null;
}

interface Skill {
  id: number;
  name: string;
  category?: string | null;
  proficiency: number;
}

interface WorkExperience {
  id: number;
  company: string;
  designation: string;
  location?: string | null;
  start_date?: string | null;
  end_date?: string | null;
}

interface EducationItem {
  id: number;
  school: string;
  degree: string;
  field_of_study?: string | null;
  start_date?: string | null;
  end_date?: string | null;
}

interface CertificationItem {
  id: number;
  name: string;
  issuer?: string | null;
  issue_date?: string | null;
}

interface ResumeVersionItem {
  id: number;
  resume_id: number;
  version_name: string;
  content: string;
  content_json?: string | null;
  generated_from_job_id?: number | null;
  created_at?: string | null;
}

interface OptimizeResult {
  optimized_sections: Record<string, unknown>;
  revision_notes: string;
  matched_skills: string[];
  missing_skills: string[];
  provider: string;
  model?: string | null;
  latency_seconds: number;
}

interface VersionSectionDiff {
  section: string;
  added: string[];
  removed: string[];
  modified: string[];
}

interface VersionComparison {
  compared_to?: string;
  version_id?: number | null;
  version_name?: string | null;
  sections: VersionSectionDiff[];
  warnings: { type: string; severity: "high" | "medium" | "low"; detail: string }[];
  summary: { sections_changed: number; added: number; removed: number; modified: number; warnings: number };
  note?: string;
}

const emptyProfile: Profile = {
  full_name: "",
  email: "",
  phone: "",
  location: "",
  headline: "",
  bio_summary: "",
  linkedin_url: "",
  portfolio_url: "",
};

function ResumeContent() {
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [profile, setProfile] = useState<Profile>(emptyProfile);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [experience, setExperience] = useState<WorkExperience[]>([]);
  const [educationList, setEducationList] = useState<EducationItem[]>([]);
  const [certifications, setCertifications] = useState<CertificationItem[]>([]);
  const [versions, setVersions] = useState<ResumeVersionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [uploading, setUploading] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [skillName, setSkillName] = useState("");
  const [work, setWork] = useState({
    company: "",
    designation: "",
    location: "",
    start_date: "",
    end_date: "",
  });
  const [edu, setEdu] = useState({ school: "", degree: "", field_of_study: "", end_date: "" });
  const [cert, setCert] = useState({ name: "", issuer: "", issue_date: "" });
  const [optimizeOpen, setOptimizeOpen] = useState(false);
  const [optimizeJobId, setOptimizeJobId] = useState<number | null>(null);
  const [optimizeJob, setOptimizeJob] = useState({ title: "", description: "" });
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [optimizing, setOptimizing] = useState(false);
  const [optimizeResult, setOptimizeResult] = useState<OptimizeResult | null>(null);
  const [savingVersion, setSavingVersion] = useState(false);
  const [savedVersionId, setSavedVersionId] = useState<number | null>(null);
  const [comparingVersionId, setComparingVersionId] = useState<number | null>(null);
  const [versionComparison, setVersionComparison] = useState<VersionComparison | null>(null);
  const [sectionsPreview, setSectionsPreview] = useState<{ extraction_method?: string; sections?: Record<string, unknown> } | null>(null);
  const [reviewResume, setReviewResume] = useState<Resume | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    const [resumeResult, profileResult, skillResult, workResult, eduResult, certResult] =
      await Promise.allSettled([
        api<{ items: Resume[] }>("/api/v1/resumes?is_master=true"),
        api<Profile>("/api/v1/users/me/profile"),
        api<{ items: Skill[] }>("/api/v1/users/me/skills"),
        api<{ items: WorkExperience[] }>("/api/v1/users/me/work-experience"),
        api<{ items: EducationItem[] }>("/api/v1/users/me/education"),
        api<{ items: CertificationItem[] }>("/api/v1/users/me/certifications"),
      ]);
    if (resumeResult.status === "fulfilled") {
      setResumes(resumeResult.value.items);
      const firstId = resumeResult.value.items[0]?.id;
      if (firstId) {
        api<ResumeVersionItem[]>(`/api/v1/resumes/${firstId}/versions`)
          .then(setVersions)
          .catch(() => {});
      } else {
        setVersions([]);
      }
    }
    if (profileResult.status === "fulfilled") setProfile(profileResult.value);
    if (skillResult.status === "fulfilled") setSkills(skillResult.value.items);
    if (workResult.status === "fulfilled") setExperience(workResult.value.items);
    if (eduResult.status === "fulfilled") setEducationList(eduResult.value.items);
    if (certResult.status === "fulfilled") setCertifications(certResult.value.items);
    const failure = [resumeResult, skillResult, workResult].find(
      (result) => result.status === "rejected",
    );
    if (failure && failure.status === "rejected") {
      const reason = failure.reason;
      if (!(reason instanceof ApiError && reason.status === 404)) {
        setError(reason instanceof ApiError ? reason.detail : "Could not load resume data.");
      }
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void load();
      if (typeof window !== "undefined") {
        const qJobId = new URLSearchParams(window.location.search).get("jobId");
        if (qJobId && /^\d+$/.test(qJobId)) {
          const parsedId = Number(qJobId);
          setOptimizeJobId(parsedId);
          api<{ title: string; job_description?: string | null }>(`/api/v1/jobs/${qJobId}`)
            .then((job) => {
              setOptimizeJob({
                title: job.title || "",
                description: (job.job_description || "").slice(0, 8000),
              });
              setOptimizeOpen(true);
            })
            .catch((err) => {
              setError(err instanceof ApiError ? err.detail : "Could not load selected job details for tailoring.");
            });
        }
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function uploadResume(event: React.FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("Choose a PDF, DOCX or TXT file first.");
      return;
    }
    setUploading(true);
    setError("");
    setNotice("");
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("title", file.name.replace(/\.[^.]+$/, "") || "Uploaded Resume");
      const uploaded = await api<Resume>(
        "/api/v1/resumes/upload",
        { method: "POST", body: form },
        120_000,
      );
      setNotice(
        `Parsed “${uploaded.title}”. Review the extracted employment history below and correct anything that is wrong.`,
      );
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      await load();
      setReviewResume(uploaded);
      setSectionsPreview(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Upload failed.");
    } finally {
      setUploading(false);
    }
  }

  async function saveProfile(event: React.FormEvent) {
    event.preventDefault();
    if (!profile.full_name.trim()) {
      setError("Full name is required by the profile schema.");
      return;
    }
    setSavingProfile(true);
    setError("");
    setNotice("");
    try {
      await api<Profile>("/api/v1/users/me/profile", {
        method: "PUT",
        body: JSON.stringify({
          ...profile,
          total_experience_years:
            profile.total_experience_years === null ||
            profile.total_experience_years === undefined ||
            (profile.total_experience_years as unknown as string) === ""
              ? null
              : Number(profile.total_experience_years),
          relevant_experience_years:
            profile.relevant_experience_years === null ||
            profile.relevant_experience_years === undefined ||
            (profile.relevant_experience_years as unknown as string) === ""
              ? null
              : Number(profile.relevant_experience_years),
        }),
      });
      setNotice("Profile saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Profile could not be saved.");
    } finally {
      setSavingProfile(false);
    }
  }

  async function addSkill(event: React.FormEvent) {
    event.preventDefault();
    if (!skillName.trim()) return;
    try {
      await api<Skill>("/api/v1/users/me/skills", {
        method: "POST",
        body: JSON.stringify({ name: skillName.trim(), proficiency: 3 }),
      });
      setSkillName("");
      const result = await api<{ items: Skill[] }>("/api/v1/users/me/skills");
      setSkills(result.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Skill could not be added.");
    }
  }

  async function removeSkill(id: number) {
    try {
      await api(`/api/v1/users/me/skills/${id}`, { method: "DELETE" });
      setSkills((current) => current.filter((skill) => skill.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Skill could not be removed.");
    }
  }

  async function addWork(event: React.FormEvent) {
    event.preventDefault();
    if (!work.company.trim() || !work.designation.trim()) {
      setError("Company and designation are required for work experience.");
      return;
    }
    try {
      await api<WorkExperience>("/api/v1/users/me/work-experience", {
        method: "POST",
        body: JSON.stringify({
          company: work.company.trim(),
          designation: work.designation.trim(),
          location: work.location || null,
          start_date: work.start_date || null,
          end_date: work.end_date || null,
        }),
      });
      setWork({ company: "", designation: "", location: "", start_date: "", end_date: "" });
      const result = await api<{ items: WorkExperience[] }>(
        "/api/v1/users/me/work-experience",
      );
      setExperience(result.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Work experience could not be added.");
    }
  }

  async function removeWork(id: number) {
    try {
      await api(`/api/v1/users/me/work-experience/${id}`, { method: "DELETE" });
      setExperience((current) => current.filter((item) => item.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Work experience could not be removed.");
    }
  }

  async function addEducation(event: React.FormEvent) {
    event.preventDefault();
    if (!edu.school.trim() || !edu.degree.trim()) {
      setError("School and degree are required.");
      return;
    }
    try {
      await api<EducationItem>("/api/v1/users/me/education", {
        method: "POST",
        body: JSON.stringify({
          school: edu.school.trim(),
          degree: edu.degree.trim(),
          field_of_study: edu.field_of_study || null,
          end_date: edu.end_date || null,
        }),
      });
      setEdu({ school: "", degree: "", field_of_study: "", end_date: "" });
      const result = await api<{ items: EducationItem[] }>("/api/v1/users/me/education");
      setEducationList(result.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Education could not be added.");
    }
  }

  async function removeEducation(id: number) {
    try {
      await api(`/api/v1/users/me/education/${id}`, { method: "DELETE" });
      setEducationList((current) => current.filter((item) => item.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Education could not be removed.");
    }
  }

  async function addCertification(event: React.FormEvent) {
    event.preventDefault();
    if (!cert.name.trim()) {
      setError("Certification name is required.");
      return;
    }
    try {
      await api<CertificationItem>("/api/v1/users/me/certifications", {
        method: "POST",
        body: JSON.stringify({
          name: cert.name.trim(),
          issuer: cert.issuer || null,
          issue_date: cert.issue_date || null,
        }),
      });
      setCert({ name: "", issuer: "", issue_date: "" });
      const result = await api<{ items: CertificationItem[] }>("/api/v1/users/me/certifications");
      setCertifications(result.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Certification could not be added.");
    }
  }

  async function removeCertification(id: number) {
    try {
      await api(`/api/v1/users/me/certifications/${id}`, { method: "DELETE" });
      setCertifications((current) => current.filter((item) => item.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Certification could not be removed.");
    }
  }

  async function inspectSections(resumeId: number) {
    try {
      const res = await api<{ extraction_method?: string; sections?: Record<string, unknown> }>(
        `/api/v1/resumes/${resumeId}/sections`,
      );
      setSectionsPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load extracted sections.");
    }
  }

  async function optimize() {
    const resume = resumes[0];
    if (!resume) {
      setError("Upload a resume before tailoring it.");
      return;
    }
    if (!optimizeJob.title.trim() || !optimizeJob.description.trim()) {
      setError("A target title and job description are required.");
      return;
    }
    setOptimizing(true);
    setError("");
    setOptimizeResult(null);
    try {
      const result = await api<OptimizeResult>(
        `/api/v1/resumes/${resume.id}/optimize`,
        {
          method: "POST",
          body: JSON.stringify({
            job_id: optimizeJobId ?? undefined,
            job_title: optimizeJob.title,
            job_description: optimizeJob.description,
            profile: {
              ...profile,
              skills: skills.map((skill) => skill.name),
            },
            hosted_consent: getHostedAIConsent(),
          }),
        },
        320_000,
      );
      setOptimizeResult(result);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "AI tailoring failed.");
    } finally {
      setOptimizing(false);
    }
  }

  async function saveTailoredVersion() {
    const resume = resumes[0];
    if (!resume || !optimizeResult) {
      setError("Generate a tailored draft before saving it.");
      return;
    }
    setSavingVersion(true);
    setError("");
    setNotice("");
    try {
      const payload = JSON.stringify(optimizeResult.optimized_sections);
      const version = await api<ResumeVersionItem>(
        `/api/v1/resumes/${resume.id}/generate-version`,
        {
          method: "POST",
          body: JSON.stringify({
            version_name: optimizeJob.title.trim()
              ? `Tailored: ${optimizeJob.title.trim()}`
              : "Tailored version",
            content: payload,
            content_json: payload,
            generated_from_job_id: optimizeJobId ?? undefined,
            keyword_coverage:
              optimizeResult.matched_skills.length +
                optimizeResult.missing_skills.length >
              0
                ? optimizeResult.matched_skills.length /
                  (optimizeResult.matched_skills.length +
                    optimizeResult.missing_skills.length)
                : undefined,
          }),
        },
      );
      setSavedVersionId(version.id);
      setNotice("Tailored version saved. You can compare it with your master résumé.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save the tailored version.");
    } finally {
      setSavingVersion(false);
    }
  }

  async function compareWithMaster(versionId: number) {
    const resume = resumes[0];
    if (!resume) return;
    setComparingVersionId(versionId);
    setError("");
    try {
      const result = await api<VersionComparison>(
        `/api/v1/resumes/${resume.id}/compare-version/${versionId}`,
      );
      setVersionComparison(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not compare this version.");
    } finally {
      setComparingVersionId(null);
    }
  }

  return (
    <>
      <PageHeader
        title="Resume studio"
        description="Upload, parse, correct and tailor. Extracted values are shown for review — nothing is silently treated as fact."
      />

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {notice}
        </div>
      ) : null}

      {loading ? (
        <Loading label="Loading resume data…" />
      ) : (
        <div className="grid gap-6 xl:grid-cols-2">
          <div className="space-y-6">
            {reviewResume ? (
              <ResumeReviewPanel
                resume={reviewResume}
                onClose={() => setReviewResume(null)}
                onNotice={(message) => setNotice(message)}
              />
            ) : null}
            <Card className="p-5">
              <div className="flex items-center gap-2">
                <Upload className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                <h2 className="font-semibold">Upload a resume</h2>
              </div>
              <p className="mt-1 text-sm text-slate-500">
                PDF, DOCX or TXT up to 10 MB. Files are stored under your user scope and
                parsed locally on the backend.
              </p>
              <form onSubmit={uploadResume} className="mt-4 space-y-3">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.docx,.txt"
                  onChange={(event) => setFile(event.target.files?.[0] || null)}
                  className="block w-full text-sm text-slate-600 file:mr-3 file:rounded-md file:border-0 file:bg-indigo-50 file:px-3 file:py-2 file:text-sm file:font-medium file:text-indigo-700"
                  aria-label="Resume file"
                />
                <button type="submit" disabled={uploading || !file} className={buttonPrimary}>
                  {uploading ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <Upload className="h-4 w-4" aria-hidden="true" />
                  )}
                  {uploading ? "Uploading and parsing…" : "Upload and parse"}
                </button>
              </form>

              <div className="mt-5 border-t border-slate-100 pt-4">
                <h3 className="text-sm font-medium text-slate-700">Stored resumes</h3>
                {resumes.length === 0 ? (
                  <p className="mt-2 text-sm text-slate-500">No resume uploaded yet.</p>
                ) : (
                  <ul className="mt-2 space-y-2">
                    {resumes.map((resume) => (
                      <li key={resume.id} className="flex items-center gap-3 rounded-lg border border-slate-200 p-2">
                        <FileText className="h-4 w-4 text-slate-400" aria-hidden="true" />
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm font-medium">{resume.title}</p>
                          <p className="text-xs text-slate-500">
                            {resume.file_type.toUpperCase()} · {resume.word_count ?? 0} words ·{" "}
                            {resume.created_at?.slice(0, 10) || "—"}
                          </p>
                        </div>
                        <Badge tone={resume.status === "ready" ? "green" : "amber"}>
                          {resume.status}
                        </Badge>
                        <button
                          type="button"
                          onClick={() => {
                            setReviewResume(resume);
                            setSectionsPreview(null);
                            window.scrollTo({ top: 0, behavior: "smooth" });
                          }}
                          className="rounded border border-slate-200 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-50"
                        >
                          Review
                        </button>
                        <button
                          type="button"
                          onClick={() => void inspectSections(resume.id)}
                          className="rounded border border-slate-200 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-50"
                        >
                          Raw sections
                        </button>
                        <button
                          type="button"
                          className="rounded p-1 text-slate-500 hover:bg-slate-100"
                          aria-label={`Download ${resume.title}`}
                          onClick={() => {
                            void downloadResume(
                              resume.id,
                              resume.title,
                              resume.file_type,
                            ).catch((err) =>
                              setError(err instanceof ApiError ? err.detail : "Download failed."),
                            );
                          }}
                        >
                          <Download className="h-4 w-4" aria-hidden="true" />
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                {sectionsPreview ? (
                  <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
                    <div className="flex items-center justify-between text-xs font-medium text-amber-900">
                      <span>
                        Extracted sections ({sectionsPreview.extraction_method || "heuristic"} — verify before saving)
                      </span>
                      <button type="button" onClick={() => setSectionsPreview(null)} className="underline">
                        Close
                      </button>
                    </div>
                    <pre className="jp-scrollbar mt-2 max-h-48 overflow-auto text-xs text-slate-700">
                      {JSON.stringify(sectionsPreview.sections || {}, null, 2)}
                    </pre>
                  </div>
                ) : null}
              </div>
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Profile</h2>
              <p className="mt-1 text-sm text-slate-500">
                These fields drive matching and the extension&apos;s autofill answers.
              </p>
              <form onSubmit={saveProfile} className="mt-4 grid gap-3 sm:grid-cols-2">
                <label className="block sm:col-span-2">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Full name</span>
                  <input
                    required
                    value={profile.full_name}
                    onChange={(event) => setProfile({ ...profile, full_name: event.target.value })}
                    className={inputClass}
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Email</span>
                  <input
                    type="email"
                    value={profile.email || ""}
                    onChange={(event) => setProfile({ ...profile, email: event.target.value })}
                    className={inputClass}
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Phone</span>
                  <input
                    value={profile.phone || ""}
                    onChange={(event) => setProfile({ ...profile, phone: event.target.value })}
                    className={inputClass}
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Location</span>
                  <input
                    value={profile.location || ""}
                    onChange={(event) => setProfile({ ...profile, location: event.target.value })}
                    className={inputClass}
                    placeholder="Delhi NCR, India"
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Headline</span>
                  <input
                    value={profile.headline || ""}
                    onChange={(event) => setProfile({ ...profile, headline: event.target.value })}
                    className={inputClass}
                    placeholder="Power BI Lead"
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Total years</span>
                  <input
                    type="number"
                    min={0}
                    max={60}
                    value={profile.total_experience_years ?? ""}
                    onChange={(event) =>
                      setProfile({ ...profile, total_experience_years: event.target.value ? Number(event.target.value) : null })
                    }
                    className={inputClass}
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Relevant years</span>
                  <input
                    type="number"
                    min={0}
                    max={60}
                    value={profile.relevant_experience_years ?? ""}
                    onChange={(event) =>
                      setProfile({ ...profile, relevant_experience_years: event.target.value ? Number(event.target.value) : null })
                    }
                    className={inputClass}
                  />
                </label>
                <label className="block sm:col-span-2">
                  <span className="mb-1 block text-sm font-medium text-slate-700">Summary</span>
                  <textarea
                    rows={4}
                    value={profile.bio_summary || ""}
                    onChange={(event) => setProfile({ ...profile, bio_summary: event.target.value })}
                    className={inputClass}
                  />
                </label>
                <div className="sm:col-span-2">
                  <button type="submit" disabled={savingProfile} className={buttonPrimary}>
                    {savingProfile ? "Saving…" : "Save profile"}
                  </button>
                </div>
              </form>
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Skills</h2>
              <form onSubmit={addSkill} className="mt-3 flex gap-2">
                <input
                  value={skillName}
                  onChange={(event) => setSkillName(event.target.value)}
                  className={inputClass}
                  placeholder="Add a skill"
                  aria-label="Skill name"
                />
                <button type="submit" className={buttonSecondary}>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Add
                </button>
              </form>
              {skills.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">No skills recorded yet.</p>
              ) : (
                <ul className="mt-3 flex flex-wrap gap-2">
                  {skills.map((skill) => (
                    <li key={skill.id} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-1 text-xs">
                      {skill.name}
                      <button
                        type="button"
                        onClick={() => void removeSkill(skill.id)}
                        className="text-slate-400 hover:text-rose-600"
                        aria-label={`Remove ${skill.name}`}
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          <div className="space-y-6">
            <Card className="p-5">
              <h2 className="font-semibold">Work experience</h2>
              <form onSubmit={addWork} className="mt-3 grid gap-3 sm:grid-cols-2">
                <input
                  className={inputClass}
                  placeholder="Company"
                  value={work.company}
                  onChange={(event) => setWork({ ...work, company: event.target.value })}
                  aria-label="Company"
                />
                <input
                  className={inputClass}
                  placeholder="Designation"
                  value={work.designation}
                  onChange={(event) => setWork({ ...work, designation: event.target.value })}
                  aria-label="Designation"
                />
                <input
                  className={inputClass}
                  placeholder="Location"
                  value={work.location}
                  onChange={(event) => setWork({ ...work, location: event.target.value })}
                  aria-label="Work location"
                />
                <input
                  type="date"
                  className={inputClass}
                  value={work.start_date}
                  onChange={(event) => setWork({ ...work, start_date: event.target.value })}
                  aria-label="Start date"
                />
                <input
                  type="date"
                  className={inputClass}
                  value={work.end_date}
                  onChange={(event) => setWork({ ...work, end_date: event.target.value })}
                  aria-label="End date"
                />
                <button type="submit" className={buttonSecondary}>
                  <Plus className="h-4 w-4" aria-hidden="true" /> Add experience
                </button>
              </form>
              {experience.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">No work history yet.</p>
              ) : (
                <ul className="mt-3 space-y-2">
                  {experience.map((item) => (
                    <li key={item.id} className="flex items-start justify-between gap-2 rounded-lg border border-slate-200 p-2 text-sm">
                      <div>
                        <p className="font-medium">{item.designation}</p>
                        <p className="text-xs text-slate-500">
                          {item.company} · {item.location || "Not provided"}
                          {item.start_date ? ` · ${item.start_date} – ${item.end_date || "Present"}` : ""}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => void removeWork(item.id)}
                        className="text-slate-400 hover:text-rose-600"
                        aria-label={`Remove ${item.designation}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Education &amp; certifications</h2>
              <form onSubmit={addEducation} className="mt-3 grid gap-2 sm:grid-cols-2">
                <input
                  className={inputClass}
                  placeholder="School / University"
                  value={edu.school}
                  onChange={(e) => setEdu({ ...edu, school: e.target.value })}
                  aria-label="School"
                />
                <input
                  className={inputClass}
                  placeholder="Degree (e.g. B.Tech)"
                  value={edu.degree}
                  onChange={(e) => setEdu({ ...edu, degree: e.target.value })}
                  aria-label="Degree"
                />
                <input
                  className={inputClass}
                  placeholder="Field of study"
                  value={edu.field_of_study}
                  onChange={(e) => setEdu({ ...edu, field_of_study: e.target.value })}
                  aria-label="Field of study"
                />
                <button type="submit" className={buttonSecondary}>
                  <Plus className="h-4 w-4" aria-hidden="true" /> Add education
                </button>
              </form>
              {educationList.length ? (
                <ul className="mt-3 space-y-2">
                  {educationList.map((item) => (
                    <li key={item.id} className="flex items-center justify-between rounded-lg border border-slate-200 p-2 text-xs">
                      <span>
                        <strong>{item.degree}</strong> {item.field_of_study ? `(${item.field_of_study})` : ""} · {item.school}
                      </span>
                      <button
                        type="button"
                        onClick={() => void removeEducation(item.id)}
                        className="text-slate-400 hover:text-rose-600"
                        aria-label={`Remove ${item.degree}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              ) : null}

              <form onSubmit={addCertification} className="mt-4 grid gap-2 border-t border-slate-100 pt-4 sm:grid-cols-3">
                <input
                  className={inputClass}
                  placeholder="Certification name"
                  value={cert.name}
                  onChange={(e) => setCert({ ...cert, name: e.target.value })}
                  aria-label="Certification"
                />
                <input
                  className={inputClass}
                  placeholder="Issuer"
                  value={cert.issuer}
                  onChange={(e) => setCert({ ...cert, issuer: e.target.value })}
                  aria-label="Issuer"
                />
                <button type="submit" className={buttonSecondary}>
                  <Plus className="h-4 w-4" aria-hidden="true" /> Add cert
                </button>
              </form>
              {certifications.length ? (
                <ul className="mt-3 space-y-1">
                  {certifications.map((item) => (
                    <li key={item.id} className="flex items-center justify-between rounded border border-slate-200 px-2 py-1 text-xs">
                      <span>{item.name}{item.issuer ? ` · ${item.issuer}` : ""}</span>
                      <button
                        type="button"
                        onClick={() => void removeCertification(item.id)}
                        className="text-slate-400 hover:text-rose-600"
                        aria-label={`Remove ${item.name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              ) : null}
            </Card>

            <Card className="p-5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                  <h2 className="font-semibold">Tailor with AI</h2>
                </div>
                <button
                  type="button"
                  onClick={() => setOptimizeOpen((value) => !value)}
                  className="text-sm font-medium text-indigo-700 hover:underline"
                >
                  {optimizeOpen ? "Hide" : "Open"}
                </button>
              </div>
              <p className="mt-1 text-sm text-slate-500">
                Local Ollama by default. The first request loads the model and may take minutes.
              </p>
              {optimizeOpen ? (
                <div className="mt-4 space-y-3">
                  <input
                    className={inputClass}
                    placeholder="Target job title"
                    value={optimizeJob.title}
                    onChange={(event) => setOptimizeJob({ ...optimizeJob, title: event.target.value })}
                    aria-label="Target job title"
                  />
                  <textarea
                    rows={6}
                    className={inputClass}
                    placeholder="Paste the job description"
                    value={optimizeJob.description}
                    onChange={(event) => setOptimizeJob({ ...optimizeJob, description: event.target.value })}
                    aria-label="Target job description"
                  />
                  <button type="button" onClick={() => void optimize()} disabled={optimizing} className={buttonPrimary}>
                    {optimizing ? (
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <Sparkles className="h-4 w-4" aria-hidden="true" />
                    )}
                    {optimizing ? "Generating…" : "Generate tailored version"}
                  </button>
                </div>
              ) : null}

              {optimizeResult ? (
                <div className="mt-4 rounded-lg border border-slate-200 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={optimizeResult.provider === "template" ? "amber" : "green"}>
                      {optimizeResult.provider}
                    </Badge>
                    <span className="text-xs text-slate-500">
                      {optimizeResult.model || "no model"} ·{" "}
                      {optimizeResult.latency_seconds.toFixed(1)}s
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-slate-500">{optimizeResult.revision_notes}</p>
                  <pre className="jp-scrollbar mt-2 max-h-72 overflow-auto rounded bg-slate-50 p-2 text-xs text-slate-700">
                    {JSON.stringify(optimizeResult.optimized_sections, null, 2)}
                  </pre>
                  {optimizeResult.missing_skills.length ? (
                    <p className="mt-2 text-xs text-amber-700">
                      Missing: {optimizeResult.missing_skills.join(", ")}
                    </p>
                  ) : null}
                  <div className="mt-2 flex flex-wrap gap-3">
                    <a
                      href={`data:text/plain;charset=utf-8,${encodeURIComponent(JSON.stringify(optimizeResult.optimized_sections, null, 2))}`}
                      download={`tailored-resume-${optimizeJob.title.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "draft"}.json`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-indigo-700 hover:underline"
                    >
                      <Download className="h-3 w-3" aria-hidden="true" />
                      Download tailored JSON
                    </a>
                    <a
                      href={`data:text/plain;charset=utf-8,${encodeURIComponent(
                        Object.entries(optimizeResult.optimized_sections)
                          .map(([k, v]) => {
                            const header = k.replace(/_/g, " ").toUpperCase();
                            if (typeof v === "string") return `${header}\n${v}`;
                            if (Array.isArray(v)) {
                              const lines = v.map((item) =>
                                typeof item === "string"
                                  ? `- ${item}`
                                  : typeof item === "object" && item !== null
                                    ? `- ${Object.values(item as Record<string, unknown>).filter(Boolean).join(" | ")}`
                                    : `- ${String(item)}`,
                              );
                              return `${header}\n${lines.join("\n")}`;
                            }
                            if (typeof v === "object" && v !== null) {
                              const lines = Object.entries(v as Record<string, unknown>).map(
                                ([subKey, subVal]) => `${subKey}: ${String(subVal ?? "")}`,
                              );
                              return `${header}\n${lines.join("\n")}`;
                            }
                            return `${header}\n${String(v ?? "")}`;
                          })
                          .join("\n\n"),
                      )}`}
                      download={`tailored-resume-${optimizeJob.title.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "draft"}.txt`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-indigo-700 hover:underline"
                    >
                      <Download className="h-3 w-3" aria-hidden="true" />
                      Download ATS .txt
                    </a>
                    <button
                      type="button"
                      onClick={() => void saveTailoredVersion()}
                      disabled={savingVersion}
                      className="inline-flex items-center gap-1 text-xs font-medium text-indigo-700 hover:underline disabled:opacity-50"
                    >
                      <Save className="h-3 w-3" aria-hidden="true" />
                      {savingVersion
                        ? "Saving…"
                        : savedVersionId
                          ? "Save as another version"
                          : "Save as tailored version"}
                    </button>
                  </div>
                </div>
              ) : null}

              {versions.length ? (
                <div className="mt-4 border-t border-slate-100 pt-3">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Saved tailored versions ({versions.length})
                  </h3>
                  <ul className="mt-2 space-y-1.5">
                    {versions.slice(0, 5).map((v) => (
                      <li key={v.id} className="flex items-center justify-between rounded border border-slate-200 px-2 py-1.5 text-xs">
                        <span className="flex items-center gap-2 truncate font-medium text-indigo-700 hover:underline">
                          <button
                            type="button"
                            onClick={() =>
                              void downloadAuthenticatedFile(
                                `/api/v1/resumes/${resumes[0]?.id || v.resume_id}/versions/${v.id}/download`,
                                `resume-version-${v.id}.md`,
                              ).catch((err) =>
                                setError(err instanceof ApiError ? err.detail : "Version download failed."),
                              )
                            }
                          >
                            Download
                          </button>
                          <span aria-hidden="true" className="text-slate-300">
                            |
                          </span>
                          <button
                            type="button"
                            disabled={comparingVersionId === v.id}
                            onClick={() => void compareWithMaster(v.id)}
                            className="inline-flex items-center gap-1 disabled:opacity-50"
                          >
                            <GitCompare className="h-3 w-3" aria-hidden="true" />
                            {comparingVersionId === v.id ? "Comparing…" : "Compare with master"}
                          </button>
                        </span>
                      </li>
                    ))}
                  </ul>
                  {versionComparison ? (
                    <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={versionComparison.summary.warnings ? "amber" : "green"}>
                          {versionComparison.summary.sections_changed} section(s) changed
                        </Badge>
                        <span className="text-slate-500">
                          +{versionComparison.summary.added} · −{versionComparison.summary.removed} ·{" "}
                          {versionComparison.summary.warnings} warning(s)
                        </span>
                        <button
                          type="button"
                          onClick={() => setVersionComparison(null)}
                          className="ml-auto font-medium text-slate-600 hover:underline"
                        >
                          Dismiss
                        </button>
                      </div>
                      {versionComparison.warnings.length ? (
                        <ul className="mt-2 space-y-1 text-amber-800">
                          {versionComparison.warnings.slice(0, 8).map((w, index) => (
                            <li key={`${w.type}-${index}`}>⚠ {w.detail}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-2 text-slate-600">
                          No factual warnings: every employer, title, skill and number in this
                          version also appears in your master résumé.
                        </p>
                      )}
                      <p className="mt-2 text-slate-500">
                        {versionComparison.note ||
                          "Advisory review only — nothing is applied automatically."}
                      </p>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </Card>

            <Card className="p-5">
              <h2 className="font-semibold">Privacy</h2>
              <p className="mt-1 text-sm text-slate-500">
                With local Ollama, resume text never leaves this computer. A hosted
                provider is used only when an administrator explicitly configures one.
              </p>
            </Card>
          </div>
        </div>
      )}

      {!loading && resumes.length === 0 ? (
        <div className="mt-6">
          <EmptyState
            title="No master resume"
            description="Upload a synthetic or personal resume you consent to process. The parser extracts sections for review; it never invents experience."
          />
        </div>
      ) : null}
    </>
  );
}

export default function ResumePage() {
  return (
    <AppShell>
      <ResumeContent />
    </AppShell>
  );
}

async function downloadResume(id: number, title: string, fileType: string) {
  await downloadAuthenticatedFile(`/api/v1/resumes/${id}/download`, `${title}.${fileType}`);
}
