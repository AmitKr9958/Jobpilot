"use client";

import React from "react";

const TONE_CLASSES: Record<string, string> = {
  green: "bg-emerald-100 text-emerald-800",
  amber: "bg-amber-100 text-amber-800",
  red: "bg-red-100 text-red-800",
  indigo: "bg-indigo-100 text-indigo-800",
  slate: "bg-slate-100 text-slate-800",
};

export interface BadgeProps {
  tone?: "green" | "amber" | "red" | "indigo" | "slate";
  children: React.ReactNode;
  className?: string;
}

export function Badge({ tone = "slate", children, className = "" }: BadgeProps) {
  const classes = `inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]} ${className}`;
  return <span className={classes}>{children as React.ReactNode}</span>;
}