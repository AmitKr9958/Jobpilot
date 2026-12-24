/**
 * Screening Answer Library — manage reusable AI-generated and user-approved answers.
 */

import { generateWithRouter, type Task } from "./ai-router";
import { getProfileForAutofill } from "./profile-manager";

export interface AnswerEntry {
  id: string;
  question: string;
  normalizedQuestion: string;
  answer: string;
  tags: string[];
  category: "experience" | "skills" | "motivation" | "behavioral" | "technical" | "leadership" | "salary" | "availability" | "other";
  confidence: number;
  source: "ai-generated" | "user-written" | "edited" | "imported";
  approvedAt: string;
  lastUsed: string | null;
  usageCount: number;
  jobContext?: {
    title: string;
    company: string;
  };
}

const ANSWER_LIBRARY_KEY = "answer_library";

const CATEGORY_KEYWORDS: Record<string, string[]> = {
  experience: ["experience", "background", "worked", "project", "role", "responsibility", "achievement", "accomplish"],
  skills: ["skill", "technology", "tool", "framework", "language", "proficient", "expertise", "knowledge"],
  motivation: ["why", "interested", "passion", "motivat", "want to work", "career goal", "aspire"],
  behavioral: ["challenge", "conflict", "difficult", "failure", "mistake", "pressure", "deadline", "team", "lead", "decision"],
  technical: ["implement", "architecture", "design", "algorithm", "optimize", "debug", "scale", "performance", "security"],
  leadership: ["lead", "manage", "mentor", "team", "hire", "strategy", "vision", "initiative", "drive"],
  salary: ["salary", "compensation", "pay", "ctc", "expected", "package", "benefits"],
  availability: ["notice", "start", "available", "join", "relocate", "relocation", "remote", "hybrid", "onsite"],
};

const ANSWER_TEMPLATES: Record<string, string> = {
  experience:
    "I have {years} years of experience in {domain}, most recently as a {title} at {company} where I {key_achievement}. My expertise includes {skills}.",
  skills:
    "I'm proficient in {skills}. In my recent role, I used {primary_skill} to {achievement}. I also have experience with {secondary_skills}.",
  motivation:
    "I'm drawn to {company} because of {reason}. The {role} aligns with my goal to {career_goal}, and I'm excited about {specific_aspect}.",
  behavioral:
    "In a previous role, I faced {situation}. I {action} which resulted in {result}. This taught me {lesson}.",
  technical:
    "When building {project}, I used {tech_stack} to {objective}. The key challenge was {challenge} and I solved it by {solution}.",
  leadership:
    "I led a team of {size} to {objective}. My approach was to {approach}. The outcome was {result}.",
  salary:
    "Based on my {years} years of experience and the market rate for this role, I'm looking for a package in the range of {range}. I'm open to discussing the total compensation including benefits.",
  availability:
    "My notice period is {notice}. I'm {relocation} for relocation and prefer {remote_preference} work arrangement.",
};

