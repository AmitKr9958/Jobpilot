"use client";

import React from "react";

export interface CardProps {
  children: React.ReactNode;
  className?: string;
}

export function Card({ children, className = "" }: CardProps) {
  const classes = `rounded-lg border border-slate-200 bg-white ${className}`;
  return <div className={classes}>{children}</div>;
}