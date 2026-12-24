"use client"

import { useState, useEffect } from "react"
import { MatchCard } from "./MatchCard"
import { Lightbulb } from "lucide-react"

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

export function MatchList() {
  const [matches, setMatches] = useState<JobMatch[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    async function fetchMatches() {
      try {
        const res = await fetch("/api/matches")
        if (res.ok) {
          const data = await res.json()
          setMatches(data.matches || [])
        }
      } catch (e) {
        console.error("Failed to fetch matches:", e)
      } finally {
        setLoading(false)
      }
    }
    fetchMatches()
  }, [])

  if (loading) {
    return (
      <div className="space-y-4">
        {[1, 2, 3].map((i) => (
          <div key={i} className="animate-pulse h-48 bg-slate-100 rounded-xl" />
        ))}
      </div>
    )
  }

  if (matches.length === 0) {
    return (
      <div className="text-center py-16">
        <Lightbulb className="w-16 h-16 text-slate-300 mx-auto" />
        <h3 className="mt-4 text-lg font-medium text-slate-900">No matches yet</h3>
        <p className="mt-2 text-slate-500 max-w-md mx-auto">
          Complete your profile and upload your resume to get AI-powered job matches.
        </p>
        <div className="mt-6 flex items-center justify-center gap-4">
          <a href="/profile" className="rounded-lg bg-primary-600 px-6 py-2 text-sm font-medium text-white hover:bg-primary-700">
            Complete Profile
          </a>
          <a href="/jobs" className="rounded-lg border border-slate-300 px-6 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            Browse Jobs
          </a>
        </div>
      </div>
    )
  }

  const sortedMatches = [...matches].sort((a, b) => b.score - a.score)

  return (
    <div className="space-y-4" role="list" aria-label="Job matches">
      {sortedMatches.map((match) => (
        <MatchCard key={match.id} match={match} />
      ))}
    </div>
  )
}