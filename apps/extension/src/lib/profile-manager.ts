/**
 * Candidate Profile Manager — central profile CRUD, secure local caching.
 */

import { getStorage, setStorage, STORAGE_KEYS } from "./storage";

export interface CandidateProfile {
  id: string;
  personal: PersonalInfo;
  contact: ContactInfo;
  professionalSummary: string;
  experience: WorkExperience[];
  education: EducationEntry[];
  skills: SkillEntry[];
  certifications: Certification[];
  projects: ProjectEntry[];
  achievements: Achievement[];
  preferences: JobPreferences;
  approvedAnswers: ApprovedAnswer[];
  resumes: ResumeMetadata[];
  createdAt: string;
  updatedAt: string;
}

export interface PersonalInfo {
  firstName: string;
  lastName: string;
  headline: string; // e.g., "Senior Data Analyst"
  location: string;
  willingToRelocate: boolean;
  workAuthorization: string;
  noticePeriod: string;
  expectedSalary: string;
  currency: string;
}

export interface ContactInfo {
  email: string;
  phone: string;
  linkedin: string;
  github: string;
  portfolio: string;
}

export interface WorkExperience {
  id: string;
  title: string;
  company: string;
  location: string;
  startDate: string; // YYYY-MM
  endDate: string; // YYYY-MM or "Present"
  description: string[];
  technologies: string[];
  achievements: string[];
  isCurrent: boolean;
}

export interface EducationEntry {
  id: string;
  degree: string;
  field: string;
  institution: string;
  location: string;
  graduationDate: string; // YYYY-MM
  gpa?: string;
  honors?: string;
}

export interface SkillEntry {
  id: string;
  name: string;
  category: "technical" | "tools" | "soft" | "languages" | "frameworks" | "databases" | "cloud" | "other";
  proficiency: "beginner" | "intermediate" | "advanced" | "expert";
  yearsExperience?: number;
}

export interface Certification {
  id: string;
  name: string;
  issuer: string;
  dateEarned: string; // YYYY-MM
  expiryDate?: string;
  credentialId?: string;
  url?: string;
}

export interface ProjectEntry {
  id: string;
  name: string;
  description: string;
  technologies: string[];
  link?: string;
  startDate?: string;
  endDate?: string;
}

export interface Achievement {
  id: string;
  title: string;
  description: string;
  date: string;
  issuer?: string;
}

export interface JobPreferences {
  targetRoles: string[];
  targetLocations: string[];
  remotePreference: "remote" | "hybrid" | "onsite" | "any";
  employmentTypes: ("full-time" | "contract" | "part-time" | "internship")[];
  minSalary: number;
  maxSalary: number;
  currency: string;
  industries: string[];
  companySizes: ("startup" | "mid" | "large" | "enterprise")[];
}

export interface ApprovedAnswer {
  id: string;
  question: string;
  answer: string;
  tags: string[];
  approvedAt: string;
  usageCount: number;
  source: "ai-generated" | "user-written" | "edited";
}

export interface ResumeMetadata {
  id: string;
  title: string;
  isMaster: boolean;
  jobContext?: {
    title: string;
    company: string;
  };
  atsScore?: number;
  missingKeywords?: string[];
  createdAt: string;
  fileName?: string;
  fileType?: "pdf" | "docx" | "generated";
}

const PROFILE_KEY = "candidate_profile";

export const DEFAULT_PROFILE: CandidateProfile = {
  id: crypto.randomUUID(),
  personal: {
    firstName: "",
    lastName: "",
    headline: "",
    location: "",
    willingToRelocate: false,
    workAuthorization: "",
    noticePeriod: "",
    expectedSalary: "",
    currency: "INR",
  },
  contact: {
    email: "",
    phone: "",
    linkedin: "",
    github: "",
    portfolio: "",
  },
  professionalSummary: "",
  experience: [],
  education: [],
  skills: [],
  certifications: [],
  projects: [],
  achievements: [],
  preferences: {
    targetRoles: [],
    targetLocations: [],
    remotePreference: "any",
    employmentTypes: ["full-time"],
    minSalary: 0,
    maxSalary: 0,
    currency: "INR",
    industries: [],
    companySizes: [],
  },
  approvedAnswers: [],
  resumes: [],
  createdAt: new Date().toISOString(),
  updatedAt: new Date().toISOString(),
};

/** Get the candidate profile */
export async function getProfile(): Promise<CandidateProfile> {
  const profile = await getStorage(PROFILE_KEY, null);
  if (!profile) return DEFAULT_PROFILE;
  const nonNullProfile: Record<string, unknown> = profile as Record<string, unknown>;
  return { ...DEFAULT_PROFILE, ...nonNullProfile };
}

/** Save the candidate profile */
export async function saveProfile(profile: CandidateProfile): Promise<void> {
  const updated = { ...profile, updatedAt: new Date().toISOString() };
  await setStorage(PROFILE_KEY, updated);
}

