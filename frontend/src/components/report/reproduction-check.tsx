import { CheckCircle2, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, Eyebrow } from "@/components/ui/card";
import { fmtNumber, fmtScore } from "@/lib/utils/format";
import type { Comparison } from "@/lib/schemas/comparison";

/** Renders the backend's own rerun comparison; nothing here is derived or invented. */
export function ReproductionCheck({ comparison, totalRuns }: { comparison: Comparison; totalRuns?: number }) {
  const c = comparison;
  const total = totalRuns ?? c.matched_specifications + c.unmatched_specifications;
  return (
    <Card className={c.reproduced ? "border-ok/25 p-6 sm:p-8" : "border-warn/30 p-6 sm:p-8"}>
      <div className="flex items-center justify-between gap-4">
        <Eyebrow>Reproduction check</Eyebrow>
        {c.reproduced ? <Badge tone="ok" icon={<CheckCircle2 className="size-3.5" aria-hidden />}>Reproduced successfully</Badge> : <Badge tone="warn" icon={<XCircle className="size-3.5" aria-hidden />}>Not fully reproduced</Badge>}
      </div>
      <dl className="mt-6 grid gap-6 sm:grid-cols-4">
        <div><dt className="text-xs text-faint">Original reliability</dt><dd className="tabular mt-1.5 text-2xl font-semibold">{fmtScore(c.previous_reliability_score)}</dd></div>
        <div><dt className="text-xs text-faint">Reproduced reliability</dt><dd className="tabular mt-1.5 text-2xl font-semibold">{fmtScore(c.current_reliability_score)}</dd></div>
        <div><dt className="text-xs text-faint">Difference</dt><dd className="tabular mt-1.5 text-2xl font-semibold">{fmtScore(c.reliability_score_difference)}</dd></div>
        <div><dt className="text-xs text-faint">Specifications matched</dt><dd className="tabular mt-1.5 text-2xl font-semibold">{c.matched_specifications} / {total}</dd></div>
      </dl>
      <ul className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-xs text-muted">
        <li>{c.same_dataset ? "✓" : "✗"} same dataset</li>
        <li>{c.same_plan ? "✓" : "✗"} same plan</li>
        <li>{c.same_specification_set ? "✓" : "✗"} same specification set</li>
        <li>{c.same_dominant_conclusion ? "✓" : "✗"} same conclusion</li>
        <li>max effect difference: {c.max_abs_effect_difference == null ? "—" : fmtNumber(c.max_abs_effect_difference, 3)}</li>
      </ul>
    </Card>
  );
}
