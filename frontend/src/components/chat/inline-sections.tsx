"use client";

import Link from "next/link";
import { useState } from "react";
import { Card } from "@/components/ui/card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/state";
import { ImpactBars } from "@/components/sensitivity/sensitivity-view";
import { CurveChart } from "@/components/specification/curve-chart";
import { RunDetailDrawer } from "@/components/specification/run-detail";
import { Badge, conclusionTone, verdictTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useSensitivity, useSpecificationCurve } from "@/hooks/use-analysis-report";
import { CONCLUSION_LABEL, DIMENSION_LABEL, VERDICT_LABEL } from "@/lib/constants/labels";
import { fmtNumber, fmtP, fmtSigned } from "@/lib/utils/format";
import { covariateText, levelName, specNo } from "@/lib/utils/spec";
import type { CurvePoint } from "@/types/api";

export function InlineCurve({ id }: { id: string }) {
  const q = useSpecificationCurve(id);
  const [selected, setSelected] = useState<CurvePoint | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  if (q.isPending) return <PageSkeleton label="Loading specification curve" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const c = q.data;
  if (c.points.length === 0) return <p className="text-sm text-muted">No valid specifications to plot.</p>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">Each point is one analytical specification ranked by effect; the grid shows its choices. Select a point to inspect it.</p>
      <Card className="p-3"><CurveChart curve={c} selectedId={selected?.run_id ?? null} onSelect={setSelected} /></Card>
      <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-muted" aria-label="Legend">
        <li><span className="mr-1.5 inline-block size-2.5 rounded-full bg-ok align-middle" />Significant positive</li>
        <li><span className="mr-1.5 inline-block size-2.5 rotate-45 bg-fail align-middle" />Significant negative</li>
        <li><span className="mr-1.5 inline-block size-2.5 rounded-full border-2 border-muted align-middle" />Insignificant</li>
        <li><span className="mr-1.5 inline-block size-3 rounded-full border border-accent align-middle" />Baseline</li>
      </ul>
      {selected && (
        <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-border bg-bg/60 p-4" aria-live="polite">
          <div>
            <p className="text-sm font-medium">Specification #{specNo(selected.run_index)}{selected.is_baseline ? " · baseline" : ""}</p>
            <p className="tabular mt-1 text-2xl font-semibold">{fmtSigned(selected.effect, 4)}</p>
            <p className="tabular mt-0.5 text-xs text-muted">CI {fmtNumber(selected.ci_lower, 3)} — {fmtNumber(selected.ci_upper, 3)} · p = {fmtP(selected.p_value)}</p>
            <div className="mt-2 flex flex-wrap gap-2"><Badge tone={conclusionTone(selected.conclusion)}>{CONCLUSION_LABEL[selected.conclusion]}</Badge><Badge tone={verdictTone(selected.audit_verdict)}>{VERDICT_LABEL[selected.audit_verdict] ?? selected.audit_verdict}</Badge></div>
            <p className="mt-2 text-xs text-muted">Covariates: <span className="font-mono">{covariateText(selected.choices.covariates)}</span> · Outliers: {levelName(selected.choices.outlier_strategy)} · SE: {levelName(selected.choices.standard_error)}</p>
          </div>
          <Button variant="secondary" size="sm" onClick={() => setOpen(selected.run_id)}>Full detail</Button>
        </div>
      )}
      <RunDetailDrawer runId={open} onClose={() => setOpen(null)} />
    </div>
  );
}

export function InlineSensitivity({ id }: { id: string }) {
  const q = useSensitivity(id);
  if (q.isPending) return <PageSkeleton label="Loading sensitivity" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const s = q.data;
  const main = s.main_sensitivity_factor;
  return (
    <div className="space-y-4">
      <div>
        <p className="text-xs text-faint">What could change my conclusion?</p>
        <p className="mt-1 text-xl font-semibold tracking-tight">{main ? DIMENSION_LABEL[main] ?? main : "No analytical choice measurably changed the estimates"}</p>
      </div>
      <ImpactBars dims={s.dimensions} />
      <p className="rounded-lg border border-border bg-bg/60 p-3 text-xs leading-relaxed text-muted">
        <span className="text-fg">Relative sensitivity, not practical importance.</span> The bars rank which choice moves the estimates most.{" "}
        {s.conclusion_flips.length > 0 ? `${s.conclusion_flips.length} specification(s) reach a different conclusion than the baseline.` : "No valid specification reaches a different conclusion than the baseline."}
      </p>
      <Link href={`/analysis/${id}/sensitivity`} className="text-sm text-accent hover:underline">Open the full sensitivity breakdown →</Link>
    </div>
  );
}
