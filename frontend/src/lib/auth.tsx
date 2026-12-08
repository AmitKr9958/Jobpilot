"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  apiBase,
  clearSession,
  getStoredUser,
  getToken,
  markExpiredSession,
  resetExpiredRedirect,
  storeSession,
  type SessionUser,
} from "./api";
import { setCompanionToken, setHostedAIConsent } from "./extension-bridge";

function isTokenExpired(token: string): boolean {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return true;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const payload = JSON.parse(atob(base64)) as { exp?: number };
    if (typeof payload.exp !== "number") return true;
    return payload.exp * 1000 <= Date.now() + 5_000;
  } catch {
    return true;
  }
}

interface AuthContextValue {
  user: SessionUser | null;
  ready: boolean;
  expiredRedirect: boolean;
  signIn: (token: string, user: SessionUser) => void;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>(null);
  const [ready, setReady] = useState(false);
  const [expiredRedirect, setExpiredRedirect] = useState(false);
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const token = getToken();
      const stored = getStoredUser();
      if (token && stored) {
        if (isTokenExpired(token)) {
          markExpiredSession();
          clearSession();
          setExpiredRedirect(true);
        } else {
          setUser(stored);
        }
      }
      setReady(true);
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  const signOut = useCallback(() => {
    const token = getToken();
    const base = apiBase();
    if (token && base) {
      fetch(`${base}/api/v1/auth/logout`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        keepalive: true,
      }).catch(() => {});
    }
    clearSession();
    resetExpiredRedirect();
    setCompanionToken("");
    setHostedAIConsent(false);
    setExpiredRedirect(false);
    setUser(null);
    router.replace("/login");
  }, [router]);

  useEffect(() => {
    const onUnauthorized = (ev: Event) => {
      const detail = (ev as CustomEvent<{ hadToken?: boolean }>)?.detail;
      const hadToken = detail?.hadToken === true;
      if (hadToken) setExpiredRedirect(true);
      setUser(null);
      if (!["/login", "/signup", "/forgot-password", "/reset-password", "/verify-email"].includes(pathname)) {
        const next = encodeURIComponent(`${pathname}${window.location.search}`);
        router.replace(
          hadToken
            ? `/login?reason=expired&next=${next}`
            : `/login?next=${next}`,
        );
      }
    };
    window.addEventListener("jobpilot:unauthorized", onUnauthorized);
    return () => window.removeEventListener("jobpilot:unauthorized", onUnauthorized);
  }, [pathname, router]);

  const signIn = useCallback((token: string, nextUser: SessionUser) => {
    storeSession(token, nextUser);
    setExpiredRedirect(false);
    setUser(nextUser);
  }, []);

  const value = useMemo(
    () => ({ user, ready, expiredRedirect, signIn, signOut }),
    [user, ready, expiredRedirect, signIn, signOut],
  );

  useEffect(() => {
    if (ready && !user && expiredRedirect && !["/login", "/signup", "/forgot-password", "/reset-password", "/verify-email"].includes(pathname)) {
      const next = encodeURIComponent(`${pathname}${window.location.search}`);
      router.replace(`/login?reason=expired&next=${next}`);
    }
  }, [ready, user, expiredRedirect, pathname, router]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}

export function useRequireAuth() {
  const auth = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  useEffect(() => {
    if (auth.ready && !auth.user && !["/login", "/signup", "/forgot-password", "/reset-password", "/verify-email"].includes(pathname)) {
      const search = typeof window !== "undefined" ? window.location.search : "";
      const next = pathname && pathname.startsWith("/") ? encodeURIComponent(`${pathname}${search}`) : "";
      const reason =
        auth.expiredRedirect ||
        (typeof window !== "undefined" && new URLSearchParams(search).get("reason") === "expired");
      if (reason || !next) {
        router.replace(next ? `/login?reason=expired&next=${next}` : "/login");
      } else {
        router.replace(`/login?next=${next}`);
      }
    }
  }, [auth.ready, auth.user, auth.expiredRedirect, pathname, router]);
  return auth;
}
