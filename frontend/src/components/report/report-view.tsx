"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { ButtonLink } from "@/components/ui/button";
import { Card, Eyebrow } from "@/components/ui/card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/state";
import { useAnalysisReport, useJobs } from "@/hooks/use-analysis-report";
import { ApiError } from "@/lib/api/client";
import { DIMENSION_LABEL } from "@/lib/constants/labels";
import { parseComparison } from "@/lib/schemas/comparison";
import { AuditSummary } from "./audit-summary";
import { ConclusionStability } from "./conclusion-stability";
import { EffectStability } from "./effect-stability";
import { PrimaryResult } from "./primary-result";
import { ReliabilitySection } from "./reliability-section";
import { ReportHero } from "./report-hero";
import { RerunButton } from "./rerun-button";
import { ReproductionCheck } from "./reproduction-check";

export function ReportView({ id }: { id: string }) {
  const q = useAnalysisReport(id);
  const jobs = useJobs(id);

  if (q.isPending) return <PageSkeleton label="Loading report" />;
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 409) {
      return <EmptyState title="The report isn't ready yet" body="Run the analysis first, or wait for the workflow to finish." action={<ButtonLink href={`/analysis/${id}`} variant="secondary">Go to the workflow</ButtonLink>} />;
    }
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }

  const report = q.data;
  const h = report.headline;
  const latest = jobs.data?.items[0];
  const comparison = latest?.kind === "rerun" ? parseComparison(latest.comparison) : null;
  const factor = report.sensitivity.main_sensitivity_factor;

  if (h.valid_runs === 0) {
    return (
      <div className="space-y-8">
        <header><Eyebrow>Analysis complete</Eyebrow><h1 className="mt-3 max-w-3xl text-3xl font-normal sm:text-4xl">{report.question}</h1></header>
        <Card className="border-fail/25 p-8" role="alert">
          <h2 className="text-xl font-normal">Reliability could not be established</h2>
          <p className="mt-3 max-w-xl text-sm leading-relaxed text-muted">None of the analytical specifications passed the audit. RADA cannot support a reliable conclusion from this analysis.</p>
          <p className="mt-4 text-sm text-muted">{h.summary}</p>
          <div className="mt-6 flex flex-wrap gap-3"><ButtonLink href={`/analysis/${id}/audit`} variant="secondary">See why runs were rejected</ButtonLink><RerunButton id={id} /></div>
        </Card>
        <AuditSummary audit={report.audit} href={`/analysis/${id}/audit`} />
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <ReportHero report={report} />
      <PrimaryResult report={report} />
      <ReliabilitySection report={report} />
      <div className="grid gap-8 lg:grid-cols-2">
        <ConclusionStability report={report} />
        <EffectStability report={report} />
      </div>

      <Card className="p-6 sm:p-8">
        <Eyebrow>What could change my conclusion?</Eyebrow>
        {factor ? (
          <>
            <p className="mt-3 text-sm text-muted">Primary sensitivity factor</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight">{DIMENSION_LABEL[factor] ?? factor}</p>
            <p className="mt-2 max-w-2xl text-sm text-muted">This is the analytical choice that moves the estimates the most. It is a relative ranking, not a statement about practical importance.</p>
          </>
        ) : <p className="mt-3 text-sm text-muted">No analytical choice measurably changed the estimates.</p>}
        <div className="mt-6 flex flex-wrap gap-3">
          <ButtonLink href={`/analysis/${id}/sensitivity`} variant="secondary">Sensitivity <ArrowRight className="size-4" aria-hidden /></ButtonLink>
          <ButtonLink href={`/analysis/${id}/specification-curve`} variant="secondary">Specification curve <ArrowRight className="size-4" aria-hidden /></ButtonLink>
        </div>
      </Card>

      <AuditSummary audit={report.audit} href={`/analysis/${id}/audit`} />
      {comparison && <ReproductionCheck comparison={comparison} totalRuns={h.total_runs} />}

      <Card className="flex flex-wrap items-center justify-between gap-4 p-6">
        <div>
          <p className="text-sm font-medium">Transparency</p>
          <p className="text-sm text-muted">Every number above can be traced back to the data and configuration that produced it.</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Link href={`/analysis/${id}/provenance`} className="text-sm text-accent hover:underline">View provenance →</Link>
          <RerunButton id={id} />
        </div>
      </Card>
      <p className="text-center text-xs text-faint">{report.disclaimer}</p>
    </div>
  );
}
