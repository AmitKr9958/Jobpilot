import { NextRequest, NextResponse } from "next/server"
import { prisma } from "@/lib/prisma"
import { getUserFromRequest } from "@/lib/auth-helpers"

export async function GET(request: NextRequest) {
  try {
    const user = await getUserFromRequest(request)

    if (!user) {
      return NextResponse.json({ matches: [] }, { status: 200 })
    }

    const matches = await prisma.jobMatch.findMany({
      where: {
        userId: user.id
      },
      include: {
        job: true
      },
      orderBy: {
        score: 'desc'
      },
      take: 50
    })

    const formattedMatches = matches.map((match: typeof matches[number]) => ({
      id: match.id,
      score: match.score,
      matchedSkills: match.matchedSkills ? JSON.parse(match.matchedSkills) : [],
      missingSkills: match.missingSkills ? JSON.parse(match.missingSkills) : [],
      aiReason: match.aiReason,
      job: {
        id: match.job.id,
        title: match.job.title,
        company: match.job.company,
        location: match.job.location,
        jobType: match.job.jobType as "REMOTE" | "HYBRID" | "ONSITE",
        employmentType: match.job.employmentType,
        salaryMin: match.job.salaryMin || undefined,
        salaryMax: match.job.salaryMax || undefined,
        description: match.job.description,
        requirements: match.job.requirements ? JSON.parse(match.job.requirements) : [],
        sourceUrl: match.job.sourceUrl,
        postedAt: match.job.postedAt.toISOString()
      }
    }))

    return NextResponse.json({ matches: formattedMatches })
  } catch (error) {
    console.error("Error fetching matches:", error)
    return NextResponse.json({ matches: [], error: "Internal server error" }, { status: 500 })
  }
}