/** Update a specific section of the profile */
export async function updateProfileSection<K extends keyof CandidateProfile>(
  section: K,
  value: CandidateProfile[K]
): Promise<CandidateProfile> {
  const profile = await getProfile();
  (profile as any)[section] = value;
  profile.updatedAt = new Date().toISOString();
  await saveProfile(profile);
  return profile;
}

/** Add work experience */
export async function addExperience(exp: Omit<WorkExperience, "id">): Promise<WorkExperience> {
  const profile = await getProfile();
  const newExp: WorkExperience = { ...exp, id: crypto.randomUUID() };
  profile.experience.unshift(newExp); // Most recent first
  await saveProfile(profile);
  return newExp;
}

/** Update work experience */
export async function updateExperience(id: string, updates: Partial<WorkExperience>): Promise<WorkExperience | null> {
  const profile = await getProfile();
  const idx = profile.experience.findIndex((e) => e.id === id);
  if (idx === -1) return null;
  profile.experience[idx] = { ...profile.experience[idx], ...updates };
  await saveProfile(profile);
  return profile.experience[idx];
}

/** Remove work experience */
export async function removeExperience(id: string): Promise<void> {
  const profile = await getProfile();
  profile.experience = profile.experience.filter((e) => e.id !== id);
  await saveProfile(profile);
}

/** Add education */
export async function addEducation(edu: Omit<EducationEntry, "id">): Promise<EducationEntry> {
  const profile = await getProfile();
  const newEdu: EducationEntry = { ...edu, id: crypto.randomUUID() };
  profile.education.unshift(newEdu);
  await saveProfile(profile);
  return newEdu;
}

/** Add skill */
export async function addSkill(skill: Omit<SkillEntry, "id">): Promise<SkillEntry> {
  const profile = await getProfile();
  const newSkill: SkillEntry = { ...skill, id: crypto.randomUUID() };
  profile.skills.push(newSkill);
  await saveProfile(profile);
  return newSkill;
}

/** Add certification */
export async function addCertification(cert: Omit<Certification, "id">): Promise<Certification> {
  const profile = await getProfile();
  const newCert: Certification = { ...cert, id: crypto.randomUUID() };
  profile.certifications.unshift(newCert);
  await saveProfile(profile);
  return newCert;
}

/** Add project */
export async function addProject(project: Omit<ProjectEntry, "id">): Promise<ProjectEntry> {
  const profile = await getProfile();
  const newProject: ProjectEntry = { ...project, id: crypto.randomUUID() };
  profile.projects.unshift(newProject);
  await saveProfile(profile);
  return newProject;
}

/** Add achievement */
export async function addAchievement(achievement: Omit<Achievement, "id">): Promise<Achievement> {
  const profile = await getProfile();
  const newAchievement: Achievement = { ...achievement, id: crypto.randomUUID() };
  profile.achievements.unshift(newAchievement);
  await saveProfile(profile);
  return newAchievement;
}

/** Add approved answer to library */
export async function addApprovedAnswer(
  question: string,
  answer: string,
  tags: string[] = [],
  source: ApprovedAnswer["source"] = "user-written"
): Promise<ApprovedAnswer> {
  const profile = await getProfile();
  const newAnswer: ApprovedAnswer = {
    id: crypto.randomUUID(),
    question,
    answer,
    tags,
    approvedAt: new Date().toISOString(),
    usageCount: 0,
    source,
  };
  profile.approvedAnswers.unshift(newAnswer);
  await saveProfile(profile);
  return newAnswer;
}

/** Find matching approved answer for a question */
export async function findApprovedAnswer(question: string): Promise<ApprovedAnswer | null> {
  const profile = await getProfile();
  const lowerQ = question.toLowerCase();

  // Exact match first
  let match = profile.approvedAnswers.find((a) => a.question.toLowerCase() === lowerQ);
  if (match) return match;

  // Fuzzy match by tags/keywords
  const qWords = lowerQ.split(/\s+/).filter((w) => w.length > 3);
  for (const a of profile.approvedAnswers) {
    const aWords = a.question.toLowerCase().split(/\s+/).filter((w) => w.length > 3);
    const overlap = qWords.filter((w) => aWords.includes(w)).length;
    if (overlap >= Math.min(3, qWords.length * 0.5)) {
      return a;
    }
  }

  return null;
}

/** Increment answer usage count */
export async function incrementAnswerUsage(id: string): Promise<void> {
  const profile = await getProfile();
  const ans = profile.approvedAnswers.find((a) => a.id === id);
  if (ans) {
    ans.usageCount++;
    await saveProfile(profile);
  }
}

/** Add resume metadata */
export async function addResumeMetadata(meta: Omit<ResumeMetadata, "id">): Promise<ResumeMetadata> {
  const profile = await getProfile();
  const newMeta: ResumeMetadata = { ...meta, id: crypto.randomUUID() };
  profile.resumes.unshift(newMeta);
  await saveProfile(profile);
  return newMeta;
}

