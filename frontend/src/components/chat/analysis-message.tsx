"use client";

import { Ban, RotateCcw, XCircle } from "lucide-react";
import { useEffect } from "react";
import { Spark } from "@/components/layout/spark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { describeError } from "@/components/ui/state";
import { ProgressMeter } from "@/components/analysis/progress-meter";
import { StepList } from "@/components/analysis/step-list";
import { useAnalysis } from "@/hooks/use-analysis";
import { isActive, useAnalysisStatus, useCancelAnalysis, useRunAnalysis } from "@/hooks/use-analysis-status";
import { useElapsed, useStalled } from "@/hooks/use-elapsed";
import { ERROR_COPY } from "@/lib/constants/labels";
import { ChatReport } from "./chat-report";

export function AnalysisMessage({ analysisId, onOpenReadiness }: { analysisId: string; onOpenReadiness?: () => void }) {
  const status = useAnalysisStatus(analysisId);
  const analysis = useAnalysis(analysisId);
  const run = useRunAnalysis(analysisId);
  const cancel = useCancelAnalysis(analysisId);
  const s = status.data;
  const working = !!s && (isActive(s) || (s.workflow_state === "created" && !!s.job_id));
  const elapsed = useElapsed(s?.started_at ?? analysis.data?.created_at, working);
  const progressKey = s ? `${s.workflow_state}:${s.overall_progress}:${s.steps.map((x) => `${x.done ?? ""}/${x.total ?? ""}`).join(",")}` : "";
  const stalled = useStalled(progressKey, working);
  const pct = s ? Math.round(s.overall_progress * 100) : 0;

  // Keep the browser tab informative too, so progress is visible from another tab.
  useEffect(() => {
    if (!working) return;
    const before = document.title;
    document.title = `${pct}% · RADA is analyzing…`;
    return () => { document.title = before; };
  }, [working, pct]);

  if (status.isPending) return <Skeleton className="h-40 w-full" />;
  if (status.isError || !s) return <p role="alert" className="text-sm text-fail">{describeError(status.error).body}</p>;
  const mock = analysis.data?.llm_model === "mock-llm";

  return (
    <div className="space-y-3">
      {mock && <Badge tone="warn">Mock LLM · demo mode</Badge>}

      {working && (
        <div className="rounded-2xl border border-border bg-surface p-5 shadow-soft" aria-busy="true">
          <div className="flex items-center gap-2.5">
            <Spark spinning className="size-5" />
            <p className="text-sm font-medium text-fg">RADA is analyzing your question</p>
            <span className="ml-auto text-xs text-faint">This can take a few minutes</span>
          </div>
          <div className="mt-5 grid gap-6 sm:grid-cols-[1fr_12rem]">
            <StepList status={s} />
            <div className="flex flex-col justify-between gap-6">
              <ProgressMeter progress={s.overall_progress} elapsed={elapsed} />
              {s.cancel_requested ? <Badge tone="warn">Cancelling…</Badge> : <Button variant="danger" size="sm" loading={cancel.isPending} onClick={() => cancel.mutate()}>Cancel</Button>}
            </div>
          </div>
          {stalled && (
            <p role="status" className="mt-4 rounded-lg bg-accent-soft px-3 py-2 text-xs leading-relaxed text-muted">
              Still working. When the language model&apos;s rate limit is reached RADA waits and continues automatically. Progress is saved on the server, so you can leave this page and come back.
            </p>
          )}
        </div>
      )}

      {s.workflow_state === "created" && !s.job_id && (
        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-sm text-muted">This analysis hasn&apos;t started.</p>
          <Button className="mt-3" size="sm" loading={run.isPending} onClick={() => run.mutate({})}>Start analysis</Button>
        </div>
      )}

      {s.workflow_state === "failed" && (
        <div role="alert" className="rounded-2xl border border-fail/30 bg-fail/[0.04] p-5">
          <p className="flex items-center gap-2 font-medium"><XCircle className="size-4 text-fail" aria-hidden /> Analysis failed</p>
          <p className="mt-2 text-sm text-muted">RADA could not complete this workflow. {(s.error_code && ERROR_COPY[s.error_code]) ?? s.error_message ?? ""}</p>
          {s.error_code && <p className="mt-1 font-mono text-[11px] text-faint">{s.error_code}</p>}
          {s.error_code === "data_not_ready" && s.error_message && <p className="mt-2 text-sm text-fg">{s.error_message}</p>}
          <div className="mt-4 flex flex-wrap gap-2">
            {s.error_code === "data_not_ready" && onOpenReadiness && <Button size="sm" onClick={onOpenReadiness}>Open data readiness</Button>}
            <Button size="sm" variant="secondary" loading={run.isPending} onClick={() => run.mutate({})} icon={<RotateCcw className="size-3.5" aria-hidden />}>Retry</Button>
          </div>
        </div>
      )}

      {s.workflow_state === "cancelled" && (
        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="flex items-center gap-2 font-medium"><Ban className="size-4 text-muted" aria-hidden /> Analysis cancelled</p>
          <p className="mt-2 text-sm text-muted">The workflow was stopped before completion.</p>
          <Button className="mt-4" size="sm" variant="secondary" loading={run.isPending} onClick={() => run.mutate({})}>Run again</Button>
        </div>
      )}

      {s.workflow_state === "completed" && <ChatReport analysisId={analysisId} />}
      {run.isError && <p role="alert" className="text-sm text-fail">{describeError(run.error).body}</p>}
    </div>
  );
}
