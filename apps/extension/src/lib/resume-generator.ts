/**
 * Resume Generator — job-specific resume, cover letter, ATS keyword optimization.
 * Uses AI via the existing router for intelligent content generation.
 */

import { generateWithRouter, type Task } from "./ai-router";
import { parseResume, type ParsedResume, type ExperienceEntry } from "./resume-parser";
import { Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, BorderStyle } from "docx";

export interface JobContext {
  title: string;
  company: string;
  description: string;
  requiredSkills: string[];
  preferredSkills: string[];
  location?: string;
  salaryRange?: string;
}

export interface ResumeVersion {
  id: string;
  title: string;
  jobContext?: JobContext;
  content: OptimizedResumeContent;
  createdAt: string;
  atsScore?: number;
  missingKeywords?: string[];
}

export interface OptimizedResumeContent {
  header: ResumeHeader;
  professionalSummary: string;
  skills: CategorizedSkills;
  experience: OptimizedExperience[];
  education: EducationEntry[];
  certifications: string[];
  projects: ProjectEntry[];
}

export interface ResumeHeader {
  name: string;
  email: string;
  phone: string;
  location: string;
  linkedin: string;
  github?: string;
  portfolio?: string;
}

export interface CategorizedSkills {
  technical: string[];
  tools: string[];
  soft: string[];
  languages: string[];
  frameworks: string[];
  databases: string[];
  cloud: string[];
}

export interface OptimizedExperience {
  title: string;
  company: string;
  location: string;
  startDate: string;
  endDate: string;
  bullets: string[];
  technologies: string[];
  achievements: string[];
  matchedKeywords: string[];
}

export interface EducationEntry {
  degree: string;
  institution: string;
  location: string;
  graduationDate: string;
  gpa?: string;
}

export interface ProjectEntry {
  name: string;
  description: string;
  technologies: string[];
  link?: string;
}

export interface CoverLetter {
  content: string;
  tone: "professional" | "enthusiastic" | "concise";
  wordCount: number;
}

const SKILL_CATEGORIES: Record<string, string[]> = {
  technical: ["python", "java", "javascript", "typescript", "go", "rust", "c++", "c#", "ruby", "php"],
  tools: ["docker", "kubernetes", "terraform", "ansible", "jenkins", "gitlab", "github actions", "ci/cd", "git"],
  soft: ["leadership", "communication", "problem solving", "teamwork", "agile", "scrum", "mentoring"],
  languages: ["english", "spanish", "french", "german", "mandarin", "japanese"],
  frameworks: ["react", "angular", "vue", "next.js", "spring boot", "django", "fastapi", "express", ".net"],
  databases: ["postgresql", "mysql", "mongodb", "redis", "elasticsearch", "dynamodb", "snowflake", "bigquery"],
  cloud: ["aws", "azure", "gcp", "lambda", "ec2", "s3", "rds", "cloudformation", "cloudrun"],
};

/** Categorize skills from a flat list */
export function categorizeSkills(skills: string[]): CategorizedSkills {
  const result: CategorizedSkills = {
    technical: [],
    tools: [],
    soft: [],
    languages: [],
    frameworks: [],
    databases: [],
    cloud: [],
  };

  for (const skill of skills) {
    const lower = skill.toLowerCase();
    let categorized = false;

    for (const [category, keywords] of Object.entries(SKILL_CATEGORIES)) {
      if (keywords.some((k) => lower.includes(k))) {
        (result as any)[category].push(skill);
        categorized = true;
        break;
      }
    }

    if (!categorized) {
      // Heuristic fallback
      if (/\b(aws|azure|gcp|cloud)\b/i.test(lower)) result.cloud.push(skill);
      else if (/\b(sql|nosql|database|db)\b/i.test(lower)) result.databases.push(skill);
      else if (/\b(react|angular|vue|spring|django|express)\b/i.test(lower)) result.frameworks.push(skill);
      else if (/\b(python|java|javascript|typescript|go|rust)\b/i.test(lower)) result.technical.push(skill);
      else result.tools.push(skill);
    }
  }

  // Deduplicate
  for (const key of Object.keys(result)) {
    result[key as keyof CategorizedSkills] = Array.from(new Set(result[key as keyof CategorizedSkills]));
  }

  return result;
}

