"use client";

import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { useRef } from "react";
import { AuditSummary } from "@/components/report/audit-summary";
import { ConclusionStability } from "@/components/report/conclusion-stability";
import { EffectStability } from "@/components/report/effect-stability";
import { PrimaryResult } from "@/components/report/primary-result";
import { ReliabilitySection } from "@/components/report/reliability-section";
import { RerunButton } from "@/components/report/rerun-button";
import { ReproductionCheck } from "@/components/report/reproduction-check";
import { Badge, conclusionTone, levelTone } from "@/components/ui/badge";
import { buttonClass } from "@/components/ui/button";
import { KeyValue, Section } from "@/components/ui/section";
import { Tabs } from "@/components/ui/tabs";
import { PageSkeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/state";
import { useAnalysisReport, useJobs } from "@/hooks/use-analysis-report";
import { useCountUp, useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";
import { CONCLUSION_LABEL } from "@/lib/constants/labels";
import { parseComparison, parseRepro } from "@/lib/schemas/comparison";
import { fmtScore, levelLabel, shortHash } from "@/lib/utils/format";
import { supportingSentence } from "@/lib/utils/report-copy";
import { buildReportScript } from "@/lib/query/script";
import { AnswerSequence } from "./answer-sequence";
import type { FinalReport } from "@/types/api";
import { InlineCurve, InlineSensitivity } from "./inline-sections";

function Summary({ report }: { report: FinalReport }) {
  const h = report.headline;
  const ref = useRef<HTMLDivElement>(null);
  const score = useCountUp<HTMLSpanElement>(h.reliability_score, { decimals: 2, duration: 1.2 });
  useMotion(ref, (el) => { gsap.fromTo(el, { y: 10, opacity: 0 }, { y: 0, opacity: 1, duration: 0.5, ease: "power3.out" }); });
  return (
    <div ref={ref} data-reveal className="rounded-2xl border border-border bg-surface p-5 shadow-soft sm:p-6">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-4">
        <div>
          <p className="text-xs font-medium text-faint">Reliability</p>
          <p className="mt-1.5 flex items-baseline gap-2"><span ref={score} className="tabular text-6xl font-semibold leading-none">{fmtScore(h.reliability_score)}</span><span className="text-faint">/ 100</span></p>
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          <Badge tone={levelTone(h.reliability_level)} className="px-3 py-1 text-xs">{levelLabel(h.reliability_level)}</Badge>
          <p className="text-base leading-snug text-fg">{supportingSentence(report)}</p>
          {h.dominant_conclusion && <Badge tone={conclusionTone(h.dominant_conclusion)}>{CONCLUSION_LABEL[h.dominant_conclusion]}</Badge>}
        </div>
      </div>
      <p className="mt-4 text-sm leading-relaxed text-muted">{h.summary}</p>
    </div>
  );
}

export function ChatReport({ analysisId }: { analysisId: string }) {
  const q = useAnalysisReport(analysisId);
  const jobs = useJobs(analysisId);
  if (q.isPending) return <PageSkeleton label="Loading report" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const r = q.data;
  const latest = jobs.data?.items[0];
  const comparison = latest?.kind === "rerun" ? parseComparison(latest.comparison) : null;
  const meta = parseRepro(latest?.reproducibility ?? r.reproducibility);

  if (r.headline.valid_runs === 0) {
    return (
      <div className="space-y-3">
        <EmptyState title="Reliability could not be established" body={r.headline.plain_answer?.[0] ?? "None of the analytical specifications passed the audit. RADA cannot support a reliable conclusion from this analysis."} />
        {r.headline.plain_answer?.[1] && <p className="text-sm leading-relaxed text-muted">{r.headline.plain_answer[1]}</p>}
        <AuditSummary audit={r.audit} />
      </div>
    );
  }

  const script = buildReportScript(r.headline, supportingSentence(r));
  return (
    <AnswerSequence id={`a:${analysisId}`} createdAt={r.generated_at} steps={script.steps} paragraphs={script.paragraphs}>
    <div className="space-y-3">
      <Summary report={r} />
      <PrimaryResult report={r} />
      <Tabs label="Analysis details" items={[
        { id: "reliability", label: "Reliability", content: (
          <div>
            <Section title="Why RADA trusts this result"><ReliabilitySection report={r} /></Section>
            <Section title="Stability of the conclusion and the effect"><div className="space-y-3"><ConclusionStability report={r} /><EffectStability report={r} /></div></Section>
          </div>) },
        { id: "specs", label: "Specifications", content: (
          <div>
            <Section title="Specification curve"><InlineCurve id={analysisId} /></Section>
            <Section title="Sensitivity"><InlineSensitivity id={analysisId} /></Section>
          </div>) },
        { id: "audit", label: "Audit", badge: <Badge tone={(r.audit.verdicts.FAIL ?? 0) > 0 ? "warn" : "ok"}>{r.audit.verdicts.PASS ?? 0} pass</Badge>, content: (
          <Section title="Independent audit" hint={`${r.audit.verdicts.PASS ?? 0} pass · ${r.audit.verdicts.PASS_WITH_WARNING ?? 0} warn · ${r.audit.verdicts.FAIL ?? 0} fail`}>
            <AuditSummary audit={r.audit} href={`/analysis/${analysisId}/audit`} />
          </Section>) },
        { id: "provenance", label: "Provenance", content: (
          <Section title="Reproducibility record">
            <KeyValue rows={[
              { label: "Dataset SHA-256", value: shortHash(meta.dataset?.sha256, 16), mono: true },
              { label: "Plan SHA-256", value: shortHash(meta.plan_sha256, 16), mono: true },
              { label: "Specification set", value: shortHash(meta.specification_set_sha256, 16), mono: true },
              { label: "Seed", value: meta.seed ?? "—" },
            ]} />
            <Link href={`/analysis/${analysisId}/provenance`} className="mt-3 inline-block text-sm text-accent hover:underline">Full provenance →</Link>
          </Section>) },
      ]} />
      {comparison && <ReproductionCheck comparison={comparison} totalRuns={r.headline.total_runs} />}
      <div className="flex flex-wrap items-center gap-3 pt-1">
        <RerunButton id={analysisId} navigate={false} />
        <Link href={`/analysis/${analysisId}/report`} className={buttonClass("ghost", "md")}>Open full report <ExternalLink className="size-3.5" aria-hidden /></Link>
      </div>
      <p className="text-xs text-faint">{r.disclaimer}</p>
    </div>
    </AnswerSequence>
  );
}
