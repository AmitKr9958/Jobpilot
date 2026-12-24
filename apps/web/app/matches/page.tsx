import React, { Suspense } from "react"
import { MatchList } from "@/components/MatchList"
import { TrendingUp, Target, Lightbulb } from "lucide-react"

export default function MatchesPage() {
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-white border-b">
        <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold text-slate-900">My AI Matches</h1>
              <p className="mt-1 text-slate-600">Jobs ranked by AI match score based on your profile</p>
            </div>
            <div className="flex items-center gap-4 text-sm text-slate-500">
              <div className="flex items-center gap-1.5"><TrendingUp className="w-4 h-4" /> Match Score</div>
              <div className="flex items-center gap-1.5"><Target className="w-4 h-4" /> Skills Match</div>
              <div className="flex items-center gap-1.5"><Lightbulb className="w-4 h-4" /> AI Reasoning</div>
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        <Suspense fallback={<MatchListSkeleton />}>
          <MatchList />
        </Suspense>
      </main>
    </div>
  )
}

function MatchListSkeleton() {
  return (
    <div className="space-y-4">
      {[1, 2, 3].map((i) => (
        <div key={i} className="animate-pulse h-48 bg-slate-100 rounded-xl" />
      ))}
    </div>
  )
}