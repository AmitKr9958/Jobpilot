"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, Loader2, Mail } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import { buttonPrimary, inputClass } from "@/components/ui";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [emailConfigured, setEmailConfigured] = useState<boolean | null>(null);

  useEffect(() => {
    api<{ password_reset_available: boolean }>("/api/v1/auth/capabilities")
      .then((res) => setEmailConfigured(res.password_reset_available))
      .catch(() => setEmailConfigured(null));
  }, []);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const res = await api<{ sent: boolean; message: string }>(
        "/api/v1/auth/forgot-password",
        {
          method: "POST",
          body: JSON.stringify({ email }),
        },
      );
      setMessage(
        res.message ||
          "If an active account matches that email, a reset token has been sent.",
      );
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Could not submit password reset request.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <svg className="h-5 w-5" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><path d="M12 22s8-4 8-8V8s-8-4-8 8v7zm0-2s8-4.5 8-8V4s-8-3.5-8 8v6zM5 16l2.29-2.29a1 1 0 0 1 1.42 0l1.71 1.71 3.29-3.29a1 1 0 0 1 1.42 1.42l-3.3 3.3a1 1 0 0 1-1.42 0l-3.3-3.3 1.71-1.71a1 1 0 0 1 0-1.42L5 10a1 1 0 0 1 1.42-1.42l3.29 3.29 1.71 1.71a1 1 0 0 1 1.42 1.42l-3.3 3.3-3.29 3.29a1 1 0 0 1-1.42 0l-1.71-1.71-2.29 2.29a1 1 0 0 1-1.42 0z"/></svg>
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-900">JobPilot Pro</p>
            <p className="text-xs text-slate-500">Account recovery</p>
          </div>
        </div>

        <h1 className="text-xl font-semibold text-slate-900">Forgot password</h1>
        <p className="mt-1 text-sm text-slate-600">
          Enter your account email to receive a single-use password reset token.
        </p>

        {emailConfigured === false ? (
          <div
            className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800"
            role="status"
          >
            Outbound SMTP email delivery is not configured on this server yet. If you
            have an admin-issued reset token, continue directly to{" "}
            <Link href="/reset-password" className="font-medium underline">
              Reset password
            </Link>
            .
          </div>
        ) : null}

        {error ? (
          <div
            className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            role="alert"
          >
            {error}
          </div>
        ) : null}

        {message ? (
          <div
            className="mt-4 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
            role="status"
          >
            <Mail className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <div>
              <p>{message}</p>
              <Link
                href="/reset-password"
                className="mt-1 inline-block font-medium text-emerald-900 underline"
              >
                Enter reset token
              </Link>
            </div>
          </div>
        ) : null}

        <form onSubmit={onSubmit} className="mt-5 space-y-4">
          <label className="block">
            <span className="text-sm font-medium text-slate-700">Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className={`${inputClass} mt-1`}
              placeholder="you@example.com"
            />
          </label>
          <button
            type="submit"
            disabled={busy}
            className={`${buttonPrimary} w-full`}
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            {busy ? "Sending reset request…" : "Send reset token"}
          </button>
        </form>

        <div className="mt-6 flex items-center justify-between text-xs text-slate-600">
          <Link href="/login" className="inline-flex items-center gap-1 font-medium text-indigo-700 hover:underline">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to sign in
          </Link>
          <Link href="/reset-password" className="font-medium text-indigo-700 hover:underline">
            Have a token?
          </Link>
        </div>
      </div>
    </div>
  );
}
