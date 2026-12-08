"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, LockKeyhole, Sparkles } from "lucide-react";
import { ApiError, apiBaseLabel, hasExpiredReason, loginRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { buttonPrimary, inputClass } from "@/components/ui";

function safeNext(raw: string | null): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) return "/overview";
  return raw;
}

export default function LoginPage() {
  const auth = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [apiLabel, setApiLabel] = useState("Configured backend");
  const [nextPath, setNextPath] = useState("/overview");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setApiLabel(apiBaseLabel());
      const params = new URLSearchParams(window.location.search);
      if (params.get("reason") === "expired" || hasExpiredReason()) {
        setNotice("Your session expired. Sign in again to continue.");
      }
      const resolvedNext = safeNext(params.get("next"));
      setNextPath(resolvedNext);
      if (auth.ready && auth.user) router.replace(resolvedNext);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [auth.ready, auth.user, router]);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const session = await loginRequest(email.trim(), password);
      auth.signIn(session.access_token, session.user);
      router.replace(nextPath);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Sign-in failed. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_0.9fr]">
      <section className="hidden flex-col justify-between bg-slate-950 p-10 text-white lg:flex">
        <div className="flex items-center gap-2">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500">
            <Sparkles className="h-4 w-4" aria-hidden="true" />
          </span>
          <span className="font-semibold tracking-tight">JobPilot Pro</span>
        </div>
        <div className="max-w-xl">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-indigo-300">
            A private job-search desk
          </p>
          <h1 className="mt-4 text-4xl font-semibold leading-tight tracking-tight">
            Real jobs. Explainable matches. Local AI by default.
          </h1>
          <p className="mt-4 text-sm leading-6 text-slate-300">
            Search live public job sources, tailor your resume with your own
            Ollama model, and keep every application in one auditable tracker.
            Applications are never submitted automatically.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <LockKeyhole className="h-3.5 w-3.5" aria-hidden="true" />
          Your resume stays out of hosted AI unless you explicitly configure a provider.
        </div>
      </section>

      <section className="flex items-center justify-center bg-slate-50 p-6">
        <div className="w-full max-w-sm">
          <div className="mb-6 flex items-center gap-2 lg:hidden">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </span>
            <span className="font-semibold">JobPilot Pro</span>
          </div>
          <h2 className="text-2xl font-semibold tracking-tight">Sign in</h2>
          <p className="mt-1 text-sm text-slate-500">
            Use the account you created for this deployment.
          </p>

          <form className="mt-6 space-y-4" onSubmit={onSubmit}>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">Email</span>
              <input
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className={inputClass}
                placeholder="you@example.com"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Password
              </span>
              <input
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className={inputClass}
                placeholder="Your password"
              />
            </label>

            {notice ? (
              <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="status">
                {notice}
              </p>
            ) : null}

            {error ? (
              <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800" role="alert">
                {error}
              </p>
            ) : null}

            <button type="submit" disabled={busy} className={`${buttonPrimary} w-full`}>
              {busy ? "Signing in…" : "Sign in"}
              {!busy ? <ArrowRight className="h-4 w-4" aria-hidden="true" /> : null}
            </button>
          </form>

          <p className="mt-4 text-sm text-slate-500">
            Need an account?{" "}
            <Link href="/signup" className="font-medium text-indigo-700 hover:underline">
              Create one
            </Link>
          </p>
          <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-600">
            <Link href="/forgot-password" className="font-medium text-indigo-700 hover:underline">
              Forgot password?
            </Link>
            <Link href="/verify-email" className="font-medium text-indigo-700 hover:underline">
              Verify email
            </Link>
          </div>
          <p className="mt-8 text-[11px] text-slate-400">
            API: {apiLabel}
          </p>
        </div>
      </section>
    </div>
  );
}
