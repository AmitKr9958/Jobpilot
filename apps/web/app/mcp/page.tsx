"use client";

import { useState } from "react";
import { Check, Copy, Plug, ShieldCheck, Terminal, Wrench } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Badge, Card, PageHeader, buttonSecondary } from "@/components/ui";

const VENV = String.raw`C:\Users\amitk\jobpilot-pro\backend\.venv\Scripts\python.exe`;
const SERVER = String.raw`C:\Users\amitk\jobpilot-pro\mcp\jobpilot_mcp.py`;

const CONFIG = `{
  "mcpServers": {
    "jobpilot": {
      "command": "${VENV}",
      "args": ["${SERVER}"],
      "env": {
        "JOBPILOT_API": "http://127.0.0.1:8000",
        "JOBPILOT_TOKEN_FILE": "${String.raw`C:\Users\amitk\jobpilot-pro\tmp\mcp-token.txt`}"
      }
    }
  }
}`;

const GROUPS: { title: string; blurb: string; tools: { name: string; detail: string; writes?: boolean }[] }[] = [
  {
    title: "Bulk queue",
    blurb: "Take a list of links and drive the human-assisted queue.",
    tools: [
      { name: "parse_links", detail: "dry run: URLs → portal, company hint, dedupe" },
      { name: "queue_links", detail: "import into the assisted queue (idempotent)", writes: true },
      { name: "list_queue", detail: "queue items by status" },
      { name: "queue_counts", detail: "counts per status" },
      { name: "open_next", detail: "open the next ready application in Chrome" },
      { name: "preview_item", detail: "build prepared answers for review" },
    ],
  },
  {
    title: "Jobs & matching",
    blurb: "Search, rank and explain — the same engine the web app uses.",
    tools: [
      { name: "search_jobs", detail: "keywords, location, remote, salary, type" },
      { name: "recommended_jobs", detail: "explained profile-matched feed" },
      { name: "match_score", detail: "one job vs profile, matched + missing skills" },
      { name: "save_job", detail: "save to the tracker", writes: true },
      { name: "get_profile", detail: "the verified profile autofill uses" },
      { name: "dashboard", detail: "application funnel and conversion" },
      { name: "get_job_details", detail: "full job record by id" },
      { name: "get_saved_jobs", detail: "jobs saved to the tracker" },
      { name: "get_application_status", detail: "one application record" },
      { name: "get_application_history", detail: "append-only status events" },
      { name: "get_skills_gap", detail: "matched vs missing skills for a job" },
      { name: "get_system_health", detail: "backend health and readiness" },
    ],
  },
  {
    title: "Resumes",
    blurb: "Everything that touches the resume, without inventing facts.",
    tools: [
      { name: "parse_resume_file", detail: "upload a PDF/DOCX/TXT by path", writes: true },
      { name: "parse_resume_text", detail: "parse resume text pasted in chat", writes: true },
      { name: "tailor_resume", detail: "per-job version via the configured local model", writes: true },
      { name: "create_profile_from_resume", detail: "parse → skills → profile (never invents a name)", writes: true },
    ],
  },
  {
    title: "AI drafting",
    blurb: "Grounded in verified facts; missing facts come back as questions.",
    tools: [
      { name: "generate_screening_answer", detail: "answer application questions with evidence" },
      { name: "generate_cover_letter", detail: "company-specific letter from the local model" },
    ],
  },
];

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className={buttonSecondary}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 1800);
        } catch {
          setCopied(false);
        }
      }}
    >
      {copied ? <Check className="mr-1 h-4 w-4" /> : <Copy className="mr-1 h-4 w-4" />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

export default function McpPage() {
  return (
    <AppShell>
      <PageHeader
        title="MCP server"
        description="Drive the whole job pipeline from an agent: paste links, search and match, open applications, review prepared answers. Local only — no public endpoint, no API keys."
        actions={<Badge tone="green">stdio · localhost</Badge>}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4" />
            <h2 className="text-sm font-semibold">Client configuration</h2>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Add this to any MCP client (DeepSeek Harness, Claude Code, Cursor). The token is read from a file
            per request, so a refreshed JWT never needs to live in the config.
          </p>
          <pre className="mt-3 overflow-auto rounded-lg bg-slate-950 p-4 text-[11px] leading-relaxed text-slate-100">
            {CONFIG}
          </pre>
          <div className="mt-3">
            <CopyButton text={CONFIG} />
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4" />
            <h2 className="text-sm font-semibold">Guarantees</h2>
          </div>
          <ul className="mt-2 space-y-2 text-xs text-slate-600">
            <li>Submitting is never an MCP action — you press submit in the browser.</li>
            <li>CAPTCHA, DataDome and login walls are reported, never bypassed.</li>
            <li>Answers trace to approved profile facts; unknown fields stay unknown.</li>
            <li>Runs against 127.0.0.1 only. No telemetry, no paid provider.</li>
          </ul>
          <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
            <Plug className="h-4 w-4" /> 24 tools
          </div>
        </Card>
      </div>

      <div className="mt-6 space-y-4">
        {GROUPS.map((group) => (
          <Card key={group.title} className="p-5">
            <div className="flex items-center gap-2">
              <Wrench className="h-4 w-4" />
              <h2 className="text-sm font-semibold">{group.title}</h2>
            </div>
            <p className="mt-1 text-xs text-slate-500">{group.blurb}</p>
            <div className="mt-3 grid gap-2 md:grid-cols-2">
              {group.tools.map((tool) => (
                <div
                  key={tool.name}
                  className="rounded-lg border border-slate-200 px-3 py-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <code className="text-xs font-semibold">{tool.name}</code>
                    {tool.writes ? <Badge tone="amber">writes</Badge> : null}
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-500">{tool.detail}</p>
                </div>
              ))}
            </div>
          </Card>
        ))}
      </div>

      <Card className="mt-4 p-5">
        <h2 className="text-sm font-semibold">The loop</h2>
        <ol className="mt-2 list-inside list-decimal space-y-1 text-xs text-slate-600">
          <li>Paste a list of job links into the agent.</li>
          <li>
            <code>parse_links</code> shows portals and duplicates; <code>queue_links</code> imports them.
          </li>
          <li>
            <code>open_next</code> opens the next ready application in Chrome and returns what the page shows.
          </li>
          <li>
            <code>preview_item</code> returns the prepared answers for your review.
          </li>
          <li>You submit in the browser; the tracker and audit log record it.</li>
        </ol>
      </Card>
    </AppShell>
  );
}
