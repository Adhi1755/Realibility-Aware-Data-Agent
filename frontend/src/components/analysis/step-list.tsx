"use client";

import { Check, Circle, Minus, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { gsap } from "@/lib/gsap";
import { WORKFLOW_STEPS } from "@/lib/constants/labels";
import { cn } from "@/lib/utils/cn";
import type { StepInfo, WorkflowState, WorkflowStatus } from "@/types/api";

function StepIcon({ status }: { status: StepInfo["status"] }) {
  const ref = useRef<HTMLSpanElement>(null);
  const prev = useRef(status);
  useEffect(() => {
    if (prev.current !== status && ref.current && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      gsap.fromTo(ref.current, { scale: 0.5, opacity: 0.4 }, { scale: 1, opacity: 1, duration: 0.35, ease: "back.out(2)" });
    }
    prev.current = status;
  }, [status]);

  const base = "grid size-7 shrink-0 place-items-center rounded-full border";
  const icon =
    status === "completed" || status === "skipped" ? <span className={cn(base, "border-ok/40 bg-ok/10 text-ok")}><Check className="size-4" aria-hidden /></span>
    : status === "running" ? (
      <span className={cn(base, "border-accent/25 bg-accent-soft")}>
        <span className="ring-spin size-4 rounded-full border-2 border-accent/25 border-t-accent" aria-hidden />
      </span>
    )
    : status === "failed" ? <span className={cn(base, "border-fail/40 bg-fail/10 text-fail")}><X className="size-4" aria-hidden /></span>
    : status === "cancelled" ? <span className={cn(base, "border-border-strong text-muted")}><Minus className="size-4" aria-hidden /></span>
    : <span className={cn(base, "border-border text-faint")}><Circle className="size-2.5" aria-hidden /></span>;
  return <span ref={ref} className="inline-flex">{icon}</span>;
}

const STATUS_TEXT: Record<StepInfo["status"], string> = {
  pending: "Pending", running: "In progress", completed: "Completed", skipped: "Skipped", failed: "Failed", cancelled: "Cancelled",
};

/** What the backend is doing right now, in plain words (shown only while the step runs). */
const ACTIVE_COPY: Partial<Record<WorkflowState, string>> = {
  planning: "Asking the language model to design the analysis…",
  primary_analysis: "Fitting the model on your data…",
  generating_specifications: "Choosing defensible analytical variations…",
  running_multiverse: "specifications run",
  auditing: "specifications audited",
  calculating_reliability: "Scoring stability and sensitivity…",
};

function SubProgress({ done, total }: { done?: number | null; total?: number | null }) {
  const known = !!total && total > 0 && done != null;
  const pct = known ? Math.max(0, Math.min(100, (done! / total!) * 100)) : 0;
  return (
    <div className={cn("mt-2 h-1 w-full max-w-64 overflow-hidden rounded-full bg-hover", !known && "bar-indeterminate")} aria-hidden>
      {known && <div className="bar-shimmer h-full rounded-full bg-accent transition-[width] duration-500 ease-out" style={{ width: `${pct}%` }} />}
    </div>
  );
}

export function StepList({ status }: { status: WorkflowStatus }) {
  return (
    <ol className="space-y-1" aria-label="Workflow steps">
      {WORKFLOW_STEPS.map((def, i) => {
        const s = status.steps.find((x) => x.step === def.id);
        if (!s) return null;
        const running = s.status === "running";
        const counted = def.id === "running_multiverse" || def.id === "auditing";
        const text = running
          ? counted && s.total ? `${s.done ?? 0} of ${s.total} ${ACTIVE_COPY[def.id]}` : counted ? "Starting…" : ACTIVE_COPY[def.id]
          : s.detail ?? (s.status === "pending" ? "" : def.blurb);
        return (
          <li key={def.id} className="relative flex gap-4 pb-5 last:pb-0" aria-current={running ? "step" : undefined}>
            {i < WORKFLOW_STEPS.length - 1 && <span aria-hidden className="absolute left-3.5 top-8 h-[calc(100%-1.75rem)] w-px bg-border" />}
            <StepIcon status={s.status} />
            <div className="min-w-0 flex-1 pt-0.5">
              <p className={cn("text-sm font-medium", s.status === "pending" ? "text-faint" : "text-fg")}>
                {def.label} <span className="sr-only">— {STATUS_TEXT[s.status]}</span>
              </p>
              <p className={cn("mt-0.5 text-[13px] text-muted", running && "soft-pulse")} aria-live={running ? "polite" : undefined}>{text}</p>
              {running && <SubProgress done={counted ? s.done : null} total={counted ? s.total : null} />}
              {running && def.id === "auditing" && (
                <p className="mt-1.5 text-xs text-faint">Each one gets a reproducibility re-run and an independent review.</p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