/** Update resume metadata */
export async function updateResumeMetadata(id: string, updates: Partial<ResumeMetadata>): Promise<ResumeMetadata | null> {
  const profile = await getProfile();
  const idx = profile.resumes.findIndex((r) => r.id === id);
  if (idx === -1) return null;
  profile.resumes[idx] = { ...profile.resumes[idx], ...updates };
  await saveProfile(profile);
  return profile.resumes[idx];
}

/** Get master resume */
export async function getMasterResume(): Promise<ResumeMetadata | null> {
  const profile = await getProfile();
  return profile.resumes.find((r) => r.isMaster) || profile.resumes[0] || null;
}

/** Export profile as JSON */
export async function exportProfile(): Promise<string> {
  const profile = await getProfile();
  return JSON.stringify(profile, null, 2);
}

/** Import profile from JSON */
export async function importProfile(json: string): Promise<CandidateProfile> {
  const imported = JSON.parse(json);
  // Validate required fields
  const profile = { ...DEFAULT_PROFILE, ...imported };
  profile.id = imported.id || crypto.randomUUID();
  profile.createdAt = imported.createdAt || new Date().toISOString();
  profile.updatedAt = new Date().toISOString();
  await saveProfile(profile);
  return profile;
}

/** Clear all profile data */
export async function clearProfile(): Promise<void> {
  await setStorage(PROFILE_KEY, DEFAULT_PROFILE);
}

/** Convert profile to flat object for autofill mapping */
export async function getProfileForAutofill(): Promise<Record<string, any>> {
  const profile = await getProfile();
  const currentExp = profile.experience.find((e) => e.isCurrent) || profile.experience[0];

  return {
    // Identity
    fullName: `${profile.personal.firstName} ${profile.personal.lastName}`.trim(),
    firstName: profile.personal.firstName,
    lastName: profile.personal.lastName,
    email: profile.contact.email,
    phone: profile.contact.phone,
    location: profile.personal.location,
    linkedInUrl: profile.contact.linkedin,
    portfolio: profile.contact.portfolio,
    github: profile.contact.github,

    // Professional
    currentDesignation: profile.personal.headline || currentExp?.title || "",
    currentCompany: currentExp?.company || "",
    totalExperience: calculateTotalExperience(profile.experience),
    relevantExperience: calculateRelevantExperience(profile.experience, profile.preferences.targetRoles),

    // Compensation
    expectedSalary: profile.personal.expectedSalary,
    noticePeriod: profile.personal.noticePeriod,
    workAuthorization: profile.personal.workAuthorization,

    // Education
    education: profile.education[0]?.degree || "",
    graduationYear: profile.education[0]?.graduationDate?.split("-")[0] || "",

    // Preferences
    willingToRelocate: profile.personal.willingToRelocate ? "Yes" : "No",
    remotePreference: profile.preferences.remotePreference,

    // Skills (comma-separated)
    technicalSkills: profile.skills.filter((s) => s.category === "technical").map((s) => s.name).join(", "),
    tools: profile.skills.filter((s) => s.category === "tools").map((s) => s.name).join(", "),
    softSkills: profile.skills.filter((s) => s.category === "soft").map((s) => s.name).join(", "),
  };
}

function calculateTotalExperience(experiences: WorkExperience[]): number {
  let totalMonths = 0;
  for (const exp of experiences) {
    const start = parseDate(exp.startDate);
    const end = exp.isCurrent ? new Date() : parseDate(exp.endDate);
    if (start && end) {
      totalMonths += (end.getFullYear() - start.getFullYear()) * 12 + (end.getMonth() - start.getMonth());
    }
  }
  return Math.round(totalMonths / 12);
}

function calculateRelevantExperience(experiences: WorkExperience[], targetRoles: string[]): number {
  if (targetRoles.length === 0) return calculateTotalExperience(experiences);
  const targetLower = targetRoles.map((r) => r.toLowerCase());
  let relevantMonths = 0;
  for (const exp of experiences) {
    if (targetLower.some((t) => exp.title.toLowerCase().includes(t))) {
      const start = parseDate(exp.startDate);
      const end = exp.isCurrent ? new Date() : parseDate(exp.endDate);
      if (start && end) {
        relevantMonths += (end.getFullYear() - start.getFullYear()) * 12 + (end.getMonth() - start.getMonth());
      }
    }
  }
  return Math.round(relevantMonths / 12);
}

function parseDate(dateStr: string): Date | null {
  if (!dateStr || dateStr.toLowerCase() === "present") return new Date();
  const match = dateStr.match(/(\d{4})-(\d{2})/);
  if (match) return new Date(parseInt(match[1]), parseInt(match[2]) - 1);
  return null;
}