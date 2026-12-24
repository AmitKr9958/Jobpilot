import { generateJSON } from "./gemini"

export interface UserProfile {
  skills: string[]
  experienceYears: number
  currentTitle: string
  location: string
  willingRemote: boolean
  expectedSalaryMin: number
  expectedSalaryMax: number
}

export interface Job {
  id: string
  title: string
  company: string
  location: string
  jobType: "REMOTE" | "HYBRID" | "ONSITE"
  salaryMin?: number
  salaryMax?: number
  requirements: string[]
  description: string
}

export interface MatchResult {
  score: number
  matchedSkills: string[]
  missingSkills: string[]
  aiReason: string
}

export async function calculateMatch(user: UserProfile, job: Job): Promise<MatchResult> {
  const prompt = `You are a career AI. Score this job match 0-100.

USER PROFILE:
- Skills: ${user.skills.join(", ")}
- Experience: ${user.experienceYears} years
- Current Title: ${user.currentTitle}
- Location: ${user.location}
- Remote OK: ${user.willingRemote}
- Salary Range: ${user.expectedSalaryMin} - ${user.expectedSalaryMax}

JOB:
- Title: ${job.title}
- Company: ${job.company}
- Location: ${job.location}
- Type: ${job.jobType}
- Salary: ${job.salaryMin || "N/A"} - ${job.salaryMax || "N/A"}
- Requirements: ${job.requirements.join(", ")}
- Description: ${job.description.slice(0, 500)}

Return ONLY valid JSON:
{
  "score": <number 0-100>,
  "matchedSkills": <array of matched skill strings>,
  "missingSkills": <array of missing skill strings>,
  "aiReason": "<2 sentences: why this score, what to improve>"
}`

  try {
    return await generateJSON<MatchResult>(prompt)
  } catch {
    return fallbackMatch(user, job)
  }
}

function fallbackMatch(user: UserProfile, job: Job): MatchResult {
  const matched = job.requirements.filter(r =>
    user.skills.some(s => s.toLowerCase() === r.toLowerCase())
  )
  const missing = job.requirements.filter(r =>
    !user.skills.some(s => s.toLowerCase() === r.toLowerCase())
  )

  let score = Math.round((matched.length / Math.max(job.requirements.length, 1)) * 70) + 15

  if (user.willingRemote && job.jobType === "REMOTE") score += 10
  if (job.salaryMin && job.salaryMax) {
    const jobMid = (job.salaryMin + job.salaryMax) / 2
    const userMid = (user.expectedSalaryMin + user.expectedSalaryMax) / 2
    if (jobMid >= userMid * 0.8) score += 5
  }

  score = Math.min(100, Math.max(0, score))

  return {
    score,
    matchedSkills: matched,
    missingSkills: missing,
    aiReason: `Fallback: You match on ${matched.join(", ") || "no specific skills"}. ${missing.length > 0 ? `Consider learning: ${missing.join(", ")}` : "You are well qualified."}`
  }
}

export async function batchMatch(user: UserProfile, jobs: Job[]): Promise<Map<string, MatchResult>> {
  const results = new Map<string, MatchResult>()

  for (const job of jobs) {
    try {
      results.set(job.id, await calculateMatch(user, job))
    } catch {
      results.set(job.id, fallbackMatch(user, job))
    }
  }

  return results
}