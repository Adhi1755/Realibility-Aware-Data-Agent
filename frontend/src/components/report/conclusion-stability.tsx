"use client";

import { useRef } from "react";
import { Card, Eyebrow } from "@/components/ui/card";
import { useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";
import { CONCLUSION_LABEL } from "@/lib/constants/labels";
import { cn } from "@/lib/utils/cn";
import { fmtPercent } from "@/lib/utils/format";
import type { FinalReport } from "@/types/api";

const ROWS = [
  { key: "positive", label: "Positive", bar: "bg-ok" },
  { key: "negative", label: "Negative", bar: "bg-fail" },
  { key: "insignificant", label: "Insignificant", bar: "bg-muted" },
] as const;

export function ConclusionStability({ report }: { report: FinalReport }) {
  const { conclusions, valid_runs } = report.reliability;
  const h = report.headline;
  const root = useRef<HTMLDivElement>(null);
  useMotion(root, (el) => {
    gsap.fromTo(el.querySelectorAll("[data-bar]"), { scaleX: 0 }, { scaleX: 1, duration: 0.8, ease: "power3.out", stagger: 0.1, scrollTrigger: { trigger: el, start: "top 80%", once: true } });
  });
  const dom = h.dominant_conclusion ? CONCLUSION_LABEL[h.dominant_conclusion]!.toLowerCase() : null;
  return (
    <Card className="p-6 sm:p-8">
      <div ref={root}>
        <Eyebrow>Conclusion stability</Eyebrow>
        <p className="mt-1 text-sm text-muted">{valid_runs} valid specifications</p>
        <ul className="mt-6 space-y-3">
          {ROWS.map((r) => {
            const n = conclusions[r.key];
            return (
              <li key={r.key} className="grid grid-cols-[6.5rem_1fr_2.5rem] items-center gap-3 text-sm">
                <span className="text-muted">{r.label}</span>
                <div className="h-3 overflow-hidden rounded-full bg-hover" aria-hidden><div data-bar className={cn("h-full origin-left rounded-full", r.bar)} style={{ width: `${valid_runs ? (n / valid_runs) * 100 : 0}%` }} /></div>
                <span className="tabular text-right font-medium">{n}</span>
              </li>
            );
          })}
        </ul>
        <div className="mt-8 border-t border-border pt-6">
          <p className="tabular text-5xl font-semibold tracking-tight">{fmtPercent(h.conclusion_stability, 2)}</p>
          <p className="mt-2 text-sm text-muted">
            {h.conclusion_stability === 100 && dom
              ? `The conclusion remained ${dom} across every valid specification.`
              : dom
                ? `${h.supporting_runs} of ${valid_runs} valid specifications agree on a ${dom} conclusion; the rest differ.`
                : "No valid specification is available."}
          </p>
          <p className="mt-1 text-xs text-faint">Significance stability: {fmtPercent(h.significance_stability, 2)}</p>
        </div>
      </div>
    </Card>
  );
}
