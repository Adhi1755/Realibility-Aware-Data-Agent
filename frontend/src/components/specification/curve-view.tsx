"use client";

import { Table2 } from "lucide-react";
import { Suspense, useState } from "react";
import { Badge, conclusionTone, verdictTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, Eyebrow } from "@/components/ui/card";
import { Disclosure } from "@/components/ui/disclosure";
import { PageSkeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/state";
import { useSpecificationCurve } from "@/hooks/use-analysis-report";
import { ApiError } from "@/lib/api/client";
import { CONCLUSION_LABEL, VERDICT_LABEL } from "@/lib/constants/labels";
import { fmtNumber, fmtP, fmtSigned } from "@/lib/utils/format";
import { covariateText, levelName, specNo } from "@/lib/utils/spec";
import type { CurvePoint } from "@/types/api";
import { CurveChart } from "./curve-chart";
import { RunDetailDrawer } from "./run-detail";
import { useRunParam } from "./use-run-param";

function Inner({ id }: { id: string }) {
  const q = useSpecificationCurve(id);
  const { runId, open, close } = useRunParam();
  const [selected, setSelected] = useState<CurvePoint | null>(null);

  if (q.isPending) return <PageSkeleton label="Loading specification curve" />;
  if (q.isError) {
    return q.error instanceof ApiError && q.error.status === 409
      ? <EmptyState title="The curve isn't ready yet" body="It appears once the workflow has finished auditing." />
      : <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  const c = q.data;
  const s = c.summary;

  return (
    <div className="space-y-8">
      <header>
        <Eyebrow>Specification curve</Eyebrow>
        <h1 className="mt-3 text-3xl font-normal sm:text-5xl">Every defensible analysis, side by side</h1>
        <p className="mt-4 max-w-2xl text-muted">
          Each point is one analytical specification, ranked by its estimated effect. The panel underneath shows which choices that specification made. Whiskers are {Math.round((1 - (c.alpha ?? 0.05)) * 100)}% confidence intervals.
        </p>
      </header>

      {c.points.length === 0 ? (
        <EmptyState title="No valid specifications" body="None of the specifications passed the audit, so there is nothing to plot." />
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-6 sm:grid-cols-4">
            {[["Valid", String(s.valid_runs)], ["Excluded", String(s.excluded_runs)], ["Range", `${fmtNumber(s.effect_min, 3)} — ${fmtNumber(s.effect_max, 3)}`], ["Significant", s.share_significant == null ? "—" : `${Math.round(s.share_significant * 100)}%`]].map(([k, v]) => (
              <div key={k}><dt className="text-xs text-faint">{k}</dt><dd className="tabular mt-1 text-2xl font-semibold">{v}</dd></div>
            ))}
          </dl>

          <Card className="p-4 sm:p-6">
            <CurveChart curve={c} selectedId={selected?.run_id ?? null} onSelect={setSelected} />
            <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 border-t border-border pt-4 text-xs text-muted" aria-label="Legend">
              <li><span className="mr-2 inline-block size-2.5 rounded-full bg-ok align-middle" />Significant positive</li>
              <li><span className="mr-2 inline-block size-2.5 rotate-45 bg-fail align-middle" />Significant negative</li>
              <li><span className="mr-2 inline-block size-2.5 rounded-full border-2 border-muted align-middle" />Insignificant</li>
              <li><span className="mr-2 inline-block size-3 rounded-full border border-accent align-middle" />Baseline (plan&apos;s own choices)</li>
              <li><span className="mr-2 inline-block h-px w-5 border-t border-dashed border-accent align-middle" />Median</li>
            </ul>
          </Card>

          <Card className="p-6" aria-live="polite">
            {selected ? (
              <div className="flex flex-wrap items-start justify-between gap-6">
                <div>
                  <p className="text-sm font-medium">Specification #{specNo(selected.run_index)}{selected.is_baseline ? " · baseline" : ""}</p>
                  <p className="tabular mt-2 text-3xl font-semibold">{fmtSigned(selected.effect, 4)}</p>
                  <p className="mt-1 text-sm text-muted tabular">CI {fmtNumber(selected.ci_lower, 3)} — {fmtNumber(selected.ci_upper, 3)} · p = {fmtP(selected.p_value)} · n = {selected.sample_size}</p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Badge tone={conclusionTone(selected.conclusion)}>{CONCLUSION_LABEL[selected.conclusion]}</Badge>
                    <Badge tone={verdictTone(selected.audit_verdict)}>{VERDICT_LABEL[selected.audit_verdict] ?? selected.audit_verdict}</Badge>
                  </div>
                  <p className="mt-3 text-xs text-muted">Covariates: <span className="font-mono">{covariateText(selected.choices.covariates)}</span> · Outliers: {levelName(selected.choices.outlier_strategy)} · SE: {levelName(selected.choices.standard_error)}</p>
                </div>
                <Button variant="secondary" onClick={() => open(selected.run_id)}>Open full detail</Button>
              </div>
            ) : (
              <p className="text-sm text-muted">Select a point (click, or Tab and Enter) to inspect that specification.</p>
            )}
          </Card>

          <Disclosure title={<span className="inline-flex items-center gap-2"><Table2 className="size-4" aria-hidden /> View as a table</span>}>
            <div className="-mx-4 overflow-x-auto">
              <table className="w-full min-w-max text-left text-xs">
                <caption className="sr-only">Specifications ranked by effect</caption>
                <thead><tr className="text-faint">{["Rank", "#", "Effect", "CI low", "CI high", "p-value", "Conclusion", "Audit", "Covariates", "Outliers", "SE"].map((h) => <th key={h} scope="col" className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
                <tbody>
                  {c.points.map((p) => (
                    <tr key={p.run_id} className="border-t border-border hover:bg-hover">
                      <td className="tabular px-4 py-1.5">{p.rank}</td>
                      <td className="px-4 py-1.5"><button type="button" className="text-accent hover:underline" onClick={() => open(p.run_id)}>#{specNo(p.run_index)}</button></td>
                      <td className="tabular px-4 py-1.5 text-fg">{fmtSigned(p.effect, 4)}</td>
                      <td className="tabular px-4 py-1.5">{fmtNumber(p.ci_lower, 3)}</td><td className="tabular px-4 py-1.5">{fmtNumber(p.ci_upper, 3)}</td>
                      <td className="tabular px-4 py-1.5">{fmtP(p.p_value)}</td><td className="px-4 py-1.5">{CONCLUSION_LABEL[p.conclusion]}</td>
                      <td className="px-4 py-1.5">{p.audit_verdict.replace(/_/g, " ")}</td>
                      <td className="px-4 py-1.5 font-mono">{covariateText(p.choices.covariates)}</td><td className="px-4 py-1.5">{levelName(p.choices.outlier_strategy)}</td><td className="px-4 py-1.5">{levelName(p.choices.standard_error)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Disclosure>
        </>
      )}

      {c.excluded.length > 0 && (
        <Card className="p-6">
          <Eyebrow>Excluded from the curve ({c.excluded.length})</Eyebrow>
          <ul className="mt-4 space-y-3 text-sm">
            {c.excluded.map((e) => (
              <li key={e.run_id} className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border pb-3 last:border-0">
                <button type="button" onClick={() => open(e.run_id)} className="text-accent hover:underline">Specification #{specNo(e.run_index)}</button>
                <span className="text-muted">{e.reasons[0] ?? e.run_status}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <RunDetailDrawer runId={runId} onClose={close} />
    </div>
  );
}

export function CurveView({ id }: { id: string }) {
  return <Suspense fallback={<PageSkeleton />}><Inner id={id} /></Suspense>;
}
