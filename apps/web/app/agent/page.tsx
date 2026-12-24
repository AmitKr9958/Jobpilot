"use client";

import { AppShell } from "@/components/app-shell";
import { AgentDashboard } from "@/components/agent-dashboard";

/**
 * Autonomous Application Agent dashboard.
 *
 * Everything on this page is backed by the planned ``/api/v1/agent/*`` API.
 * While the backend is still landing the page explains what is unavailable and
 * never renders sample data.
 */
export default function AgentPage() {
  return (
    <AppShell>
      <AgentDashboard />
    </AppShell>
  );
}
