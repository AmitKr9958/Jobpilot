"use client";

import { AlertCircle } from "lucide-react";

export interface ErrorBannerProps {
  message: string;
  className?: string;
}

export function ErrorBanner({ message, className = "" }: ErrorBannerProps) {
  const classes = `flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800 ${className}`;
  return (
    <div className={classes} role="alert">
      <AlertCircle className="h-4 w-4 flex-shrink-0" aria-hidden="true" />
      <span>{message}</span>
    </div>
  );
}