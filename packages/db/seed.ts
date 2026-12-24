import { prisma } from "./src/index"

async function main() {
  const user = await prisma.user.upsert({
    where: { email: "demo@test.com" },
    update: {},
    create: {
      id: "demo-user-id",
      email: "demo@test.com",
      name: "Amit Kumar",
      isPro: true
    }
  })

  await prisma.profile.upsert({
    where: { userId: user.id },
    update: {},
    create: {
      userId: user.id,
      headline: "Frontend Developer",
      summary: "4 yrs exp in React",
      skills: ["React", "Next.js", "TypeScript", "Node.js", "Tailwind"],
      experienceYears: 4,
      currentTitle: "Frontend Developer",
      location: "Delhi",
      willingRemote: true,
      expectedSalaryMin: 1200000,
      expectedSalaryMax: 2000000
    }
  })

  const jobs = [
    { title: "Senior Frontend Developer", company: "Razorpay", location: "Remote", jobType: "REMOTE", salaryMin: 1800000, salaryMax: 2800000, requirements: ["React", "Next.js", "TypeScript", "AWS"] },
    { title: "Frontend Lead", company: "Swiggy", location: "Bangalore", jobType: "HYBRID", salaryMin: 2000000, salaryMax: 3200000, requirements: ["React", "TypeScript", "System Design"] },
    { title: "React Developer", company: "Zerodha", location: "Remote", jobType: "REMOTE", salaryMin: 1500000, salaryMax: 2200000, requirements: ["React", "JavaScript", "Docker"] },
    { title: "Full Stack Developer", company: "CRED", location: "Bangalore", jobType: "ONSITE", salaryMin: 2000000, salaryMax: 3500000, requirements: ["Node.js", "React", "PostgreSQL"] },
    { title: "Frontend Engineer", company: "PhonePe", location: "Bangalore", jobType: "HYBRID", salaryMin: 1700000, salaryMax: 2600000, requirements: ["React", "TypeScript", "Tailwind"] },
    { title: "UI Engineer", company: "Groww", location: "Remote", jobType: "REMOTE", salaryMin: 1400000, salaryMax: 2100000, requirements: ["React", "JavaScript", "Figma"] },
  ]

  for (const j of jobs) {
    const job = await prisma.job.upsert({
      where: { externalId: `seed-${j.company}-${j.title}` },
      update: {},
      create: {
        externalId: `seed-${j.company}-${j.title}`,
        source: "SEED",
        sourceUrl: "https://example.com/apply",
        title: j.title,
        company: j.company,
        location: j.location,
        jobType: j.jobType,
        employmentType: "FULL_TIME",
        salaryMin: j.salaryMin,
        salaryMax: j.salaryMax,
        description: `Join ${j.company} as ${j.title}. Work on cutting-edge products used by millions. Requirements: ${j.requirements.join(", ")}. Great culture, remote friendly, growth opportunities.`,
        requirements: j.requirements,
        postedAt: new Date(),
        isActive: true
      }
    })

    const matched = j.requirements.filter(r => ["React", "Next.js", "TypeScript", "Node.js", "Tailwind"].includes(r))
    const missing = j.requirements.filter(r => !["React", "Next.js", "TypeScript", "Node.js", "Tailwind"].includes(r))
    const score = Math.round((matched.length / j.requirements.length) * 70 + 25)

    await prisma.jobMatch.upsert({
      where: { userId_jobId: { userId: user.id, jobId: job.id } },
      update: { score },
      create: {
        userId: user.id,
        jobId: job.id,
        score,
        matchedSkills: matched,
        missingSkills: missing,
        aiReason: `You match on ${matched.join(", ")} and have 4 yrs experience relevant for ${j.title}. Focus on ${missing.join(", ") || "nothing - you are perfect"} to increase chances.`
      }
    })
  }

  console.log("✅ Seeded 6 jobs + demo user")
}

main()
  .catch((e) => {
    console.error(e)
    process.exit(1)
  })
  .finally(async () => {
    await prisma.$disconnect()
  })