/** Normalize question for matching */
export function normalizeQuestion(question: string): string {
  return question
    .toLowerCase()
    .replace(/[?!,.]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/** Categorize a screening question */
export function categorizeQuestion(question: string): AnswerEntry["category"] {
  const lower = question.toLowerCase();
  let bestCategory: AnswerEntry["category"] = "other";
  let bestScore = 0;

  for (const [category, keywords] of Object.entries(CATEGORY_KEYWORDS)) {
    const score = keywords.filter((k) => lower.includes(k)).length;
    if (score > bestScore) {
      bestScore = score;
      bestCategory = category as AnswerEntry["category"];
    }
  }

  return bestCategory;
}

/** Generate an answer using AI with profile context */
export async function generateAnswer(
  question: string,
  jobContext?: { title: string; company: string; description?: string }
): Promise<{ answer: string; confidence: number }> {
  const profile = await getProfileForAutofill();
  const category = categorizeQuestion(question);

  const prompt = `Generate a concise, professional screening answer for a ${jobContext?.title || "target"} role at ${jobContext?.company || "the company"}.

Question: "${question}"
Category: ${category}

Candidate Profile:
- Role: ${profile.currentDesignation}
- Company: ${profile.currentCompany}
- Experience: ${profile.totalExperience} years total, ${profile.relevantExperience} years relevant
- Key Skills: ${profile.technicalSkills}
- Tools: ${profile.tools}
- Location: ${profile.location}
- Notice Period: ${profile.noticePeriod}
- Work Authorization: ${profile.workAuthorization}
- Expected Salary: ${profile.expectedSalary}
- Remote Preference: ${profile.remotePreference}

Requirements:
- 2-4 sentences, professional tone
- Use specific details from the profile
- Address the question directly
- No generic filler
- If asking about salary, give a range based on expected salary
- If asking about relocation/availability, use profile preferences

Return ONLY the answer, no intro/outro.`;

  const result = await generateWithRouter(
    "screening_answer",
    prompt,
    "",
    { temperature: 0.3, maxTokens: 400 }
  );
  return {
    answer: result.content.trim(),
    confidence: 0.8,
  };
}

/** Get all stored answers */
export async function getAnswerLibrary(): Promise<AnswerEntry[]> {
  const { getStorage, setStorage } = await import("./storage");
  return (await getStorage(ANSWER_LIBRARY_KEY, [])) as AnswerEntry[];
}

/** Save answer library */
async function saveAnswerLibrary(library: AnswerEntry[]): Promise<void> {
  const { setStorage } = await import("./storage");
  await setStorage(ANSWER_LIBRARY_KEY, library);
}

/** Add or update an answer */
export async function upsertAnswer(
  question: string,
  answer: string,
  options: Partial<Pick<AnswerEntry, "tags" | "category" | "source" | "jobContext">> = {}
): Promise<AnswerEntry> {
  const library = await getAnswerLibrary();
  const normalized = normalizeQuestion(question);
  const category = options.category || categorizeQuestion(question);

  let existing = library.find((a) => a.normalizedQuestion === normalized);

  if (existing) {
    existing.answer = answer;
    existing.tags = options.tags || existing.tags;
    existing.category = category;
    existing.source = options.source || "edited";
    existing.lastUsed = new Date().toISOString();
    existing.usageCount++;
    if (options.jobContext) existing.jobContext = options.jobContext;
  } else {
    existing = {
      id: crypto.randomUUID(),
      question,
      normalizedQuestion: normalized,
      answer,
      tags: options.tags || [],
      category,
      confidence: 0.8,
      source: options.source || "user-written",
      approvedAt: new Date().toISOString(),
      lastUsed: new Date().toISOString(),
      usageCount: 1,
      jobContext: options.jobContext,
    };
    library.unshift(existing);
  }

  await saveAnswerLibrary(library);
  return existing;
}

/** Approve an AI-generated answer */
export async function approveAnswer(
  question: string,
  answer: string,
  jobContext?: { title: string; company: string }
): Promise<AnswerEntry> {
  return upsertAnswer(question, answer, {
    source: "ai-generated",
    category: categorizeQuestion(question),
    jobContext,
  });
}

/** Find matching answer for a question */
export async function findAnswer(question: string): Promise<AnswerEntry | null> {
  const library = await getAnswerLibrary();
  const normalized = normalizeQuestion(question);

  // Exact match
  let match = library.find((a) => a.normalizedQuestion === normalized);
  if (match) {
    match.lastUsed = new Date().toISOString();
    match.usageCount++;
    await saveAnswerLibrary(library);
    return match;
  }

  // Fuzzy match by category and keyword overlap
  const category = categorizeQuestion(question);
  const qWords = normalized.split(/\s+/).filter((w) => w.length > 3);

  const candidates = library.filter((a) => a.category === category);
  for (const a of candidates) {
    const aWords = a.normalizedQuestion.split(/\s+/).filter((w) => w.length > 3);
    const overlap = qWords.filter((w) => aWords.includes(w)).length;
    if (overlap >= Math.min(3, qWords.length * 0.5)) {
      a.lastUsed = new Date().toISOString();
      a.usageCount++;
      await saveAnswerLibrary(library);
      return a;
    }
  }

  // Cross-category fallback
  for (const a of library) {
    const aWords = a.normalizedQuestion.split(/\s+/).filter((w) => w.length > 3);
    const overlap = qWords.filter((w) => aWords.includes(w)).length;
    if (overlap >= Math.min(4, qWords.length * 0.6)) {
      a.lastUsed = new Date().toISOString();
      a.usageCount++;
      await saveAnswerLibrary(library);
      return a;
    }
  }

  return null;
}

/** Get suggested answer (from library or generate new) */
export async function getSuggestedAnswer(
  question: string,
  jobContext?: { title: string; company: string; description?: string }
): Promise<{ answer: string; source: "library" | "ai-generated"; confidence: number; entry?: AnswerEntry }> {
  // Check library first
  const existing = await findAnswer(question);
  if (existing) {
    return {
      answer: existing.answer,
      source: "library",
      confidence: existing.confidence,
      entry: existing,
    };
  }

  // Generate new
  const generated = await generateAnswer(question, jobContext);
  const saved = await approveAnswer(question, generated.answer, jobContext);

  return {
    answer: generated.answer,
    source: "ai-generated",
    confidence: generated.confidence,
    entry: saved,
  };
}

/** Edit and re-approve an answer */
export async function editAnswer(id: string, newAnswer: string): Promise<AnswerEntry | null> {
  const library = await getAnswerLibrary();
  const idx = library.findIndex((a) => a.id === id);
  if (idx === -1) return null;

  library[idx].answer = newAnswer;
  library[idx].source = "edited";
  library[idx].approvedAt = new Date().toISOString();
  await saveAnswerLibrary(library);
  return library[idx];
}

/** Delete an answer */
export async function deleteAnswer(id: string): Promise<void> {
  const library = await getAnswerLibrary();
  const filtered = library.filter((a) => a.id !== id);
  await saveAnswerLibrary(filtered);
}

/** Get answers by category */
export async function getAnswersByCategory(category: AnswerEntry["category"]): Promise<AnswerEntry[]> {
  const library = await getAnswerLibrary();
  return library.filter((a) => a.category === category);
}

/** Export answer library */
export async function exportAnswerLibrary(): Promise<string> {
  const library = await getAnswerLibrary();
  return JSON.stringify(library, null, 2);
}

/** Import answer library */
export async function importAnswerLibrary(json: string): Promise<void> {
  const imported = JSON.parse(json);
  if (!Array.isArray(imported)) throw new Error("Invalid format");
  await saveAnswerLibrary(imported);
}

/** Get answer statistics */
export async function getAnswerStats(): Promise<{
  total: number;
  byCategory: Record<string, number>;
  bySource: Record<string, number>;
  totalUsage: number;
}> {
  const library = await getAnswerLibrary();
  const byCategory: Record<string, number> = {};
  const bySource: Record<string, number> = {};

  for (const a of library) {
    byCategory[a.category] = (byCategory[a.category] || 0) + 1;
    bySource[a.source] = (bySource[a.source] || 0) + 1;
  }

  return {
    total: library.length,
    byCategory,
    bySource,
    totalUsage: library.reduce((sum, a) => sum + a.usageCount, 0),
  };
}