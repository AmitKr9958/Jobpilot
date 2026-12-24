"use client"

import { MapPin, DollarSign, Clock, ExternalLink, Bookmark, Share2, TrendingUp, Target, Lightbulb, AlertCircle, CheckCircle } from "lucide-react"

interface JobMatch {
  id: string
  score: number
  matchedSkills: string[]
  missingSkills: string[]
  aiReason: string
  job: {
    id: string
    title: string
    company: string
    location: string
    jobType: "REMOTE" | "HYBRID" | "ONSITE"
    employmentType: string
    salaryMin?: number
    salaryMax?: number
    description: string
    requirements: string[]
    sourceUrl: string
    postedAt: string
  }
}

interface MatchCardProps {
  match: JobMatch
}

export function MatchCard({ match }: MatchCardProps) {
  const { job, score, matchedSkills, missingSkills, aiReason } = match

  const getScoreColor = (score: number) => {
    if (score >= 80) return "text-green-600 bg-green-100"
    if (score >= 60) return "text-yellow-600 bg-yellow-100"
    return "text-slate-600 bg-slate-100"
  }

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-6 hover:shadow-md transition-shadow">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-3 mb-2">
            <div className={`inline-flex items-center px-3 py-1 rounded-full text-sm font-bold ${getScoreColor(score)}`}>
              <TrendingUp className="w-4 h-4 mr-1" />
              {score}%
            </div>
            <span className="font-medium text-slate-900">{job.company}</span>
            <span aria-hidden="true" className="text-slate-400">·</span>
            <JobTypeBadge type={job.jobType} />
            <span aria-hidden="true" className="text-slate-400">·</span>
            <span className="text-sm text-slate-500">{job.employmentType.replace("_", " ")}</span>
          </div>
          <h3 className="text-xl font-semibold text-slate-900">{job.title}</h3>
          <div className="mt-2 flex flex-wrap items-center gap-4 text-sm text-slate-600">
            <span className="flex items-center gap-1">
              <MapPin className="w-4 h-4" />
              {job.location}
            </span>
            {job.salaryMin || job.salaryMax ? (
              <span className="flex items-center gap-1">
                <DollarSign className="w-4 h-4" />
                {formatSalary(job.salaryMin, job.salaryMax)}
              </span>
            ) : null}
            <span className="flex items-center gap-1">
              <Clock className="w-4 h-4" />
              {formatDate(job.postedAt)}
            </span>
          </div>

          <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <h4 className="text-sm font-medium text-slate-700 flex items-center gap-1.5 mb-2">
                <Target className="w-4 h-4 text-green-600" />
                Matched Skills ({matchedSkills.length})
              </h4>
              <div className="flex flex-wrap gap-1.5">
                {matchedSkills.length > 0 ? (
                  matchedSkills.map((skill) => (
                    <span key={skill} className="px-2 py-0.5 rounded text-xs bg-green-50 text-green-800 border border-green-200">
                      {skill}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-slate-500">No direct skill matches</span>
                )}
              </div>
            </div>
            <div>
              <h4 className="text-sm font-medium text-slate-700 flex items-center gap-1.5 mb-2">
                <AlertCircle className="w-4 h-4 text-yellow-600" />
                Missing Skills ({missingSkills.length})
              </h4>
              <div className="flex flex-wrap gap-1.5">
                {missingSkills.length > 0 ? (
                  missingSkills.map((skill) => (
                    <span key={skill} className="px-2 py-0.5 rounded text-xs bg-yellow-50 text-yellow-800 border border-yellow-200">
                      {skill}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-green-600">
                    <CheckCircle className="w-3 h-3 inline mr-1" />
                    All required skills matched!
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="mt-4 p-4 rounded-lg bg-slate-50 border border-slate-200">
            <h4 className="text-sm font-medium text-slate-700 flex items-center gap-1.5 mb-2">
              <Lightbulb className="w-4 h-4 text-primary-600" />
              AI Reasoning
            </h4>
            <p className="text-sm text-slate-600">{aiReason}</p>
          </div>
        </div>

        <div className="flex flex-col items-end gap-2 sm:flex-row sm:items-center w-full sm:w-auto">
          <a
            href={job.sourceUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700 transition-colors w-full sm:w-auto justify-center"
          >
            Apply on Company Site
            <ExternalLink className="w-4 h-4" />
          </a>
          <div className="flex items-center gap-1 w-full sm:w-auto justify-end">
            <button className="p-2 rounded-lg hover:bg-slate-100 text-slate-500 hover:text-slate-700" aria-label="Save match">
              <Bookmark className="w-5 h-5" />
            </button>
            <button className="p-2 rounded-lg hover:bg-slate-100 text-slate-500 hover:text-slate-700" aria-label="Share match">
              <Share2 className="w-5 h-5" />
            </button>
          </div>
        </div>
      </div>
    </article>
  )
}

function JobTypeBadge({ type }: { type: "REMOTE" | "HYBRID" | "ONSITE" }) {
  const styles = {
    REMOTE: "bg-green-100 text-green-800",
    HYBRID: "bg-blue-100 text-blue-800",
    ONSITE: "bg-slate-100 text-slate-800",
  }
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium ${styles[type]}`}>
      {type}
    </span>
  )
}

function formatSalary(min?: number, max?: number) {
  if (!min && !max) return "Not specified"
  const fmt = (n: number) => "$" + (n / 1000).toFixed(0) + "k"
  if (min && max) return `${fmt(min)} - ${fmt(max)}`
  return min ? `From ${fmt(min)}` : `Up to ${fmt(max!)}`
}

function formatDate(dateStr: string) {
  const date = new Date(dateStr)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()
  const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24))
  if (diffDays === 0) return "Today"
  if (diffDays === 1) return "Yesterday"
  if (diffDays < 7) return `${diffDays}d ago`
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric" })
}