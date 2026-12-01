import { Badge, conclusionTone } from "@/components/ui/badge";
import { Card, Eyebrow } from "@/components/ui/card";
import { Stat } from "@/components/ui/stat";
import { METHOD_LABEL } from "@/lib/constants/labels";
import { fmtNumber, fmtP, fmtSigned } from "@/lib/utils/format";
import type { FinalReport } from "@/types/api";

const MEASURE: Record<string, string> = { regression_coefficient: "Effect (regression coefficient)", pearson_r: "Correlation (Pearson r)", spearman_rho: "Correlation (Spearman ρ)" };

export function PrimaryResult({ report }: { report: FinalReport }) {
  const r = report.primary_result;
  if (!r) return null;
  const level = Math.round((r.confidence_interval.level ?? 0.95) * 100);
  const label = !r.significant ? "No significant effect" : r.direction === "positive" ? "Significant positive effect" : r.direction === "negative" ? "Significant negative effect" : "Significant effect";
  const tone = !r.significant ? "neutral" : conclusionTone(r.direction === "positive" ? "positive" : "negative");
  return (
    <Card className="p-6 sm:p-8">
      <Eyebrow>Primary analysis</Eyebrow>
      <h2 className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xl font-normal">
        <span className="font-mono text-lg">{r.primary_predictor}</span><span aria-label="affects" className="text-faint">→</span><span className="font-mono text-lg">{r.target_variable}</span>
      </h2>
      <p className="mt-1 text-sm text-muted">
        {METHOD_LABEL[r.method] ?? r.method}
        {r.covariates.length > 0 && <> · adjusted for <span className="font-mono text-xs">{r.covariates.join(", ")}</span></>}
        {" "}· n = {r.sample_size.toLocaleString()}
      </p>
      <dl className="mt-8 grid gap-6 sm:grid-cols-3">
        <Stat label={MEASURE[r.effect_measure] ?? "Effect"} value={fmtSigned(r.effect_estimate, 4)} />
        <Stat label={`${level}% confidence interval`} value={<span className="text-xl">{fmtNumber(r.confidence_interval.lower, 4)} — {fmtNumber(r.confidence_interval.upper, 4)}</span>} />
        <Stat label="p-value" value={<span className="text-xl">{fmtP(r.p_value)}</span>} />
      </dl>
      <div className="mt-8 flex flex-wrap items-center gap-3 border-t border-border pt-6">
        <span className="text-sm text-muted">Conclusion</span>
        <Badge tone={tone} className="px-3 py-1 text-xs">{label}</Badge>
        <span className="text-xs text-faint">at α = {r.alpha}</span>
      </div>
    </Card>
  );
}
