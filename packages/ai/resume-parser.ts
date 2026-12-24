import pdfParse from "pdf-parse"
import { generateJSON } from "./gemini"

export interface ParsedResume {
  name?: string
  email?: string
  phone?: string
  location?: string
  linkedin?: string
  github?: string
  summary?: string
  skills: string[]
  experience: Array<{
    title: string
    company: string
    startDate: string
    endDate?: string
    description?: string
  }>
  education: Array<{
    degree: string
    school: string
    year?: string
  }>
  projects: Array<{
    name: string
    description?: string
    tech?: string[]
  }>
}

const RESUME_PROMPT = `Extract structured data from this resume text. Return ONLY valid JSON matching this exact schema:

{
  "name": "string or null",
  "email": "string or null",
  "phone": "string or null",
  "location": "string or null",
  "linkedin": "string or null",
  "github": "string or null",
  "summary": "string or null",
  "skills": ["string"],
  "experience": [{"title": "string", "company": "string", "startDate": "string", "endDate": "string or null", "description": "string or null"}],
  "education": [{"degree": "string", "school": "string", "year": "string or null"}],
  "projects": [{"name": "string", "description": "string or null", "tech": ["string"]}]
}

TEXT:
`

export async function parseResumeFromBuffer(buffer: Buffer): Promise<ParsedResume> {
  const data = await pdfParse(buffer)
  return parseResumeFromText(data.text)
}

export async function parseResumeFromText(text: string): Promise<ParsedResume> {
  const truncated = text.slice(0, 8000)
  const prompt = RESUME_PROMPT + truncated

  try {
    const result = await generateJSON<ParsedResume>(prompt)
    return {
      name: result.name || undefined,
      email: result.email || undefined,
      phone: result.phone || undefined,
      location: result.location || undefined,
      linkedin: result.linkedin || undefined,
      github: result.github || undefined,
      summary: result.summary || undefined,
      skills: Array.isArray(result.skills) ? result.skills : [],
      experience: Array.isArray(result.experience) ? result.experience : [],
      education: Array.isArray(result.education) ? result.education : [],
      projects: Array.isArray(result.projects) ? result.projects : [],
    }
  } catch {
    return fallbackParse(text)
  }
}

function fallbackParse(text: string): ParsedResume {
  const email = text.match(/[\w.+-]+@[\w-]+\.[\w.-]+/)?.[0]
  const phone = text.match(/[\+]?[(]?[\d]{1,3}[)]?[-\s.]?[\d]{3}[-\s.]?[\d]{4,6}/)?.[0]
  const linkedin = text.match(/linkedin\.com\/in\/[\w-]+/)?.[0]
  const github = text.match(/github\.com\/[\w-]+/)?.[0]

  const skillKeywords = [
    "React", "Next.js", "TypeScript", "JavaScript", "Node.js", "Python", "Go", "Rust",
    "PostgreSQL", "MongoDB", "Redis", "Docker", "Kubernetes", "AWS", "GCP", "Azure",
    "Tailwind", "CSS", "HTML", "GraphQL", "REST", "Git", "CI/CD", "Jest", "Cypress"
  ]
  const skills = skillKeywords.filter(s =>
    new RegExp(s.replace(".", "\\."), "i").test(text)
  )

  return {
    email,
    phone,
    linkedin,
    github,
    skills,
    experience: [],
    education: [],
    projects: [],
  }
}