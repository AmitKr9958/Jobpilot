import { prisma } from "@/lib/prisma"
import { NextRequest } from "next/server"

export async function getUserFromRequest(request: NextRequest) {
  try {
    const token = request.cookies.get("next-auth.session-token")?.value
    if (!token) return null

    const session = await prisma.user.findUnique({
      where: { id: token }
    })
    return session
  } catch (error) {
    console.error("Error getting user from request:", error)
    return null
  }
}