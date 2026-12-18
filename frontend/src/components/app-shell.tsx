"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  Activity,
  BarChart3,
  Bell,
  Bookmark,
  Bot,
  BriefcaseBusiness,
  ClipboardList,
  Clock,
  FileSignature,
  FileText,
  GitCompare,
  History,
  LayoutDashboard,
  ListPlus,
  LogOut,
  Menu,
  Plug,
  Search,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Target,
  TrendingUp,
  UserRound,
  X,
} from "lucide-react";
import type { ComponentType, ReactNode } from "react";
import { useRequireAuth } from "@/lib/auth";
import { Loading } from "./ui";

type NavIcon = ComponentType<{ className?: string; "aria-hidden"?: boolean | "true" | "false" }>;

interface NavItem {
  href: string;
  label: string;
  icon: NavIcon;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

/**
 * Primary navigation. The first four groups hold the twelve required product
 * destinations in their documented order; everything already shipped lives in
 * the trailing "More" group so no working route is removed.
 */
const navigationGroups: NavGroup[] = [
  {
    label: "Job search",
    items: [
      { href: "/overview", label: "Dashboard", icon: LayoutDashboard },
      { href: "/jobs", label: "Discover Jobs", icon: Search },
      { href: "/saved-jobs", label: "Saved Jobs", icon: Bookmark },
      { href: "/applications", label: "My Applications", icon: BriefcaseBusiness },
    ],
  },
  {
    label: "Profile & documents",
    items: [
      { href: "/profile", label: "My Profile", icon: UserRound },
      { href: "/resume", label: "My Résumés", icon: FileText },
      { href: "/cover-letters", label: "Cover Letters", icon: FileSignature },
    ],
  },
  {
    label: "AI & preparation",
    items: [
      { href: "/agent", label: "Application Agent", icon: Bot },
      { href: "/settings", label: "AI Settings", icon: Settings2 },
      { href: "/interview", label: "Interview Preparation", icon: ClipboardList },
    ],
  },
  {
    label: "Insights & account",
    items: [
      { href: "/analytics", label: "Analytics", icon: BarChart3 },
      { href: "/notifications", label: "Notifications", icon: Bell },
      { href: "/settings/preferences", label: "Settings", icon: SlidersHorizontal },
    ],
  },
  {
    label: "More",
    items: [
      { href: "/recommended", label: "Recommended", icon: Target },
      { href: "/interview/mock", label: "Mock interview", icon: ClipboardList },
      { href: "/assistant", label: "Career assistant", icon: Bot },
      { href: "/resume/compare", label: "Compare resumes", icon: GitCompare },
      { href: "/automation", label: "Automation", icon: Clock },
      { href: "/mcp", label: "MCP Server", icon: Plug },
      { href: "/ops", label: "Operations", icon: Activity },
      { href: "/queue", label: "Bulk apply queue", icon: ListPlus },
      { href: "/skills", label: "Skills gap", icon: TrendingUp },
      { href: "/activity", label: "Activity", icon: History },
      { href: "/admin", label: "Administration", icon: ShieldCheck },
    ],
  },
];

const allNavItems: NavItem[] = navigationGroups.flatMap((group) => group.items);

/**
 * Mobile keeps five primary destinations in the bottom bar; the "More" entry
 * opens a sheet with every remaining destination, so no route is unreachable
 * below the `lg` breakpoint.
 */
const mobilePrimaryHrefs = [
  "/overview",
  "/jobs",
  "/applications",
  "/profile",
  "/settings",
];

const mobileNavigation: NavItem[] = mobilePrimaryHrefs
  .map((href) => allNavItems.find((item) => item.href === href))
  .filter((item): item is NavItem => Boolean(item));

const mobileShortLabels: Record<string, string> = {
  "/overview": "Dashboard",
  "/jobs": "Discover",
  "/applications": "Applications",
  "/profile": "Profile",
  "/settings": "AI",
};

/**
 * Resolve exactly one active destination.
 *
 * A link is a candidate when the pathname equals it or sits beneath it, so
 * ``/settings/preferences`` is a candidate for both ``/settings`` and itself.
 * The longest candidate wins, which highlights the most specific entry — the
 * "Settings" link for ``/settings/preferences`` and "AI Settings" for
 * ``/settings``.
 */
function findActiveHref(pathname: string | null): string | null {
  if (!pathname) return null;
  let best: string | null = null;
  for (const item of allNavItems) {
    const matches = pathname === item.href || pathname.startsWith(`${item.href}/`);
    if (!matches) continue;
    if (best === null || item.href.length > best.length) best = item.href;
  }
  return best;
}

function focusableIn(container: HTMLElement | null): HTMLElement[] {
  if (!container) return [];
  return Array.from(
    container.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ),
  ).filter((element) => element.offsetParent !== null);
}

