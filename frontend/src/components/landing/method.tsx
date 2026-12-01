"use client";

import { useRef } from "react";
import { Eyebrow } from "@/components/ui/card";
import { useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";

const STEPS = [
  { n: "01", title: "Analyze", body: "Ask a question about your dataset. RADA plans an analytical approach and runs the primary analysis." },
  { n: "02", title: "Multiverse", body: "Test 20–30 defensible analytical specifications: covariates, outlier handling, standard errors." },
  { n: "03", title: "Audit", body: "Independently check every analysis: deterministic checks, reproducibility and a methodological review." },
  { n: "04", title: "Reliability", body: "Measure whether the conclusion actually holds, and what could change it." },
];

export function Method() {
  const root = useRef<HTMLElement>(null);
  useMotion(root, (el) => {
    gsap.fromTo(
      el.querySelectorAll("[data-step]"),
      { y: 28, opacity: 0 },
      { y: 0, opacity: 1, duration: 0.6, ease: "power3.out", stagger: 0.12, scrollTrigger: { trigger: el, start: "top 75%", once: true } },
    );
  });
  return (
    <section ref={root} id="method" className="border-t border-border">
      <div className="mx-auto max-w-6xl px-5 py-24">
        <Eyebrow>Method</Eyebrow>
        <h2 className="mt-3 max-w-2xl text-3xl font-normal sm:text-4xl">An answer is only as good as the choices behind it.</h2>
        <ol className="mt-12 grid gap-4 md:grid-cols-4">
          {STEPS.map((s) => (
            <li key={s.n} data-step data-reveal className="relative rounded-2xl border border-border bg-surface p-6 shadow-soft">
              <span className="font-serif text-2xl text-accent">{s.n}</span>
              <h3 className="mt-4 font-serif text-xl">{s.title}</h3>
              <p className="mt-3 text-sm leading-relaxed text-muted">{s.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
