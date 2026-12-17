import Link from "next/link";
import {
  ArrowRight,
  Bot,
  FileSearch,
  Gauge,
  Lock,
  ShieldCheck,
  Sparkles,
  Upload,
  Wand2,
} from "lucide-react";

const steps = [
  {
    icon: Upload,
    title: "Bring your resume",
    body: "PDF, DOCX or pasted text is parsed locally into a structured profile — skills, experience, education. Scanned images stay empty rather than invented.",
  },
  {
    icon: FileSearch,
    title: "Get matched, with reasons",
    body: "Every job gets an explainable score and a list of skills you already cover versus the ones you don't. No black-box percentage.",
  },
  {
    icon: Wand2,
    title: "Apply as yourself",
    body: "The Chrome extension fills the form from verified facts, flags anything it must not guess, and you press submit.",
  },
];

const features = [
  { icon: Gauge, title: "Explainable matching", body: "Deterministic scoring with matched and missing skills, plus an optional local-model explanation." },
  { icon: Bot, title: "MCP + agent queue", body: "Paste a list of job links; an agent can queue, open and prepare each application through MCP tools." },
  { icon: ShieldCheck, title: "Facts, not guesses", body: "Salary, sponsorship, clearance and legal declarations are always surfaced — never auto-filled." },
  { icon: Lock, title: "Local by default", body: "Ollama on your machine, SQLite on your disk. No account, no credits, no telemetry." },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-white">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-2">
          <Sparkles className="h-5 w-5 text-indigo-600" />
          <span className="text-lg font-semibold tracking-tight">JobPilot Pro</span>
        </div>
        <nav className="flex items-center gap-4 text-sm">
          <Link className="text-slate-600 hover:text-slate-900" href="/login">
            Sign in
          </Link>
          <Link
            className="rounded-full bg-slate-900 px-4 py-2 font-medium text-white hover:bg-slate-800"
            href="/signup"
          >
            Get started
          </Link>
        </nav>
      </header>

      <main>
        <section className="mx-auto max-w-4xl px-6 pb-16 pt-10 text-center">
          <span className="inline-flex items-center gap-2 rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">
            <Lock className="h-3 w-3" /> Local-first · free · no paid API required
          </span>
          <h1 className="mt-5 text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl">
            A job search desk that shows its work
          </h1>
          <p className="mx-auto mt-4 max-w-2xl text-base text-slate-600">
            JobPilot Pro scores jobs against your verified profile, tailors a resume from facts you already
            have, fills application forms in Chrome, and tracks every application — all on your machine.
          </p>
          <div className="mt-7 flex flex-wrap justify-center gap-3">
            <Link
              className="inline-flex items-center gap-2 rounded-full bg-indigo-600 px-6 py-3 text-sm font-medium text-white hover:bg-indigo-500"
              href="/signup"
            >
              Create a local account <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              className="inline-flex items-center gap-2 rounded-full border border-slate-300 px-6 py-3 text-sm font-medium text-slate-700 hover:border-slate-400"
              href="/login"
            >
              Sign in
            </Link>
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Runs against 127.0.0.1 with Ollama. Nothing is uploaded anywhere.
          </p>
        </section>

        <section className="border-y border-slate-100 bg-slate-50 py-14">
          <div className="mx-auto grid max-w-6xl gap-6 px-6 md:grid-cols-3">
            {steps.map((step) => (
              <div key={step.title} className="rounded-2xl border border-slate-200 bg-white p-6">
                <step.icon className="h-5 w-5 text-indigo-600" />
                <h2 className="mt-3 text-base font-semibold">{step.title}</h2>
                <p className="mt-1 text-sm text-slate-600">{step.body}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-6 py-16">
          <h2 className="text-center text-2xl font-semibold tracking-tight">Built for honest applications</h2>
          <p className="mx-auto mt-2 max-w-2xl text-center text-sm text-slate-600">
            The parts competitors paywall or keep opaque — matching, tailoring, autofill and tracking — are the
            parts here that run locally and show their evidence.
          </p>
          <div className="mt-8 grid gap-4 sm:grid-cols-2">
            {features.map((feature) => (
              <div key={feature.title} className="flex gap-3 rounded-xl border border-slate-200 p-5">
                <feature.icon className="mt-0.5 h-5 w-5 shrink-0 text-indigo-600" />
                <div>
                  <h3 className="text-sm font-semibold">{feature.title}</h3>
                  <p className="mt-1 text-sm text-slate-600">{feature.body}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-4xl px-6 pb-20 text-center">
          <h2 className="text-xl font-semibold">What it will never do</h2>
          <p className="mx-auto mt-2 max-w-2xl text-sm text-slate-600">
            It will not invent a salary, a certification, a visa status or a legal declaration. It will not
            bypass a CAPTCHA or a login wall. It will not submit an application without you.
          </p>
          <Link
            className="mt-6 inline-flex items-center gap-2 text-sm font-medium text-indigo-700 hover:text-indigo-600"
            href="/signup"
          >
            Start with your resume <ArrowRight className="h-4 w-4" />
          </Link>
        </section>
      </main>

      <footer className="border-t border-slate-200 py-6 text-center text-xs text-slate-500">
        JobPilot Pro · local-first job search and application desk
      </footer>
    </div>
  );
}
