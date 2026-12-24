"use client"

import { useState, useEffect } from "react"
import { Check, Clock, XCircle, ExternalLink, Calendar, Shield } from "lucide-react"

interface Application {
  id: string
  status: "APPLIED" | "INTERVIEW_SCHEDULED" | "INTERVIEWING" | "OFFER" | "REJECTED" | "WITHDRAWN"
  job: {
    id: string
    title: string
    company: string
    location: string
    jobType: "REMOTE" | "HYBRID" | "ONSITE"
    sourceUrl: string
  }
  submittedAt: string
  reviewedAt?: string
  notes?: string
}

export function ApplicationList() {
  const [applications, setApplications] = useState<Application[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    async function fetchApplications() {
      try {
        const res = await fetch("/api/applications")
        if (res.ok) {
          const data = await res.json()
          setApplications(data.applications || [])
        }
      } catch (e) {
        console.error("Failed to fetch applications:", e)
      } finally {
        setLoading(false)
      }
    }
    fetchApplications()
  }, [])

  if (loading) {
    return (
      <div className="space-y-4">
        {[1, 2, 3].map((i) => (
          <div key={i} className="animate-pulse h-32 bg-slate-100 rounded-xl" />
        ))}
      </div>
    )
  }

  const statusConfig = {
    APPLIED: { label: "Applied", icon: Clock, color: "blue", bg: "bg-blue-50", text: "text-blue-700" },
    INTERVIEW_SCHEDULED: { label: "Interview Scheduled", icon: Calendar, color: "green", bg: "bg-green-50", text: "text-green-700" },
    INTERVIEWING: { label: "Interviewing", icon: Check, color: "emerald", bg: "bg-emerald-50", text: "text-emerald-700" },
    OFFER: { label: "Offer", icon: Check, color: "emerald", bg: "bg-emerald-50", text: "text-emerald-700" },
    REJECTED: { label: "Rejected", icon: XCircle, color: "red", bg: "bg-red-50", text: "text-red-700" },
    WITHDRAWN: { label: "Withdrawn", icon: XCircle, color: "slate", bg: "bg-slate-100", text: "text-slate-700" },
  }

  const sorted = [...applications].sort((a, b) =>
    new Date(b.submittedAt).getTime() - new Date(a.submittedAt).getTime()
  )

  if (sorted.length === 0) {
    return (
      <div className="text-center py-16">
        <Shield className="w-16 h-16 text-slate-300 mx-auto" />
        <h3 className="mt-4 text-lg font-medium text-slate-900">No applications yet</h3>
        <p className="mt-2 text-slate-500 max-w-md mx-auto">
          Start applying to jobs from matches or browse available jobs to begin your search.
        </p>
        <div className="mt-6 flex items-center justify-center gap-4">
          <a href="/matches" className="rounded-lg bg-primary-600 px-6 py-2 text-sm font-medium text-white hover:bg-primary-700">
            View My Matches
          </a>
          <a href="/jobs" className="rounded-lg border border-slate-300 px-6 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            Browse Jobs
          </a>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4" role="list" aria-label="Applications">
      {sorted.map((app) => {
        const config = statusConfig[app.status]
        const Icon = config.icon
        return (
          <article key={app.id} className="rounded-xl border border-slate-200 bg-white p-6">
            <div className="flex items-start justify-between">
              <div className="flex-1">
                <div className="flex items-center gap-3 mb-2">
                  <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${config.bg} ${config.text}`}>
                    <Icon className="w-3 h-3 mr-1" />
                    {config.label}
                  </span>
                  <span className="text-sm text-slate-500">
                    Applied {formatDate(app.submittedAt)}
                  </span>
                </div>
                <h3 className="text-lg font-semibold text-slate-900 mb-1">{app.job.title}</h3>
                <p className="text-slate-600 mb-2">{app.job.company} • {app.job.location}</p>
                {app.notes && (
                  <div className="bg-slate-50 rounded-lg p-3 mb-3">
                    <p className="text-sm text-slate-700">{app.notes}</p>
                  </div>
                )}
              </div>
              <div className="flex items-center gap-2">
                <a
                  href={app.job.sourceUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="p-2 rounded-lg hover:bg-slate-100 text-slate-500 hover:text-slate-700"
                  aria-label="View job posting"
                >
                  <ExternalLink className="w-5 h-5" />
                </a>
              </div>
            </div>
          </article>
        )
      })}
    </div>
  )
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