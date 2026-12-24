"use client";

import React from "react";
import { Search } from "lucide-react";

export interface EmptyStateProps {
  title: string;
  description: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}

export function EmptyState({
  title,
  description,
  action,
  icon = <Search className="h-8 w-8 text-slate-400" />,
}: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 p-6 text-center">
      <div className="rounded-full bg-slate-100 p-3">{icon}</div>
      <div>
        <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
        <p className="mt-1 text-sm text-slate-500">{description}</p>
      </div>
      {action ? (
        <div className="mt-2">{action}</div>
      ) : null}
    </div>
  );
}