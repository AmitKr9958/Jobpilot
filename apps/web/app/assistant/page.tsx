"use client";

import { useState } from "react";
import { Bot, Loader2, Send, Sparkles, User } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Badge, Card, ErrorBanner, PageHeader, buttonPrimary, inputClass } from "@/components/ui";
import { ApiError, api } from "@/lib/api";

interface Message {
  role: "user" | "assistant";
  text: string;
  provider?: string;
}

interface AssistantReply {
  reply?: string;
  provider?: string;
  model?: string | null;
}

const QUICK_PROMPTS = [
  "Which jobs are my strongest matches and why?",
  "Which skills are missing from my profile for Power BI lead roles?",
  "How can I improve my resume for analytics manager roles?",
  "Which applications need follow-up this week?",
];

function AssistantContent() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function ask(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    setBusy(true);
    setError("");
    setMessages((current) => [...current, { role: "user", text }]);
    setInput("");
    try {
      const result = await api<AssistantReply>("/api/v1/ai/career-assistant", {
        method: "POST",
        body: JSON.stringify({ message: text, hosted_consent: false }),
      });
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: result.reply || "The assistant returned no content.",
          provider: result.provider,
        },
      ]);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? `${err.detail} The deterministic job matching, resume and tracker features remain available.`
          : "The AI assistant is unavailable. Deterministic features remain available.",
      );
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: "The AI assistant is currently unavailable. I cannot answer without inventing information, but your deterministic matches, resume and application tracker still work.",
          provider: "unavailable",
        },
      ]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="AI career assistant"
        description="Grounded in your authenticated profile, skills, saved jobs and applications. It will say when it lacks a fact instead of inventing one."
      />
      {error ? <ErrorBanner message={error} /> : null}

      <Card className="flex min-h-[55vh] flex-col p-4">
        <div className="flex-1 space-y-3 overflow-y-auto">
          {messages.length === 0 ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
              <p className="flex items-center gap-2 text-sm font-medium text-slate-700">
                <Sparkles className="h-4 w-4 text-indigo-600" aria-hidden="true" />
                Ask about your real job-search data
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Examples are grounded in your profile, registry matches and application history.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="rounded-full border border-slate-300 bg-white px-3 py-1 text-xs text-slate-700 hover:bg-slate-50"
                    onClick={() => void ask(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((message, index) => (
              <div
                key={`${message.role}-${index}`}
                className={`flex items-start gap-2 ${message.role === "user" ? "justify-end" : "justify-start"}`}
              >
                {message.role === "assistant" ? (
                  <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-indigo-700">
                    <Bot className="h-4 w-4" aria-hidden="true" />
                  </span>
                ) : null}
                <div
                  className={`max-w-[80%] rounded-lg px-3 py-2 text-sm ${
                    message.role === "user" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-800"
                  }`}
                >
                  <p className="whitespace-pre-wrap">{message.text}</p>
                  {message.role === "assistant" && message.provider ? (
                    <p className="mt-1 text-[11px] text-slate-500">
                      <Badge tone={message.provider === "ollama" ? "green" : "slate"}>{message.provider}</Badge>
                    </p>
                  ) : null}
                </div>
                {message.role === "user" ? (
                  <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-200 text-slate-700">
                    <User className="h-4 w-4" aria-hidden="true" />
                  </span>
                ) : null}
              </div>
            ))
          )}
          {busy ? (
            <p className="flex items-center gap-2 text-xs text-slate-500" role="status">
              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" /> Thinking with local AI…
            </p>
          ) : null}
        </div>

        <form
          className="mt-3 flex gap-2 border-t border-slate-100 pt-3"
          onSubmit={(event) => {
            event.preventDefault();
            void ask(input);
          }}
        >
          <label className="sr-only" htmlFor="assistant-input">
            Ask the career assistant
          </label>
          <input
            id="assistant-input"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            className={inputClass}
            placeholder="Ask about matches, gaps, applications, interviews…"
          />
          <button type="submit" disabled={busy || !input.trim()} className={buttonPrimary}>
            <Send className="h-4 w-4" aria-hidden="true" />
            Send
          </button>
        </form>
      </Card>
    </>
  );
}

export default function AssistantPage() {
  return (
    <AppShell>
      <AssistantContent />
    </AppShell>
  );
}
