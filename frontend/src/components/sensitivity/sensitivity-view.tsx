"use client";

import { useRef } from "react";
import { Badge } from "@/components/ui/badge";
import { Card, Eyebrow } from "@/components/ui/card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/state";
import { useAnalysisReport, useSensitivity } from "@/hooks/use-analysis-report";
import { useMotion } from "@/hooks/use-gsap";
import { ApiError } from "@/lib/api/client";
import { CONCLUSION_LABEL, DIMENSION_LABEL } from "@/lib/constants/labels";
import { gsap } from "@/lib/gsap";
import { fmtNumber, fmtPercent } from "@/lib/utils/format";
import { levelName, specNo } from "@/lib/utils/spec";
import type { DimensionSensitivity } from "@/types/api";

export function ImpactBars({ dims }: { dims: DimensionSensitivity[] }) {
  const root = useRef<HTMLUListElement>(null);
  const max = Math.max(...dims.map((d) => d.overall_impact), 1e-9);
  useMotion(root, (el) => {
    gsap.fromTo(el.querySelectorAll("[data-bar]"), { scaleX: 0 }, { scaleX: 1, duration: 0.8, ease: "power3.out", stagger: 0.1 });
  }, [dims.length]);
  return (
    <ul ref={root} className="space-y-4" aria-label="Relative sensitivity by analytical dimension">
      {dims.map((d) => (
        <li key={d.dimension} className="grid grid-cols-[8.5rem_1fr_3.5rem] items-center gap-3 text-sm">
          <span className="text-fg">{DIMENSION_LABEL[d.dimension] ?? d.dimension}</span>
          <div className="h-3 overflow-hidden rounded-full bg-hover" aria-hidden>
            <div data-bar className="h-full origin-left rounded-full bg-accent" style={{ width: `${d.varied ? (d.overall_impact / max) * 100 : 0}%` }} />
          </div>
          <span className="tabular text-right text-muted">{d.varied ? d.overall_impact.toFixed(3) : "—"}</span>
        </li>
      ))}
    </ul>
  );
}

const METRICS: [keyof DimensionSensitivity, string][] = [
  ["effect_impact", "Effect estimate"], ["significance_impact", "Significance"], ["direction_impact", "Direction"], ["conclusion_impact", "Conclusion"],
];

export function SensitivityView({ id }: { id: string }) {
  const q = useSensitivity(id);
  const report = useAnalysisReport(id);
  if (q.isPending) return <PageSkeleton label="Loading sensitivity" />;
  if (q.isError) {
    return q.error instanceof ApiError && q.error.status === 409
      ? <EmptyState title="Sensitivity isn't ready yet" body="It appears once the workflow has finished auditing." />
      : <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  const s = q.data;
  const eff = report.data?.reliability.effect;
  const main = s.main_sensitivity_factor;

  return (
    <div className="space-y-8">
      <header>
        <Eyebrow>Sensitivity</Eyebrow>
        <h1 className="mt-3 text-3xl font-normal sm:text-5xl">What could change my conclusion?</h1>
        <p className="mt-4 max-w-2xl text-muted">RADA compares results across the analytical choices it varied and measures which choice moves them most.</p>
      </header>

      <Card className="p-6 sm:p-8">
        <Eyebrow>Primary sensitivity factor</Eyebrow>
        <p className="mt-3 text-3xl font-semibold tracking-tight">{main ? (DIMENSION_LABEL[main] ?? main) : "None detected"}</p>
        {s.baseline_conclusion && <p className="mt-2 text-sm text-muted">Baseline conclusion: <span className="text-fg">{CONCLUSION_LABEL[s.baseline_conclusion]}</span> · {s.valid_runs} valid specifications</p>}
        <div className="mt-8"><ImpactBars dims={s.dimensions} /></div>
        <p className="mt-6 rounded-xl border border-border bg-bg/60 p-4 text-sm leading-relaxed text-muted">
          <span className="font-medium text-fg">Relative sensitivity, not practical importance.</span> The bars rank which analytical choice explains the most variation among the estimates. A high value means this choice matters <em>most</em> — not that it matters <em>a lot</em>.
          {eff && <> Here every valid estimate falls between <span className="tabular text-fg">{fmtNumber(eff.minimum, 3)}</span> and <span className="tabular text-fg">{fmtNumber(eff.maximum, 3)}</span>; judge importance against that range.</>}
        </p>
      </Card>

      {s.conclusion_flips.length > 0 ? (
        <Card className="border-warn/30 p-6">
          <Eyebrow>Specifications that reach a different conclusion than the baseline</Eyebrow>
          <ul className="mt-4 space-y-2 text-sm">
            {s.conclusion_flips.map((f) => (
              <li key={f.run_id} className="flex flex-wrap items-center gap-3"><span className="text-fg">#{specNo(f.run_index)}</span><Badge>{CONCLUSION_LABEL[f.conclusion]}</Badge><span className="text-muted">differs in {f.differs_from_baseline_in.map((d) => DIMENSION_LABEL[d] ?? d).join(", ")}</span></li>
            ))}
          </ul>
        </Card>
      ) : s.baseline_conclusion ? (
        <p className="text-sm text-muted">No valid specification reaches a different conclusion than the baseline.</p>
      ) : null}

      <section aria-labelledby="levels" className="space-y-4">
        <h2 id="levels" className="text-2xl font-normal">By analytical choice</h2>
        {s.dimensions.map((d) => (
          <Card key={d.dimension} className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="text-lg font-semibold">{DIMENSION_LABEL[d.dimension] ?? d.dimension}</h3>
              {!d.varied && <Badge>Not varied</Badge>}
            </div>
            {d.varied && (
              <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
                {METRICS.map(([k, label]) => (
                  <div key={k}><dt className="text-xs text-faint">{label}</dt><dd className="tabular mt-1 text-sm text-fg">{(d[k] as number).toFixed(3)} <span className="text-faint">share explained</span></dd></div>
                ))}
              </dl>
            )}
            <div className="mt-5 overflow-x-auto">
              <table className="w-full min-w-max text-left text-sm">
                <caption className="sr-only">{DIMENSION_LABEL[d.dimension]} levels</caption>
                <thead><tr className="text-xs text-faint">{["Level", "Runs", "Mean effect", "Range", "Significant"].map((h) => <th key={h} scope="col" className="py-2 pr-6 font-medium">{h}</th>)}</tr></thead>
                <tbody>
                  {d.levels.map((l) => (
                    <tr key={l.level} className="border-t border-border">
                      <td className="py-2 pr-6 text-fg">{d.dimension === "covariates" && l.level !== "none" ? <span className="font-mono text-xs">{l.level}</span> : levelName(l.level)}</td>
                      <td className="tabular py-2 pr-6 text-muted">{l.runs}</td>
                      <td className="tabular py-2 pr-6 text-fg">{fmtNumber(l.mean_effect, 4)}</td>
                      <td className="tabular py-2 pr-6 text-muted">{fmtNumber(l.min_effect, 3)} — {fmtNumber(l.max_effect, 3)}</td>
                      <td className="tabular py-2 text-muted">{fmtPercent(l.share_significant * 100, 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {d.varied && <p className="mt-3 text-xs text-faint">Largest gap between level means: <span className="tabular text-muted">{fmtNumber(d.max_level_mean_difference, 3)}</span> (in effect units).</p>}
          </Card>
        ))}
      </section>
      {s.notes.length > 0 && <ul className="space-y-1 text-xs text-faint">{s.notes.map((n) => <li key={n}>• {n}</li>)}</ul>}
    </div>
  );
}
