"use client";

import { ErrorState } from "@/components/ui/state";

export default function RootError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <div className="grid min-h-dvh place-items-center px-5"><ErrorState error={error} onRetry={reset} /></div>;
}
