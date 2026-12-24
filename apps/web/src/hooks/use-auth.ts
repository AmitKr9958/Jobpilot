"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export type User = {
  id: string;
  email: string | null;
  name: string | null;
};

export function useAuth() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function fetchSession() {
      try {
        const session = await api<{ user: User; expires: string }>("/api/auth/session");
        if (session?.user) {
          setUser(session.user);
        }
      } catch {
        setUser(null);
      } finally {
        setLoading(false);
      }
    }

    void fetchSession();
  }, []);

  const signIn = async (email: string, password: string) => {
    const res = await api<{ user: User }>("/api/auth/signin", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setUser(res.user);
    return res;
  };

  // Sign in with access token (for session restoration)
  const signInToken = async (accessToken: string, user: { id: number; email: string; full_name?: string | null; role: string }) => {
    setUser({
      id: String(user.id),
      email: user.email || null,
      name: user.full_name || null,
    });
    return { user };
  };

  const signOut = async () => {
    await api("/api/auth/signout", { method: "POST" });
    setUser(null);
  };

  return { user, loading, signIn, signInToken, signOut };
}