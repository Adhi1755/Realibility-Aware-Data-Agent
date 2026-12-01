"use client";

import { useRef } from "react";
import { Badge } from "@/components/ui/badge";
import { Eyebrow } from "@/components/ui/card";
import { useCountUp, useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";
import { ILLUSTRATIVE_PREVIEW as P } from "@/lib/constants/preview";

export function ReportPreview() {
  const root = useRef<HTMLElement>(null);
  const score = useCountUp<HTMLSpanElement>(P.score, { decimals: 1, duration: 1.6, delay: 0.3 });

  useMotion(root, (el) => {
    const trig = { trigger: el, start: "top 70%", once: true };
    gsap.fromTo(el.querySelectorAll("[data-dot]"), { scale: 0, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.35, ease: "back.out(1.6)", stagger: 0.025, scrollTrigger: trig });
    gsap.fromTo(el.querySelectorAll("[data-bar]"), { scaleX: 0 }, { scaleX: 1, duration: 0.8, ease: "power3.out", stagger: 0.08, scrollTrigger: trig });
  });

  return (
    <section ref={root} className="border-t border-border">
      <div className="mx-auto max-w-6xl px-5 py-24">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <Eyebrow>The report</Eyebrow>
            <h2 className="mt-3 text-3xl font-normal sm:text-4xl">Why should I trust this result?</h2>
          </div>
          <Badge>Illustrative example</Badge>
        </div>

        <div className="mt-10 grid gap-4 lg:grid-cols-5">
          <div className="rounded-2xl border border-border bg-surface p-8 lg:col-span-2">
            <Eyebrow>Reliability</Eyebrow>
            <p className="mt-6 flex items-baseline gap-2">
              <span ref={score} className="tabular font-serif text-7xl font-normal">{P.score.toFixed(1)}</span>
              <span className="text-lg text-faint">/ 100</span>
            </p>
            <Badge tone="ok" className="mt-4">{P.level}</Badge>
            <p className="mt-6 text-sm text-muted">{P.specs} / {P.specs} specifications support the same conclusion.</p>
          </div>

          <div className="rounded-2xl border border-border bg-surface p-8 lg:col-span-3">
            <Eyebrow>Specification curve</Eyebrow>
            <svg viewBox="0 0 300 110" className="mt-6 h-32 w-full" role="img" aria-label="Illustrative specification curve rising from left to right">
              <line x1="0" y1="104" x2="300" y2="104" stroke="currentColor" className="text-border" />
              {P.curve.map((v, i) => (
                <circle key={i} data-dot data-reveal cx={6 + i * (288 / (P.curve.length - 1))} cy={100 - v * 88} r="3.6" className="fill-accent" style={{ transformBox: "fill-box", transformOrigin: "center" }} />
              ))}
            </svg>
            <ul className="mt-8 space-y-3">
              {P.bars.map((b) => (
                <li key={b.label} className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1.5 text-xs text-muted">
                  <span>{b.label}</span><span className="tabular text-fg">{b.value}%</span>
                  <div className="col-span-2 h-1 overflow-hidden rounded-full bg-hover"><div data-bar className="h-full origin-left rounded-full bg-accent" style={{ width: `${b.value}%` }} /></div>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