export function AppShell({ children }: { children: ReactNode }) {
  const auth = useRequireAuth();
  const pathname = usePathname();
  const activeHref = findActiveHref(pathname);
  const [moreOpen, setMoreOpen] = useState(false);
  const moreButtonRef = useRef<HTMLButtonElement | null>(null);
  const sheetRef = useRef<HTMLDivElement | null>(null);
  const wasOpenRef = useRef(false);

  // Dialog behaviour: Esc closes, Tab is trapped, body scroll is locked, focus
  // lands on the first destination and returns to the trigger on close. Every
  // link in the sheet also closes it explicitly.
  useEffect(() => {
    if (!moreOpen) {
      if (wasOpenRef.current) moreButtonRef.current?.focus();
      wasOpenRef.current = false;
      return;
    }
    wasOpenRef.current = true;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const timer = window.setTimeout(() => {
      const first = focusableIn(sheetRef.current)[0];
      first?.focus();
    }, 0);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMoreOpen(false);
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = focusableIn(sheetRef.current);
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [moreOpen]);

  if (!auth.ready || !auth.user) {
    return (
      <div className="flex min-h-screen items-center justify-center p-6">
        <Loading label="Checking your session…" />
      </div>
    );
  }

  const moreActive = activeHref !== null && !mobilePrimaryHrefs.includes(activeHref);

  return (
    <div className="min-h-screen lg:flex">
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="flex h-16 shrink-0 items-center gap-2 border-b border-slate-200 px-5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Sparkles className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <p className="text-sm font-semibold tracking-tight">JobPilot Pro</p>
            <p className="text-[11px] text-slate-500">Local AI job desk</p>
          </div>
        </div>
        <nav
          className="flex-1 overflow-y-auto p-3"
          aria-label="Primary navigation"
        >
          {navigationGroups.map((group, groupIndex) => (
            <div key={group.label} className={groupIndex === 0 ? "" : "mt-4"}>
              <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                {group.label}
              </p>
              <ul className="space-y-1">
                {group.items.map((item) => {
                  const active = activeHref === item.href;
                  const Icon = item.icon;
                  return (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        aria-current={active ? "page" : undefined}
                        className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                          active
                            ? "bg-indigo-50 text-indigo-700"
                            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                        }`}
                      >
                        <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                        <span className="truncate">{item.label}</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
        <div className="mt-auto shrink-0 border-t border-slate-200 p-3">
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
          {mobileNavigation.map((item) => {
            const active = activeHref === item.href;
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
                <span className="truncate">{mobileShortLabels[item.href] || item.label}</span>
              </Link>
            );
          })}
          <button
            ref={moreButtonRef}
            type="button"
            onClick={() => setMoreOpen(true)}
            aria-haspopup="dialog"
            aria-expanded={moreOpen}
            aria-current={moreActive ? "page" : undefined}
            className={`flex flex-col items-center gap-1 py-2 text-[10px] font-medium ${
              moreActive ? "text-indigo-700" : "text-slate-500"
            }`}
          >
            <Menu className="h-4 w-4" aria-hidden="true" />
            <span>More</span>
          </button>
        </nav>
      </div>

      {moreOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="absolute inset-0 bg-slate-900/40"
            aria-hidden="true"
            onClick={() => setMoreOpen(false)}
          />
          <div
            ref={sheetRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="mobile-more-title"
            className="absolute inset-x-0 bottom-0 max-h-[85vh] overflow-y-auto rounded-t-2xl border-t border-slate-200 bg-white p-4 shadow-2xl"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 id="mobile-more-title" className="text-sm font-semibold text-slate-900">
                All destinations
              </h2>
              <button
                type="button"
                onClick={() => setMoreOpen(false)}
                aria-label="Close navigation menu"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            <div className="mt-3 space-y-4 pb-2">
              {navigationGroups.map((group) => (
                <div key={group.label}>
                  <p className="px-1 pb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                    {group.label}
                  </p>
                  <ul className="space-y-1">
                    {group.items.map((item) => {
                      const active = activeHref === item.href;
                      const Icon = item.icon;
                      return (
                        <li key={item.href}>
                          <Link
                            href={item.href}
                            aria-current={active ? "page" : undefined}
                            onClick={() => setMoreOpen(false)}
                            className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${
                              active
                                ? "bg-indigo-50 text-indigo-700"
                                : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                            }`}
                          >
                            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                            <span className="truncate">{item.label}</span>
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