/** Extract keywords from job description */
export function extractJobKeywords(job: JobContext): { required: string[]; preferred: string[] } {
  const allSkills = [
    ...Object.values(SKILL_CATEGORIES).flat(),
    "power bi", "tableau", "looker", "databricks", "spark", "kafka", "airflow",
    "machine learning", "tensorflow", "pytorch", "pandas", "numpy",
    "rest api", "graphql", "microservices", "serverless", "event driven",
  ];

  const text = `${job.description} ${job.requiredSkills.join(" ")} ${job.preferredSkills.join(" ")}`.toLowerCase();

  const required = job.requiredSkills.filter((s) => text.includes(s.toLowerCase()));
  const preferred = job.preferredSkills.filter((s) => text.includes(s.toLowerCase()));

  // Also find skills mentioned in description
  for (const skill of allSkills) {
    if (text.includes(skill.toLowerCase())) {
      if (!required.includes(skill) && !preferred.includes(skill)) {
        // Heuristic: if in requirements section, mark required
        if (/require|must have|essential|mandatory/i.test(job.description)) {
          required.push(skill);
        } else {
          preferred.push(skill);
        }
      }
    }
  }

  return { required, preferred };
}

/** Calculate ATS keyword match score */
export function calculateATSScore(resume: ParsedResume, job: JobContext): { score: number; matched: string[]; missing: string[] } {
  const { required, preferred } = extractJobKeywords(job);
  const allKeywords = [...required, ...preferred];

  const resumeSkillsLower = new Set(resume.skills.map((s) => s.toLowerCase()));
  const resumeExpText = resume.experience.flatMap((e) => [e.title, ...e.description, ...e.technologies]).join(" ").toLowerCase();
  const resumeEduText = resume.education.map((e) => `${e.degree} ${e.institution}`).join(" ").toLowerCase();
  const fullResumeText = `${resume.rawText} ${resumeExpText} ${resumeEduText}`.toLowerCase();

  const matched = allKeywords.filter((k) =>
    resumeSkillsLower.has(k.toLowerCase()) || fullResumeText.includes(k.toLowerCase())
  );
  const missing = allKeywords.filter((k) => !matched.includes(k));

  // Weighted score: required skills count more
  const requiredMatched = required.filter((k) => matched.includes(k)).length;
  const requiredTotal = required.length || 1;
  const preferredMatched = preferred.filter((k) => matched.includes(k)).length;
  const preferredTotal = preferred.length || 1;

  const score = Math.round(
    (requiredMatched / requiredTotal) * 70 + (preferredMatched / preferredTotal) * 30
  );

  return { score: Math.min(100, score), matched, missing };
}

/** Generate job-specific professional summary using AI */
export async function generateProfessionalSummary(
  resume: ParsedResume,
  job: JobContext
): Promise<string> {
  const prompt = `Write a concise professional summary (3-4 lines) for a ${job.title} position at ${job.company}.

Candidate background:
- Current role: ${resume.experience[0]?.title || "N/A"} at ${resume.experience[0]?.company || "N/A"}
- Total experience: ${resume.experience.length} roles
- Key skills: ${resume.skills.slice(0, 10).join(", ")}
- Summary: ${resume.summary}

Job requirements:
- Title: ${job.title}
- Company: ${job.company}
- Key requirements: ${job.requiredSkills.slice(0, 8).join(", ")}
- Description: ${job.description.slice(0, 500)}

Write in first person, professional tone, highlighting relevant experience and skills. No buzzwords.`;

  const result = await generateWithRouter(
    "resume_optimization",
    prompt,
    "",
    { temperature: 0.3, maxTokens: 300 }
  );
  return result.content.trim();
}

