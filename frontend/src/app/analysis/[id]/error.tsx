"use client";

import { ErrorState } from "@/components/ui/state";

export default function AnalysisError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <ErrorState error={error} onRetry={reset} />;
}
