"use client";

import { Ban, CheckCircle2, Play, RotateCcw, XCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { Card, Eyebrow } from "@/components/ui/card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { describeError, ErrorState } from "@/components/ui/state";
import { useAnalysis } from "@/hooks/use-analysis";
import { useElapsed } from "@/hooks/use-elapsed";
import { isActive, useAnalysisStatus, useCancelAnalysis, useRunAnalysis } from "@/hooks/use-analysis-status";
import { ERROR_COPY } from "@/lib/constants/labels";
import { fmtDate } from "@/lib/utils/format";
import type { WorkflowStatus } from "@/types/api";
import { ProgressMeter } from "./progress-meter";
import { StepList } from "./step-list";

function Terminal({ tone, icon, title, body, children }: { tone: "fail" | "neutral"; icon: React.ReactNode; title: string; body: string; children: React.ReactNode }) {
  return (
    <Card className={tone === "fail" ? "border-fail/25 p-8" : "p-8"} role="status">
      <div className="flex items-start gap-4">
        {icon}
        <div className="min-w-0">
          <h2 className="text-xl font-normal">{title}</h2>
          <p className="mt-2 text-sm text-muted">{body}</p>
          <div className="mt-6 flex flex-wrap gap-3">{children}</div>
        </div>
      </div>
    </Card>
  );
}

export function WorkflowView({ id }: { id: string }) {
  const router = useRouter();
  const status = useAnalysisStatus(id);
  const analysis = useAnalysis(id);
  const run = useRunAnalysis(id);
  const cancel = useCancelAnalysis(id);
  const prev = useRef<string | undefined>(undefined);
  const [redirecting, setRedirecting] = useState(false);
  const s = status.data;
  const working = !!s && (isActive(s) || (s.workflow_state === "created" && !!s.job_id));
  const elapsed = useElapsed(s?.started_at ?? analysis.data?.created_at, working);

  // Hand over to the report only if the user actually watched the workflow finish.
  useEffect(() => {
    if (s && prev.current && isActive({ workflow_state: prev.current as WorkflowStatus["workflow_state"] }) && s.workflow_state === "completed") {
      setRedirecting(true);
      const t = setTimeout(() => router.push(`/analysis/${id}/report`), 1400);
      return () => clearTimeout(t);
    }
    prev.current = s?.workflow_state;
  }, [s, id, router]);

  if (status.isPending) return <PageSkeleton label="Loading analysis" />;
  if (status.isError) return <ErrorState error={status.error} onRetry={() => status.refetch()} />;
  if (!s) return null;

  const question = analysis.data?.question;
  const state = s.workflow_state;
  const startAgain = () => run.mutate({});
  const runError = run.error ? describeError(run.error).body : null;

  return (
    <div className="space-y-8">
      <header>
        <Eyebrow>{isActive(s) ? "RADA is analyzing your question" : "Analysis"}</Eyebrow>
        <h1 className="mt-3 max-w-3xl text-3xl font-normal leading-tight sm:text-4xl">
          {question ?? <span className="text-faint">Loading question…</span>}
        </h1>
        <p className="mt-3 text-xs text-faint">Started {fmtDate(s.started_at ?? analysis.data?.created_at, true)}</p>
      </header>

      {state === "created" && !s.job_id && (
        <Terminal tone="neutral" icon={<Play className="size-6 text-accent" aria-hidden />} title="Ready to run" body="This analysis hasn't been started yet. RADA will plan the analysis, test 20–30 specifications, audit them and score reliability.">
          <Button onClick={startAgain} loading={run.isPending}>Start analysis</Button>
        </Terminal>
      )}

      {(isActive(s) || (state === "created" && !!s.job_id)) && (
        <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
          <Card className="p-6 sm:p-8"><StepList status={s} /></Card>
          <Card className="flex flex-col justify-between gap-8 p-6 sm:p-8">
            <ProgressMeter progress={s.overall_progress} elapsed={elapsed} />
            <div>
              {s.cancel_requested ? (
                <Badge tone="warn">Cancelling…</Badge>
              ) : (
                <Button variant="danger" size="sm" loading={cancel.isPending} onClick={() => cancel.mutate()}>Cancel analysis</Button>
              )}
              {cancel.isError && <p role="alert" className="mt-2 text-xs text-fail">{describeError(cancel.error).body}</p>}
            </div>
          </Card>
        </div>
      )}

      {state === "completed" && (
        <Card className="border-ok/25 p-8" role="status">
          <div className="flex items-start gap-4">
            <CheckCircle2 className="size-6 shrink-0 text-ok" aria-hidden />
            <div>
              <h2 className="text-xl font-normal">Analysis complete</h2>
              <p className="mt-2 text-sm text-muted">Every specification was run, audited and scored.{redirecting ? " Opening the report…" : ""}</p>
              <div className="mt-6 flex flex-wrap gap-3">
                <ButtonLink href={`/analysis/${id}/report`}>View reliability report</ButtonLink>
                <ButtonLink href={`/analysis/${id}/provenance`} variant="secondary">Provenance</ButtonLink>
              </div>
            </div>
          </div>
        </Card>
      )}

      {state === "failed" && (
        <Terminal tone="fail" icon={<XCircle className="size-6 shrink-0 text-fail" aria-hidden />} title="Analysis failed"
          body={`RADA could not complete this workflow. ${(s.error_code && ERROR_COPY[s.error_code]) ?? s.error_message ?? ""}`}>
          <Button onClick={startAgain} loading={run.isPending} icon={<RotateCcw className="size-4" aria-hidden />}>Retry</Button>
          <ButtonLink href="/chat" variant="secondary">New chat</ButtonLink>
          {s.error_code && <p className="w-full font-mono text-xs text-faint">{s.error_code}{s.error_message && s.error_code !== s.error_message ? ` — ${s.error_message}` : ""}</p>}
        </Terminal>
      )}

      {state === "cancelled" && (
        <Terminal tone="neutral" icon={<Ban className="size-6 shrink-0 text-muted" aria-hidden />} title="Analysis cancelled" body="The workflow was stopped before completion.">
          <Button onClick={startAgain} loading={run.isPending}>Run again</Button>
          <Link href="/chat" className="inline-flex h-10 items-center text-sm text-muted hover:text-fg">Back to chat</Link>
        </Terminal>
      )}

      {runError && <p role="alert" className="text-sm text-fail">{runError}</p>}

      {!isActive(s) && state !== "created" && s.steps.some((x) => x.status !== "pending") && (
        <Card className="p-6 sm:p-8"><Eyebrow className="mb-5">Steps</Eyebrow><StepList status={s} /></Card>
      )}
    </div>
  );
}
