"use client";

import Link from "next/link";
import React, { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, BriefcaseBusiness, CheckCircle2, Loader2 } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import { buttonPrimary, inputClass } from "@/components/ui";

function ResetPasswordForm() {
  const searchParams = useSearchParams();
  const [token, setToken] = useState(searchParams.get("token") || "");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      await api<{ reset: boolean }>("/api/v1/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token: token.trim(), new_password: newPassword }),
      });
      setDone(true);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Could not reset password.",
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
            <BriefcaseBusiness className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-900">JobPilot Pro</p>
            <p className="text-xs text-slate-500">Single-use token reset</p>
          </div>
        </div>

        <h1 className="text-xl font-semibold text-slate-900">Reset password</h1>
        <p className="mt-1 text-sm text-slate-600">
          Paste your single-use reset token and choose a new password (8–72 chars).
        </p>

        {error ? (
          <div
            className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            role="alert"
          >
            {error}
          </div>
        ) : null}

        {done ? (
          <div
            className="mt-4 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800"
            role="status"
          >
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
            <div>
              <p className="font-medium">Password updated successfully.</p>
              <p className="mt-1 text-xs">
                All previous sessions have been signed out automatically.
              </p>
              <Link
                href="/login"
                className="mt-2 inline-block font-semibold text-emerald-900 underline"
              >
                Sign in with your new password
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="mt-5 space-y-4">
            <label className="block">
              <span className="text-sm font-medium text-slate-700">Reset token</span>
              <input
                type="text"
                required
                minLength={10}
                value={token}
                onChange={(event) => setToken(event.target.value)}
                className={`${inputClass} mt-1 font-mono text-xs`}
                placeholder="Paste reset token"
              />
            </label>
            <label className="block">
              <span className="text-sm font-medium text-slate-700">New password</span>
              <input
                type="password"
                required
                minLength={8}
                maxLength={72}
                autoComplete="new-password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                className={`${inputClass} mt-1`}
              />
            </label>
            <label className="block">
              <span className="text-sm font-medium text-slate-700">Confirm password</span>
              <input
                type="password"
                required
                minLength={8}
                maxLength={72}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                className={`${inputClass} mt-1`}
              />
            </label>
            <button
              type="submit"
              disabled={busy}
              className={`${buttonPrimary} w-full`}
            >
              {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
              {busy ? "Resetting password…" : "Update password"}
            </button>
          </form>
        )}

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

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-sm text-slate-500">Loading…</div>}>
      <ResetPasswordForm />
    </Suspense>
  );
}
