"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Card, Eyebrow } from "@/components/ui/card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/state";
import { RerunButton } from "@/components/report/rerun-button";
import { ReproductionCheck } from "@/components/report/reproduction-check";
import { useJobs } from "@/hooks/use-analysis-report";
import { parseComparison } from "@/lib/schemas/comparison";
import { fmtDate, fmtDuration } from "@/lib/utils/format";

const TONE = { completed: "ok", failed: "fail", cancelled: "neutral" } as const;

export function JobsView({ id }: { id: string }) {
  const q = useJobs(id);
  if (q.isPending) return <PageSkeleton label="Loading job history" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const jobs = q.data.items;
  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Runs & reruns</Eyebrow>
          <h1 className="mt-3 text-3xl font-normal sm:text-5xl">Workflow history</h1>
          <p className="mt-4 max-w-xl text-muted">Each run or rerun of the complete workflow. A rerun re-executes with the stored plan, configuration and seed, then compares with the previous report.</p>
        </div>
        <RerunButton id={id} />
      </header>

      {jobs.length === 0 ? <EmptyState title="No workflow runs yet" body="Start the analysis from the overview." /> : (
        <ul className="space-y-4">
          {jobs.map((j) => {
            const cmp = j.kind === "rerun" ? parseComparison(j.comparison) : null;
            const ms = j.started_at && j.finished_at ? new Date(j.finished_at).getTime() - new Date(j.started_at).getTime() : null;
            return (
              <li key={j.id}>
                <Card className="p-6">
                  <div className="flex flex-wrap items-center gap-3">
                    <Badge tone={j.kind === "rerun" ? "accent" : "neutral"}>{j.kind}</Badge>
                    <Badge tone={TONE[j.state as keyof typeof TONE] ?? "neutral"}>{j.state.replace(/_/g, " ")}</Badge>
                    <span className="text-sm text-muted">{fmtDate(j.started_at ?? j.created_at, true)}</span>
                    <span className="tabular text-sm text-faint">{fmtDuration(ms)}</span>
                  </div>
                  <dl className="mt-4 grid gap-x-8 gap-y-2 text-xs text-muted sm:grid-cols-3">
                    <div><dt className="inline text-faint">Seed </dt><dd className="tabular inline">{j.seed ?? "—"}</dd></div>
                    <div className="min-w-0"><dt className="inline text-faint">Job </dt><dd className="inline font-mono">{j.id.slice(0, 8)}</dd></div>
                    <div className="min-w-0"><dt className="inline text-faint">Request </dt><dd className="inline font-mono">{j.request_id?.slice(0, 12) ?? "—"}</dd></div>
                  </dl>
                  {j.error_code && <p className="mt-3 text-sm text-fail">{j.error_code}{j.error_message ? ` — ${j.error_message}` : ""}</p>}
                  {cmp && <div className="mt-5"><ReproductionCheck comparison={cmp} /></div>}
                </Card>
              </li>
            );
          })}
        </ul>
      )}
      <p className="text-sm text-muted"><Link href={`/analysis/${id}/provenance`} className="text-accent hover:underline">View full provenance →</Link></p>
    </div>
  );
}
