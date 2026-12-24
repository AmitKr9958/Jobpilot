"use client";

import { useState } from "react";
import Link from "next/link";
import { ClipboardList, Loader2, Play, Send } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import {
  Badge,
  Card,
  ErrorBanner,
  PageHeader,
  buttonPrimary,
  buttonSecondary,
  inputClass,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface Report {
  overall_score: number;
  answered: number;
  total: number;
  per_question: { score: number; feedback: string[] }[];
  suggestions: string[];
  provider: string;
  note: string;
}

interface Session {
  id: number;
  job_title: string;
  difficulty: string;
  interview_type: string;
  status: string;
  questions: string[];
  answers: string[];
  report?: Report | null;
}

function MockContent() {
  const [jobTitle, setJobTitle] = useState("");
  const [jobDescription, setJobDescription] = useState("");
  const [difficulty, setDifficulty] = useState("medium");
  const [interviewType, setInterviewType] = useState("mixed");
  const [session, setSession] = useState<Session | null>(null);
  const [index, setIndex] = useState(0);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function start() {
    setBusy(true);
    setError("");
    setSession(null);
    try {
      const result = await api<Session>("/api/v1/interviews/mock/start", {
        method: "POST",
        body: JSON.stringify({
          job_title: jobTitle.trim(),
          job_description: jobDescription.trim(),
          difficulty,
          interview_type: interviewType,
        }),
      });
      setSession(result);
      setIndex(0);
      setDraft("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not start the mock interview.");
    } finally {
      setBusy(false);
    }
  }

  async function submitAnswer() {
    if (!session || !draft.trim()) return;
    setBusy(true);
    setError("");
    try {
      const saved = await api<Session>(`/api/v1/interviews/mock/${session.id}/answer`, {
        method: "POST",
        body: JSON.stringify({ question_index: index, answer: draft.trim() }),
      });
      setSession(saved);
      setDraft("");
      if (index + 1 < saved.questions.length) setIndex(index + 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save this answer.");
    } finally {
      setBusy(false);
    }
  }

  async function complete() {
    if (!session) return;
    setBusy(true);
    setError("");
    try {
      const finished = await api<Session>(`/api/v1/interviews/mock/${session.id}/complete`, {
        method: "POST",
      });
      setSession(finished);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not complete the mock interview.");
    } finally {
      setBusy(false);
    }
  }

  const answeredCount = session ? session.answers.filter(Boolean).length : 0;

  return (
    <>
      <PageHeader
        title="Mock interview"
        description="Role-based questions, a deterministic scoring rubric (relevance, STAR structure, completeness) and improvement suggestions. No fabricated technical verdicts."
        actions={
          <Link href="/interview" className={buttonSecondary}>
            Back to interview prep
          </Link>
        }
      />
      {error ? <ErrorBanner message={error} /> : null}

      {!session ? (
        <Card className="p-5">
          <h2 className="flex items-center gap-2 font-semibold">
            <Play className="h-4 w-4 text-indigo-600" aria-hidden="true" />
            Start a session
          </h2>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">Target role</span>
              <input value={jobTitle} placeholder="e.g. Senior Power BI Developer" onChange={(event) => setJobTitle(event.target.value)} className={inputClass} />
            </label>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">Difficulty</span>
              <select value={difficulty} onChange={(event) => setDifficulty(event.target.value)} className={inputClass}>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </label>
            <label className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">Interview type</span>
              <select value={interviewType} onChange={(event) => setInterviewType(event.target.value)} className={inputClass}>
                <option value="mixed">Mixed</option>
                <option value="technical">Technical</option>
                <option value="behavioral">Behavioral</option>
              </select>
            </label>
            <label className="block md:col-span-2">
              <span className="mb-1 block text-sm font-medium text-slate-700">Job description (optional)</span>
              <textarea
                rows={3}
                value={jobDescription}
                onChange={(event) => setJobDescription(event.target.value)}
                className={inputClass}
                placeholder="Paste the job description for sharper questions…"
              />
            </label>
          </div>
          <button type="button" className={`${buttonPrimary} mt-4`} disabled={busy || jobTitle.trim().length < 2} onClick={() => void start()}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <ClipboardList className="h-4 w-4" aria-hidden="true" />}
            {busy ? "Starting…" : "Start mock interview"}
          </button>
        </Card>
      ) : session.report ? (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">Preparation report</h2>
            <Badge tone={session.report.overall_score >= 70 ? "green" : session.report.overall_score >= 40 ? "amber" : "slate"}>
              {session.report.overall_score}/100
            </Badge>
          </div>
          <p className="mt-1 text-sm text-slate-600">
            Answered {session.report.answered} of {session.report.total} questions · rubric: {session.report.provider}
          </p>
          <div className="mt-3 space-y-2">
            {session.questions.map((question, questionIndex) => {
              const result = session.report?.per_question[questionIndex];
              return (
                <div key={questionIndex} className="rounded-lg border border-slate-200 p-3">
                  <p className="text-sm font-medium text-slate-800">
                    {questionIndex + 1}. {question}
                  </p>
                  {result ? (
                    <>
                      <p className="mt-1 text-xs text-slate-500">Score: {result.score}/100</p>
                      <ul className="mt-1 list-disc pl-5 text-xs text-slate-600">
                        {result.feedback.map((line, lineIndex) => (
                          <li key={lineIndex}>{line}</li>
                        ))}
                      </ul>
                    </>
                  ) : (
                    <p className="mt-1 text-xs text-slate-500">Not answered.</p>
                  )}
                </div>
              );
            })}
          </div>
          <div className="mt-3 rounded-lg bg-slate-50 p-3">
            <p className="text-sm font-medium text-slate-700">Suggested improvements</p>
            <ul className="mt-1 list-disc pl-5 text-xs text-slate-600">
              {session.report.suggestions.map((line, suggestionIndex) => (
                <li key={suggestionIndex}>{line}</li>
              ))}
            </ul>
          </div>
          <p className="mt-2 text-[11px] text-slate-500">{session.report.note}</p>
          <div className="mt-4 flex gap-2">
            <button type="button" className={buttonPrimary} onClick={() => setSession(null)}>
              Start another session
            </button>
            <Link href="/interview" className={buttonSecondary}>
              Interview preparation
            </Link>
          </div>
        </Card>
      ) : (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">
              Question {index + 1} of {session.questions.length}
            </h2>
            <Badge tone="indigo">
              {answeredCount}/{session.questions.length} answered
            </Badge>
          </div>
          <p className="mt-2 text-sm font-medium text-slate-800">{session.questions[index]}</p>
          <label className="mt-3 block">
            <span className="mb-1 block text-sm font-medium text-slate-700">Your answer</span>
            <textarea
              rows={6}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              className={inputClass}
              placeholder="Use Situation, Task, Action, Result and only real experience…"
            />
          </label>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className={buttonPrimary} disabled={busy || !draft.trim()} onClick={() => void submitAnswer()}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Send className="h-4 w-4" aria-hidden="true" />}
              {busy ? "Saving…" : "Save answer"}
            </button>
            <button type="button" className={buttonSecondary} disabled={busy} onClick={() => setIndex(Math.max(0, index - 1))}>
              Previous
            </button>
            <button type="button" className={buttonSecondary} disabled={busy} onClick={() => setIndex(Math.min(session.questions.length - 1, index + 1))}>
              Next
            </button>
            <button type="button" className={buttonPrimary} disabled={busy || answeredCount === 0} onClick={() => void complete()}>
              Finish and get feedback
            </button>
          </div>
        </Card>
      )}
    </>
  );
}

export default function MockInterviewPage() {
  return (
    <AppShell>
      <MockContent />
    </AppShell>
  );
}
