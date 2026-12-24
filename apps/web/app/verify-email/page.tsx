"use client";

import Link from "next/link";
import React, { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, CheckCircle2, Loader2, Mail } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import { buttonPrimary, buttonSecondary, inputClass } from "@/components/ui";

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const [token, setToken] = useState(searchParams.get("token") || "");
  const [email, setEmail] = useState("");
  const [busyVerify, setBusyVerify] = useState(false);
  const [busyResend, setBusyResend] = useState(false);
  const [verified, setVerified] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function confirmToken(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    setBusyVerify(true);
    try {
      await api<{ verified: boolean }>("/api/v1/auth/verify-email/confirm", {
        method: "POST",
        body: JSON.stringify({ token: token.trim() }),
      });
      setVerified(true);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Email verification failed.",
      );
    } finally {
      setBusyVerify(false);
    }
  }

  async function resendVerification() {
    setError("");
    setNotice("");
    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError("Enter your account email before requesting a fresh verification token.");
      return;
    }
    setBusyResend(true);
    try {
      await api<{ sent: boolean }>("/api/v1/auth/verify-email/request", {
        method: "POST",
        body: JSON.stringify({ email: trimmedEmail }),
      });
      setNotice("If an unverified active account matches that email, a verification token was queued.");
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Could not request verification email.",
      );
    } finally {
      setBusyResend(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <svg className="h-5 w-5" aria-hidden="true" focusable="false" role="presentation"><path d="M2 12l10-5L2 7l10 5zM2 2l4 6h12l4-6H2z"/></svg>
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-900">JobPilot Pro</p>
            <p className="text-xs text-slate-500">Email confirmation</p>
          </div>
        </div>

        <h1 className="text-xl font-semibold text-slate-900">Verify email address</h1>
        <p className="mt-1 text-sm text-slate-600">
          Paste the verification token from your signup email to activate your account.
        </p>

        {error ? (
          <div
            className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            role="alert"
          >
            {error}
          </div>
        ) : null}

        {notice ? (
          <div
            className="mt-4 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
            role="status"
          >
            <Mail className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{notice}</span>
          </div>
        ) : null}

        {verified ? (
          <div
            className="mt-4 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800"
            role="status"
          >
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
            <div>
              <p className="font-medium">Email verified.</p>
              <Link href="/login" className="mt-1 inline-block font-semibold underline">
                Continue to sign in
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={confirmToken} className="mt-5 space-y-4">
            <label className="block">
              <span className="text-sm font-medium text-slate-700">Verification token</span>
              <input
                type="text"
                required
                minLength={10}
                value={token}
                onChange={(event) => setToken(event.target.value)}
                className={`${inputClass} mt-1 font-mono text-xs`}
                placeholder="Paste verification token"
              />
            </label>
            <button
              type="submit"
              disabled={busyVerify}
              className={`${buttonPrimary} w-full`}
            >
              {busyVerify ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
              {busyVerify ? "Verifying…" : "Verify email"}
            </button>
          </form>
        )}

        <div className="mt-6 border-t border-slate-200 pt-4">
          <p className="text-xs font-medium text-slate-700">Need a fresh verification email?</p>
          <div className="mt-2 flex gap-2">
            <label className="sr-only" htmlFor="resend-email">Account email</label>
            <input
              id="resend-email"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className={inputClass}
              placeholder="you@example.com"
            />
            <button
              type="button"
              onClick={() => void resendVerification()}
              disabled={busyResend}
              className={buttonSecondary}
            >
              {busyResend ? "Sending…" : "Resend"}
            </button>
          </div>
        </div>

        <div className="mt-6 text-xs text-slate-600">
          <Link href="/login" className="inline-flex items-center gap-1 font-medium text-indigo-700 hover:underline">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to sign in
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-sm text-slate-500">Loading…</div>}>
      <VerifyEmailContent />
    </Suspense>
  );
}
