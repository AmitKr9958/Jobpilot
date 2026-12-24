"use client"

import { useState } from "react"
import { X } from "lucide-react"

export function JobFilters() {
  const [jobType, setJobType] = useState<string>("")
  const [employmentType, setEmploymentType] = useState<string>("")
  const [remoteOnly, setRemoteOnly] = useState(false)
  const [minSalary, setMinSalary] = useState("")
  const [search, setSearch] = useState("")

  const activeFilters = [
    jobType && { label: `Type: ${jobType}`, onClear: () => setJobType("") },
    employmentType && { label: `Employment: ${employmentType}`, onClear: () => setEmploymentType("") },
    remoteOnly && { label: "Remote only", onClear: () => setRemoteOnly(false) },
    minSalary && { label: `Min salary: $${minSalary}k`, onClear: () => setMinSalary("") },
    search && { label: `Search: "${search}"`, onClear: () => setSearch("") },
  ].filter(Boolean) as Array<{ label: string; onClear: () => void }>

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6 sticky top-20">
      <h3 className="font-semibold text-slate-900 mb-6">Filters</h3>

      {activeFilters.length > 0 && (
        <div className="mb-6 flex flex-wrap gap-2">
          {activeFilters.map((filter, i) => (
            <span key={i} className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-primary-50 text-primary-700 text-sm">
              {filter.label}
              <button onClick={filter.onClear} className="hover:text-primary-900" aria-label="Remove filter">
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          ))}
        </div>
      )}

      <div className="space-y-6">
        <div>
          <label htmlFor="filter-job-type" className="block text-sm font-medium text-slate-700 mb-2">Job Type</label>
          <select
            id="filter-job-type"
            value={jobType}
            onChange={(e) => setJobType(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:ring-2 focus:ring-primary-500 focus:border-transparent"
          >
            <option value="">All types</option>
            <option value="REMOTE">Remote</option>
            <option value="HYBRID">Hybrid</option>
            <option value="ONSITE">On-site</option>
          </select>
        </div>

        <div>
          <label htmlFor="filter-employment-type" className="block text-sm font-medium text-slate-700 mb-2">Employment Type</label>
          <select
            id="filter-employment-type"
            value={employmentType}
            onChange={(e) => setEmploymentType(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:ring-2 focus:ring-primary-500 focus:border-transparent"
          >
            <option value="">All types</option>
            <option value="FULL_TIME">Full-time</option>
            <option value="PART_TIME">Part-time</option>
            <option value="CONTRACT">Contract</option>
            <option value="INTERNSHIP">Internship</option>
          </select>
        </div>

        <div>
          <label className="flex items-center gap-2">
            <input
              id="filter-remote-only"
              type="checkbox"
              checked={remoteOnly}
              onChange={(e) => setRemoteOnly(e.target.checked)}
              className="rounded border-slate-300 text-primary-600 focus:ring-primary-500"
            />
            <span className="text-sm text-slate-700">Remote only</span>
          </label>
        </div>

        <div>
          <label htmlFor="filter-min-salary" className="block text-sm font-medium text-slate-700 mb-2">Min Salary (k/year)</label>
          <input
            id="filter-min-salary"
            type="number"
            value={minSalary}
            onChange={(e) => setMinSalary(e.target.value)}
            placeholder="e.g. 120"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:ring-2 focus:ring-primary-500 focus:border-transparent"
          />
        </div>

        <div>
          <label htmlFor="filter-keywords" className="block text-sm font-medium text-slate-700 mb-2">Keywords</label>
          <input
            id="filter-keywords"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="React, TypeScript..."
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:ring-2 focus:ring-primary-500 focus:border-transparent"
          />
        </div>

        <button
          className="w-full rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          onClick={() => {
            setJobType("")
            setEmploymentType("")
            setRemoteOnly(false)
            setMinSalary("")
            setSearch("")
          }}
        >
          Clear all filters
        </button>
      </div>
    </div>
  )
}