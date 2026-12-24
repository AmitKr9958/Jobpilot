"use client"

import { useState, useEffect } from "react"
import { Building2 } from "lucide-react"
import { JobCard } from "./JobCard"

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

export function JobList() {
  const [jobs, setJobs] = useState<Job[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false

    async function fetchJobs() {
      try {
        const res = await fetch("/api/jobs")
        if (res.ok) {
          const data = await res.json()
          if (!cancelled) {
            setJobs(data.jobs || [])
          }
        }
      } catch (e) {
        console.error("Failed to fetch jobs:", e)
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    fetchJobs()

    return () => {
      cancelled = true
    }
  }, [])

  if (loading) {
    return (
      <div className="space-y-4">
        {[1, 2, 3].map((i) => (
          <div key={i} className="animate-pulse h-40 bg-slate-100 rounded-xl" />
        ))}
      </div>
    )
  }

  if (jobs.length === 0) {
    return (
      <div className="text-center py-12">
        <Building2 className="w-12 h-12 text-slate-300 mx-auto" />
        <p className="mt-4 text-slate-500">No jobs found. Try adjusting your filters.</p>
      </div>
    )
  }

  return (
    <div className="space-y-4" role="list" aria-label="Job listings">
      {jobs.map((job) => (
        <JobCard key={job.id} job={job} />
      ))}
    </div>
  )
}