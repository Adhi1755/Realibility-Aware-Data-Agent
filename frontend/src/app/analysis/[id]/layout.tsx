import type { ReactNode } from "react";
import { AuthGate } from "@/components/auth/auth-gate";
import { AnalysisShell } from "@/components/layout/analysis-shell";

export default async function AnalysisLayout({ children, params }: { children: ReactNode; params: Promise<{ id: string }> }) {
  const { id } = await params;
  // Plain JSX children only: this is a Server Component, so no functions may be passed to the client AuthGate.
  return (
    <AuthGate>
      <AnalysisShell id={id}>
        <div id="main">{children}</div>
      </AnalysisShell>
    </AuthGate>
  );
}
