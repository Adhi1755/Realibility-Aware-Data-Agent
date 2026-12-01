"use client";

import { Check, Copy, RotateCcw } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Spark } from "@/components/layout/spark";

export function UserRow({ children }: { children: ReactNode }) {
  return (
    <div className="msg-in flex justify-end">
      <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-3xl bg-user px-5 py-3 text-[15px] leading-relaxed text-fg">{children}</div>
    </div>
  );
}

function ActionButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return <button type="button" onClick={onClick} aria-label={label} title={label} className="grid size-8 place-items-center rounded-lg text-faint transition-colors hover:bg-hover hover:text-fg">{children}</button>;
}

/** Assistant replies sit on the page (no bubble) beside the RADA mark, with Claude-style copy / retry actions underneath. */
export function AssistantRow({ children, label = "RADA", getCopyText, onRetry }: { children: ReactNode; label?: string; getCopyText?: () => string | undefined; onRetry?: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    const text = getCopyText?.();
    if (!text) return;
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1600); } catch { /* clipboard blocked: nothing to do */ }
  };
  return (
    <div className="msg-in flex gap-3" role="article" aria-label={`${label} message`}>
      <span className="mt-1 grid size-7 shrink-0 place-items-center rounded-full bg-accent-soft"><Spark className="size-4" /></span>
      <div className="min-w-0 flex-1 space-y-4">
        {children}
        {(getCopyText || onRetry) && (
          <div className="-ml-2 flex items-center gap-0.5">
            {getCopyText && <ActionButton label={copied ? "Copied" : "Copy"} onClick={() => void copy()}>{copied ? <Check className="size-4 text-ok" aria-hidden /> : <Copy className="size-4" aria-hidden />}</ActionButton>}
            {onRetry && <ActionButton label="Retry this question" onClick={onRetry}><RotateCcw className="size-4" aria-hidden /></ActionButton>}
          </div>
        )}
      </div>
    </div>
  );
}

export const prose = "text-[15.5px] leading-[1.75] text-fg";

export function ThinkingRow() {
  return (
    <div role="status" aria-label="RADA is working" className="msg-in flex items-start gap-3 text-muted">
      <span className="mt-0.5 grid size-7 place-items-center rounded-full bg-accent-soft"><Spark spinning className="size-4" /></span>
      <div className="w-56 pt-1.5">
        <p className="flex items-center text-sm">Working on it<span className="think-dots ml-1.5" aria-hidden><span /><span /><span /></span></p>
        <div className="think-bar mt-2.5" aria-hidden />
      </div>
    </div>
  );
}
