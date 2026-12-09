"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bot,
  BriefcaseBusiness,
  ClipboardList,
  Clock,
  FileText,
  GitCompare,
  LayoutDashboard,
  LogOut,
  Search,
  Settings2,
  Sparkles,
  Target,
} from "lucide-react";
import type { ReactNode } from "react";
import { useRequireAuth } from "@/lib/auth";
import { Loading } from "./ui";

const navigation = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/recommended", label: "Recommended", icon: Target },
  { href: "/jobs", label: "Find jobs", icon: Search },
  { href: "/interview", label: "Interview prep", icon: ClipboardList },
  { href: "/interview/mock", label: "Mock interview", icon: ClipboardList },
  { href: "/assistant", label: "Career assistant", icon: Bot },
  { href: "/resume", label: "Resume studio", icon: FileText },
  { href: "/resume/compare", label: "Compare resumes", icon: GitCompare },
  { href: "/applications", label: "Applications", icon: BriefcaseBusiness },
  { href: "/automation", label: "Automation", icon: Clock },
  { href: "/settings", label: "AI & settings", icon: Settings2 },
];

export function AppShell({ children }: { children: ReactNode }) {
  const auth = useRequireAuth();
  const pathname = usePathname();

  if (!auth.ready || !auth.user) {
    return (
      <div className="flex min-h-screen items-center justify-center p-6">
        <Loading label="Checking your session…" />
      </div>
    );
  }

  return (
    <div className="min-h-screen lg:flex">
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white lg:flex lg:flex-col">
        <div className="flex h-16 items-center gap-2 border-b border-slate-200 px-5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Sparkles className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <p className="text-sm font-semibold tracking-tight">JobPilot Pro</p>
            <p className="text-[11px] text-slate-500">Local AI job desk</p>
          </div>
        </div>
        <nav className="flex-1 space-y-1 p-3" aria-label="Primary navigation">
          {navigation.map((item) => {
            const active = pathname === item.href;
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  active
                    ? "bg-indigo-50 text-indigo-700"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-slate-200 p-3">
          <p className="truncate px-2 text-xs text-slate-500" title={auth.user.email}>
            {auth.user.email}
          </p>
          <button
            type="button"
            onClick={auth.signOut}
            className="mt-2 flex w-full items-center gap-2 rounded-lg px-2 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            Sign out
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-slate-200 bg-white/95 px-4 backdrop-blur lg:h-16 lg:px-8">
          <Link href="/overview" className="flex items-center gap-2 lg:hidden">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-indigo-600 text-white">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
            <span className="text-sm font-semibold">JobPilot Pro</span>
          </Link>
          <p className="hidden text-sm text-slate-500 lg:block">
            Local-first AI. Nothing is submitted without your confirmation.
          </p>
          <button
            type="button"
            onClick={auth.signOut}
            className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 lg:hidden"
            aria-label="Sign out"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 lg:px-8 lg:py-8">
          {children}
        </main>

        <nav
          className="sticky bottom-0 z-20 grid grid-cols-6 border-t border-slate-200 bg-white lg:hidden"
          aria-label="Mobile navigation"
        >
          {navigation.map((item) => {
            const active = pathname === item.href;
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`flex flex-col items-center gap-1 py-2 text-[10px] font-medium ${
                  active ? "text-indigo-700" : "text-slate-500"
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {item.label === "Find jobs" ? "Jobs" : item.label === "AI & settings" ? "Settings" : item.label.split(" ")[0]}
              </Link>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
