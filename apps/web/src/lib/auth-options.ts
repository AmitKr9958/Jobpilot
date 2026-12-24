import GoogleProvider from "next-auth/providers/google"
import CredentialsProvider from "next-auth/providers/credentials"
import type { DefaultSession, Session } from "next-auth"
import type { JWT } from "next-auth/jwt"
import { prisma } from "@/lib/prisma"

export type ExtendedSession = DefaultSession & { user: NonNullable<DefaultSession["user"]> & { id: string } }

export const authOptions = {
  providers: [
    CredentialsProvider({
      name: "credentials",
      credentials: {
        email: { label: "Email", type: "email" },
        password: { label: "Password", type: "password" }
      },
      async authorize(credentials) {
        if (!credentials?.email || !credentials?.password) return null
        const user = await prisma.user.findUnique({
          where: { email: credentials.email }
        })
        if (!user) return null
        return { id: user.id, email: user.email, name: user.name }
      }
    }),
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID || "",
      clientSecret: process.env.GOOGLE_CLIENT_SECRET || ""
    })
  ],
  callbacks: {
    async session({ session, token }: { session: Session; token: JWT }) {
      if (session.user) {
        (session.user as ExtendedSession["user"]).id = (token as { sub?: string }).sub || ""
      }
      return session as ExtendedSession
    }
  },
  secret: process.env.NEXTAUTH_SECRET,
}