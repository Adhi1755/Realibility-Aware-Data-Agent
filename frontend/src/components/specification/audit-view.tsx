"use client";

import { Suspense, useMemo, useState } from "react";
import { AuditSummary } from "@/components/report/audit-summary";
import { Badge, verdictTone } from "@/components/ui/badge";
import { Card, Eyebrow } from "@/components/ui/card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/state";
import { useAnalysisReport, useAudits, useRuns } from "@/hooks/use-analysis-report";
import { ApiError } from "@/lib/api/client";
import { VERDICT_LABEL } from "@/lib/constants/labels";
import { cn } from "@/lib/utils/cn";
import { fmtP, fmtSigned } from "@/lib/utils/format";
import { covariateText, levelName, specNo } from "@/lib/utils/spec";
import { RunDetailDrawer } from "./run-detail";
import { useRunParam } from "./use-run-param";

const FILTERS = [["ALL", "All"], ["PASS", "Pass"], ["PASS_WITH_WARNING", "Warning"], ["FAIL", "Fail"]] as const;

function Inner({ id }: { id: string }) {
  const report = useAnalysisReport(id);
  const runs = useRuns(id, report.isSuccess);
  const audits = useAudits(id, report.isSuccess);
  const { runId, open, close } = useRunParam();
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("ALL");

  const rows = useMemo(() => {
    const byRun = new Map(audits.data?.items.map((a) => [a.run_id, a]));
    return (runs.data?.items ?? []).map((r) => ({ run: r, audit: byRun.get(r.id) }));
  }, [runs.data, audits.data]);

  if (report.isPending) return <PageSkeleton label="Loading audit" />;
  if (report.isError) {
    return report.error instanceof ApiError && report.error.status === 409
      ? <EmptyState title="The audit isn't ready yet" body="It appears once the workflow has finished." />
      : <ErrorState error={report.error} onRetry={() => report.refetch()} />;
  }
  const shown = rows.filter((r) => filter === "ALL" || r.audit?.verdict === filter);

  return (
    <div className="space-y-8">
      <header>
        <Eyebrow>Independent audit</Eyebrow>
        <h1 className="mt-3 text-3xl font-normal sm:text-5xl">What did the auditor find?</h1>
        <p className="mt-4 max-w-2xl text-muted">Every specification passes deterministic checks, a reproducibility re-run and a methodological review. Failures are excluded from every stability measure.</p>
      </header>
      <AuditSummary audit={report.data.audit} />

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 p-6 pb-4">
          <Eyebrow>Specifications</Eyebrow>
          <div className="flex gap-1" role="group" aria-label="Filter by verdict">
            {FILTERS.map(([k, label]) => (
              <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}
                className={cn("rounded-md px-3 py-1.5 text-xs font-medium", filter === k ? "bg-hover text-fg" : "text-muted hover:text-fg")}>{label}</button>
            ))}
          </div>
        </div>
        {runs.isPending || audits.isPending ? <div className="p-6"><PageSkeleton /></div>
          : runs.isError ? <div className="p-6"><ErrorState error={runs.error} onRetry={() => runs.refetch()} /></div>
          : shown.length === 0 ? <p className="px-6 pb-8 text-sm text-muted">No specifications match this filter.</p>
          : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-max text-left text-sm">
                <caption className="sr-only">Audited specifications</caption>
                <thead><tr className="border-y border-border bg-surface-2/60 text-xs text-muted">{["#", "Covariates", "Outliers", "SE", "Effect", "p-value", "Audit", "Review"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
                <tbody>
                  {shown.map(({ run, audit }) => (
                    <tr key={run.id} className="cursor-pointer border-b border-border/60 last:border-0 hover:bg-hover" onClick={() => open(run.id)}>
                      <td className="px-4 py-2"><button type="button" onClick={(e) => { e.stopPropagation(); open(run.id); }} className="text-accent hover:underline">#{specNo(run.run_index)}{run.is_baseline ? " ★" : ""}</button></td>
                      <td className="px-4 py-2 font-mono text-xs">{covariateText(run.specification.covariates ?? [])}</td>
                      <td className="px-4 py-2">{levelName(run.specification.outlier_strategy ?? "none")}</td>
                      <td className="px-4 py-2">{levelName(run.specification.standard_error ?? "classical")}</td>
                      <td className="tabular px-4 py-2">{run.result ? fmtSigned(run.result.effect_estimate, 4) : "—"}</td>
                      <td className="tabular px-4 py-2 text-muted">{run.result ? fmtP(run.result.p_value) : "—"}</td>
                      <td className="px-4 py-2">{audit ? <Badge tone={verdictTone(audit.verdict)}>{VERDICT_LABEL[audit.verdict]}</Badge> : <Badge>Not audited</Badge>}</td>
                      <td className="px-4 py-2 text-xs text-muted">{audit?.llm_status ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Card>
      <RunDetailDrawer runId={runId} onClose={close} />
    </div>
  );
}

export function AuditView({ id }: { id: string }) {
  return <Suspense fallback={<PageSkeleton />}><Inner id={id} /></Suspense>;
}
