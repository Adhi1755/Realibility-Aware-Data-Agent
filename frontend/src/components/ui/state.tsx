import { AlertTriangle, Inbox } from "lucide-react";
import type { ReactNode } from "react";
import { ApiError } from "@/lib/api/client";
import { ERROR_COPY } from "@/lib/constants/labels";
import { Button } from "./button";

export function describeError(err: unknown): { title: string; body: string; requestId?: string | null } {
  if (err instanceof ApiError) {
    const body = ERROR_COPY[err.code] ?? err.message;
    const title = err.status === 0 ? "Can't reach RADA" : err.status === 404 ? "Not found" : "Something went wrong.";
    return { title, body, requestId: err.requestId };
  }
  return { title: "Something went wrong.", body: "Please try again." };
}

export function ErrorState({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: string }) {
  const d = describeError(error);
  return (
    <div role="alert" className="mx-auto flex max-w-lg flex-col items-center gap-3 rounded-2xl border border-fail/25 bg-fail/[0.04] px-6 py-10 text-center">
      <AlertTriangle className="size-7 text-fail" aria-hidden />
      <h2 className="text-lg font-normal">{title ?? d.title}</h2>
      <p className="text-sm text-muted">{d.body}</p>
      {d.requestId && <p className="font-mono text-xs text-faint">Request ID: {d.requestId}</p>}
      {onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-3 rounded-2xl border border-dashed border-border-strong px-6 py-12 text-center">
      <Inbox className="size-6 text-faint" aria-hidden />
      <h2 className="text-base font-normal">{title}</h2>
      {body && <p className="text-sm text-muted">{body}</p>}
      {action}
    </div>
  );
}
