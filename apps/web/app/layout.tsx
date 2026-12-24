import type { Metadata } from "next";
import React from "react";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";

export const metadata: Metadata = {
  title: "JobPilot Pro",
  description:
    "Private, local-AI job search, resume tailoring and application tracking.",
  // Browsers otherwise request /favicon.ico (404) instead of the app icon route.
  icons: { icon: "/icon.svg" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
        {React.createElement(AuthProvider, null, children)}
      </body>
    </html>
  );
}
