"use client";

import { Loader2 } from "lucide-react";

export interface LoadingProps {
  label?: string;
  className?: string;
}

export function Loading({ label = "Loading…", className = "" }: LoadingProps) {
  return (
    <div className={`flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-4 text-slate-600 ${className}`}>
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}