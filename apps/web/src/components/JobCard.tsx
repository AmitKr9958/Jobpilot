"use client"

import { MapPin, DollarSign, Clock, ExternalLink, Bookmark, Share2 } from "lucide-react"

interface Job {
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

interface JobCardProps {
  job: Job
}

export function JobCard({ job }: JobCardProps) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-6 hover:shadow-md transition-shadow group">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 text-sm text-slate-500 mb-2">
            <span className="font-medium text-slate-900">{job.company}</span>
            <span aria-hidden="true">·</span>
            <JobTypeBadge type={job.jobType} />
            <span aria-hidden="true">·</span>
            <span>{job.employmentType.replace("_", " ")}</span>
          </div>
          <h3 className="text-xl font-semibold text-slate-900 group-hover:text-primary-600 transition-colors">
            {job.title}
          </h3>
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
          <p className="mt-3 text-slate-600 line-clamp-2">{job.description}</p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {job.requirements.slice(0, 6).map((req) => (
              <span key={req} className="px-2 py-0.5 rounded text-xs bg-slate-100 text-slate-700">
                {req}
              </span>
            ))}
            {job.requirements.length > 6 && (
              <span className="px-2 py-0.5 rounded text-xs bg-slate-100 text-slate-500">
                +{job.requirements.length - 6} more
              </span>
            )}
          </div>
        </div>
        <div className="flex flex-col items-end gap-2 sm:flex-row sm:items-center">
          <a
            href={job.sourceUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700 transition-colors"
          >
            Apply
            <ExternalLink className="w-4 h-4" />
          </a>
          <div className="flex items-center gap-1">
            <button className="p-2 rounded-lg hover:bg-slate-100 text-slate-500 hover:text-slate-700" aria-label="Save job">
              <Bookmark className="w-5 h-5" />
            </button>
            <button className="p-2 rounded-lg hover:bg-slate-100 text-slate-500 hover:text-slate-700" aria-label="Share job">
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