/** Generate optimized experience bullets for a specific job */
export async function optimizeExperienceBullets(
  experience: ExperienceEntry[],
  job: JobContext
): Promise<OptimizedExperience[]> {
  const { required, preferred } = extractJobKeywords(job);
  const targetKeywords = [...required, ...preferred];

  const optimized: OptimizedExperience[] = [];

  for (const exp of experience) {
    const prompt = `Rewrite the following experience as 3-5 strong, quantified achievement bullets tailored for a ${job.title} role.

Original role: ${exp.title} at ${exp.company}
Dates: ${exp.startDate} - ${exp.endDate}
Description:
${exp.description.map((d) => "- " + d).join("\n")}
Technologies: ${exp.technologies.join(", ")}

Target keywords to incorporate naturally: ${targetKeywords.slice(0, 15).join(", ")}

Requirements:
- Start each bullet with a strong action verb
- Include metrics/quantified results where possible
- Naturally integrate target keywords
- Keep each bullet under 2 lines
- Professional, concise tone

Return ONLY the bullets, one per line, no intro/outro.`;

    const result = await generateWithRouter(
    "resume_optimization",
    prompt,
    "",
    { temperature: 0.3, maxTokens: 500 }
  );
    const bullets = result.content
      .split("\n")
      .map((b) => b.trim())
      .filter((b) => b.length > 0 && /^[•\-]/.test(b))
      .map((b) => b.replace(/^[•\-]\s*/, ""));

    const matched = targetKeywords.filter((k) =>
      bullets.some((b) => b.toLowerCase().includes(k.toLowerCase()))
    );

    optimized.push({
      title: exp.title,
      company: exp.company,
      location: exp.location,
      startDate: exp.startDate,
      endDate: exp.endDate,
      bullets,
      technologies: exp.technologies,
      achievements: exp.description.filter((d) => /\d+%|\$\d+|\d+x|\d+ years?/.test(d)),
      matchedKeywords: matched,
    });
  }

  return optimized;
}

/** Generate cover letter using AI */
export async function generateCoverLetter(
  resume: ParsedResume,
  job: JobContext,
  tone: "professional" | "enthusiastic" | "concise" = "professional"
): Promise<CoverLetter> {
  const toneInstructions = {
    professional: "Formal, polished, business-appropriate tone.",
    enthusiastic: "Energetic, passionate, shows genuine excitement about the role.",
    concise: "Brief, direct, gets straight to the point. Under 250 words.",
  };

  const prompt = `Write a ${tone} cover letter for a ${job.title} position at ${job.company}.

Candidate:
- Name: ${resume.contact.name || "[Your Name]"}
- Current: ${resume.experience[0]?.title || "Professional"} at ${resume.experience[0]?.company || "Current Company"}
- Key achievements: ${resume.experience[0]?.achievements.slice(0, 2).join("; ") || "Significant impact in previous roles"}
- Skills: ${resume.skills.slice(0, 8).join(", ")}

Job:
- Title: ${job.title}
- Company: ${job.company}
- Description: ${job.description.slice(0, 800)}
- Required: ${job.requiredSkills.slice(0, 5).join(", ")}

${toneInstructions[tone]}

Structure:
1. Opening: State the role and express interest
2. Body: 2-3 paragraphs connecting experience to requirements
3. Closing: Call to action, availability

No placeholders like [Company Name]. Use actual values.`;

  const result = await generateWithRouter(
    "cover_letter",
    prompt,
    "",
    { temperature: 0.4, maxTokens: tone === "concise" ? 400 : 800 }
  );
  const content = result.content.trim();
  const wordCount = content.split(/\s+/).length;

  return { content, tone, wordCount };
}

