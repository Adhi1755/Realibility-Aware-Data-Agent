"use client";

import { useRef } from "react";
import { Badge, levelTone } from "@/components/ui/badge";
import { Card, Eyebrow } from "@/components/ui/card";
import { Disclosure } from "@/components/ui/disclosure";
import { Meter } from "@/components/ui/stat";
import { useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";
import { fmtPercent, fmtScore, levelLabel } from "@/lib/utils/format";
import type { FinalReport } from "@/types/api";

export function ReliabilitySection({ report }: { report: FinalReport }) {
  const rel = report.reliability;
  const root = useRef<HTMLDivElement>(null);
  useMotion(root, (el) => {
    gsap.fromTo(el.querySelectorAll("[data-bar]"), { scaleX: 0 }, {
      scaleX: 1, duration: 0.9, ease: "power3.out", stagger: 0.1, delay: 0.2,
      scrollTrigger: { trigger: el, start: "top 80%", once: true },
    });
  });

  return (
    <Card className="p-6 sm:p-8">
      <div ref={root}>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <Eyebrow>Why RADA trusts this result</Eyebrow>
            <p className="mt-3 flex items-baseline gap-2"><span className="tabular text-4xl font-semibold tracking-tight">{fmtScore(rel.reliability_score)}</span><span className="text-faint">/ 100</span></p>
          </div>
          <Badge tone={levelTone(rel.classification)} className="px-3 py-1 text-xs">{levelLabel(rel.classification)}</Badge>
        </div>

        <ul className="mt-8 space-y-5">
          {rel.components.map((c) => (
            <li key={c.name}>
              <div className="flex items-baseline justify-between gap-4 text-sm">
                <span className="text-fg">{c.name}</span>
                <span className="tabular text-muted"><span className="font-medium text-fg">{fmtPercent(c.value, 2)}</span> <span className="text-faint">· weight {Math.round(c.weight * 100)}%</span></span>
              </div>
              <Meter value={c.value} label={`${c.name}: ${c.value.toFixed(2)} percent`} className="mt-2" tone="accent" />
              <p className="mt-1.5 text-xs text-faint">{c.explanation}</p>
            </li>
          ))}
        </ul>

        <div className="mt-8 space-y-3">
          <Disclosure title="How is this score calculated?">
            <p className="mb-3 text-fg">Each component is scored 0–100, then combined with these weights:</p>
            <ul className="mb-4 space-y-1 font-mono text-xs">
              {rel.components.map((c) => <li key={c.name} className="flex justify-between gap-6"><span>{Math.round(c.weight * 100)}% {c.name}</span><span className="tabular text-fg">+{c.points.toFixed(2)}</span></li>)}
            </ul>
            <pre className="overflow-x-auto whitespace-pre-wrap rounded-lg bg-bg p-4 font-mono text-xs leading-relaxed text-muted">{rel.formula}</pre>
          </Disclosure>
          {rel.warnings.length > 0 && (
            <ul className="space-y-1 text-sm text-muted">{rel.warnings.map((w) => <li key={w}>• {w}</li>)}</ul>
          )}
        </div>
      </div>
    </Card>
  );
}
