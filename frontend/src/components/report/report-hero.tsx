"use client";

import { useRef } from "react";
import { Badge, conclusionTone, levelTone } from "@/components/ui/badge";
import { Eyebrow } from "@/components/ui/card";
import { useCountUp, useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";
import { CONCLUSION_LABEL } from "@/lib/constants/labels";
import { fmtDate, fmtScore, levelLabel } from "@/lib/utils/format";
import { supportingSentence } from "@/lib/utils/report-copy";
import type { FinalReport } from "@/types/api";

export function ReportHero({ report }: { report: FinalReport }) {
  const h = report.headline;
  const root = useRef<HTMLElement>(null);
  const score = useCountUp<HTMLSpanElement>(h.reliability_score, { decimals: 2, duration: 1.4 });

  useMotion(root, (el) => {
    gsap.fromTo(el.querySelectorAll("[data-hero-in]"), { y: 16, opacity: 0 }, { y: 0, opacity: 1, duration: 0.6, ease: "power3.out", stagger: 0.1 });
  });

  return (
    <header ref={root} className="space-y-10">
      <div data-hero-in data-reveal>
        <Eyebrow>Analysis complete</Eyebrow>
        <h1 className="mt-3 max-w-3xl text-3xl leading-[1.15] sm:text-5xl">{report.question}</h1>
        <p className="mt-3 text-xs text-faint">Generated {fmtDate(report.generated_at, true)} · {report.dataset.original_filename}</p>
      </div>

      {h.plain_answer && h.plain_answer.length > 0 && (
        <section data-hero-in data-reveal aria-label="The answer in plain words" className="rounded-3xl border border-accent/25 bg-accent-soft p-6 sm:p-8">
          <Eyebrow>The answer, in plain words</Eyebrow>
          <div className="mt-3 max-w-3xl space-y-3 text-base leading-relaxed text-fg sm:text-lg">
            {h.plain_answer.map((p, i) => <p key={i}>{p}</p>)}
          </div>
        </section>
      )}

      <div className="grid gap-8 rounded-3xl border border-border bg-surface p-8 shadow-soft sm:p-12 lg:grid-cols-[auto_1fr] lg:items-center lg:gap-16">
        <div data-hero-in data-reveal>
          <Eyebrow>Reliability</Eyebrow>
          <p className="mt-4 flex items-baseline gap-3" aria-label={`Reliability score ${fmtScore(h.reliability_score)} out of 100`}>
            <span ref={score} className="tabular font-serif text-[clamp(4.5rem,12vw,7.5rem)] font-normal leading-none">{fmtScore(h.reliability_score)}</span>
            <span aria-hidden className="text-2xl text-faint">/ 100</span>
          </p>
          <Badge tone={levelTone(h.reliability_level)} className="mt-5 px-3.5 py-1 text-xs">{levelLabel(h.reliability_level)}</Badge>
        </div>

        <div data-hero-in data-reveal className="space-y-5 lg:border-l lg:border-border lg:pl-16">
          <p className="text-xl leading-snug text-fg sm:text-2xl">{supportingSentence(report)}</p>
          {h.dominant_conclusion && (
            <div className="flex flex-wrap items-center gap-3">
              <Badge tone={conclusionTone(h.dominant_conclusion)} className="px-3.5 py-1 text-xs">{CONCLUSION_LABEL[h.dominant_conclusion]}</Badge>
              {report.reliability.dominant_conclusion_tie && <Badge tone="warn">Tied conclusions</Badge>}
            </div>
          )}
          <p className="max-w-xl text-sm leading-relaxed text-muted">{h.summary}</p>
        </div>
      </div>
    </header>
  );
}
