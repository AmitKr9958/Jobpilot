import { NextRequest, NextResponse } from "next/server"
import { prisma } from "@/lib/prisma"
import { getUserFromRequest } from "@/lib/auth-helpers"

export async function GET(request: NextRequest) {
  try {
    const user = await getUserFromRequest(request)
    if (!user) {
      return NextResponse.json({ items: [], total: 0 }, { status: 200 })
    }

    const { searchParams } = new URL(request.url)
    const page = Math.max(1, parseInt(searchParams.get("page") || "1"))
    const pageSize = Math.min(100, parseInt(searchParams.get("page_size") || "25"))
    const skip = (page - 1) * pageSize

    const [items, total] = await Promise.all([
      prisma.job.findMany({
        skip,
        take: pageSize,
        orderBy: { createdAt: "desc" },
        where: { isActive: true }
      }),
      prisma.job.count({ where: { isActive: true } })
    ])

    return NextResponse.json({ items, total })
  } catch (error) {
    console.error("Error fetching jobs:", error)
    return NextResponse.json({ error: "Internal server error" }, { status: 500 })
  }
}

export async function POST(request: NextRequest) {
  try {
    const user = await getUserFromRequest(request)
    if (!user) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 })
    }

    const body = await request.json()

    const job = await prisma.job.create({
      data: {
        source: body.source || "CREATED",
        sourceUrl: body.url || "https://example.com",
        title: body.title,
        company: body.company_name || body.company || "Unknown",
        location: body.location || "Remote",
        jobType: body.remote_allowed ? "REMOTE" : "ONSITE",
        employmentType: body.employment_type || "FULL_TIME",
        salaryMin: body.salary_min ? parseInt(body.salary_min) : undefined,
        salaryMax: body.salary_max ? parseInt(body.salary_max) : undefined,
        description: body.job_description || "No description available",
        requirements: body.requirements || [],
        postedAt: new Date(),
        isActive: true
      }
    })

    return NextResponse.json(job, { status: 201 })
  } catch (error) {
    console.error("Error creating job:", error)
    return NextResponse.json({ error: "Internal server error" }, { status: 500 })
  }
}