/** Export optimized resume to DOCX */
export async function exportResumeToDOCX(
  resume: OptimizedResumeContent,
  fileName = "resume.docx"
): Promise<Blob> {
  const doc = new Document({
    sections: [
      {
        properties: {},
        children: [
          // Header
          new Paragraph({
            alignment: AlignmentType.CENTER,
            children: [new TextRun({ text: resume.header.name, bold: true, size: 28 })],
          }),
          new Paragraph({
            alignment: AlignmentType.CENTER,
            children: [
              new TextRun({ text: `${resume.header.email} | ${resume.header.phone} | ${resume.header.location}`, size: 20 }),
            ],
          }),
          new Paragraph({
            alignment: AlignmentType.CENTER,
            children: [
              new TextRun({ text: resume.header.linkedin, size: 20, color: "0000EE", underline: {} }),
            ],
          }),

          // Professional Summary
          new Paragraph({ children: [new TextRun({ text: "PROFESSIONAL SUMMARY", bold: true, size: 22, color: "2F5496" })] }),
          new Paragraph({ children: [new TextRun({ text: resume.professionalSummary, size: 20 })] }),

          // Skills
          new Paragraph({ children: [new TextRun({ text: "TECHNICAL SKILLS", bold: true, size: 22, color: "2F5496" })] }),
          ...Object.entries(resume.skills).flatMap(([category, skills]) =>
            skills.length > 0
              ? [
                  new Paragraph({
                    children: [new TextRun({ text: category.toUpperCase(), bold: true, size: 20 })],
                  }),
                  new Paragraph({ children: [new TextRun({ text: skills.join(", "), size: 20 })] }),
                ]
              : []
          ),

          // Experience
          new Paragraph({ children: [new TextRun({ text: "PROFESSIONAL EXPERIENCE", bold: true, size: 22, color: "2F5496" })] }),
          ...resume.experience.flatMap((exp) => [
            new Paragraph({
              children: [
                new TextRun({ text: exp.title, bold: true, size: 20 }),
                new TextRun({ text: ` | ${exp.company}`, size: 20 }),
                new TextRun({ text: ` | ${exp.location}`, size: 20, color: "666666" }),
                new TextRun({ text: ` | ${exp.startDate} – ${exp.endDate}`, size: 20, color: "666666" }),
              ],
            }),
            ...exp.bullets.map((bullet) =>
              new Paragraph({
                children: [new TextRun({ text: "• " + bullet, size: 20 })],
                indent: { left: 720 },
              })
            ),
            new Paragraph({ children: [] }), // spacer
          ]),

          // Education
          new Paragraph({ children: [new TextRun({ text: "EDUCATION", bold: true, size: 22, color: "2F5496" })] }),
          ...resume.education.map((edu) =>
            new Paragraph({
              children: [
                new TextRun({ text: edu.degree, bold: true, size: 20 }),
                new TextRun({ text: `, ${edu.institution}`, size: 20 }),
                new TextRun({ text: ` (${edu.graduationDate})`, size: 20, color: "666666" }),
              ],
            })
          ),

          // Certifications
          ...(resume.certifications.length > 0
            ? [
                new Paragraph({ children: [new TextRun({ text: "CERTIFICATIONS", bold: true, size: 22, color: "2F5496" })] }),
                ...resume.certifications.map((c) =>
                  new Paragraph({ children: [new TextRun({ text: "• " + c, size: 20 })], indent: { left: 720 } })
                ),
              ]
            : []),

          // Projects
          ...(resume.projects.length > 0
            ? [
                new Paragraph({ children: [new TextRun({ text: "PROJECTS", bold: true, size: 22, color: "2F5496" })] }),
                ...resume.projects.map((p) => [
                  new Paragraph({
                    children: [new TextRun({ text: p.name, bold: true, size: 20 })],
                  }),
                  new Paragraph({ children: [new TextRun({ text: p.description, size: 20 })] }),
                  new Paragraph({ children: [new TextRun({ text: "Tech: " + p.technologies.join(", "), size: 18, color: "666666" })] }),
                ]).flat()
              ]
            : []),
        ],
      },
    ],
  });

  const blob = await Packer.toBlob(doc);
  return blob;
}

/** Generate complete job-specific resume */
export async function generateJobSpecificResume(
  masterResume: ParsedResume,
  job: JobContext
): Promise<ResumeVersion> {
  const [professionalSummary, optimizedExperience, atsResult, coverLetter] = await Promise.all([
    generateProfessionalSummary(masterResume, job),
    optimizeExperienceBullets(masterResume.experience, job),
    Promise.resolve(calculateATSScore(masterResume, job)),
    generateCoverLetter(masterResume, job),
  ]);

  const content: OptimizedResumeContent = {
    header: {
      name: masterResume.contact.name || "",
      email: masterResume.contact.email || "",
      phone: masterResume.contact.phone || "",
      location: masterResume.contact.location || "",
      linkedin: masterResume.contact.linkedin || "",
      github: masterResume.contact.github || "",
      portfolio: masterResume.contact.portfolio || "",
    },
    professionalSummary,
    skills: categorizeSkills(masterResume.skills),
    experience: optimizedExperience,
    education: masterResume.education,
    certifications: [], // Could extract from resume
    projects: [], // Could extract from resume
  };

  return {
    id: crypto.randomUUID(),
    title: `${job.title} at ${job.company}`,
    jobContext: job,
    content,
    createdAt: new Date().toISOString(),
    atsScore: atsResult.score,
    missingKeywords: atsResult.missing,
  };
}