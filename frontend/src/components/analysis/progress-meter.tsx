"use client";

import { useEffect, useRef } from "react";
import { gsap } from "@/lib/gsap";
import { usePrefersReducedMotion } from "@/hooks/use-gsap";

/** Percent readout + bar. Values come from the backend's `overall_progress`; GSAP only eases between updates. */
export function ProgressMeter({ progress, active = true, elapsed }: { progress: number; active?: boolean; elapsed?: string }) {
  const pct = Math.round(Math.max(0, Math.min(1, progress)) * 100);
  const num = useRef<HTMLSpanElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const shown = useRef({ v: 0 });
  const reduce = usePrefersReducedMotion();

  useEffect(() => {
    if (!num.current || !bar.current) return;
    if (reduce) {
      shown.current.v = pct;
      num.current.textContent = String(pct);
      bar.current.style.width = `${pct}%`;
      return;
    }
    const t1 = gsap.to(shown.current, { v: pct, duration: 0.7, ease: "power2.out", onUpdate: () => { if (num.current) num.current.textContent = String(Math.round(shown.current.v)); } });
    const t2 = gsap.to(bar.current, { width: `${pct}%`, duration: 0.7, ease: "power2.out" });
    return () => { t1.kill(); t2.kill(); };
  }, [pct, reduce]);

  return (
    <div>
      <div className="flex items-end justify-between gap-3">
        <p className="flex items-baseline gap-1" aria-hidden>
          <span ref={num} className="tabular font-serif text-6xl leading-none">{pct}</span>
          <span className="text-2xl text-faint">%</span>
        </p>
        {elapsed && <p className="tabular pb-1 text-sm text-muted" title="Time elapsed">⏱ {elapsed}</p>}
      </div>
      <div role="progressbar" aria-label="Overall progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-busy={active}
        className="mt-4 h-2 w-full overflow-hidden rounded-full bg-hover">
        <div ref={bar} className={`h-full rounded-full bg-accent ${active ? "bar-shimmer" : ""}`} style={{ width: "0%" }} />
      </div>
    </div>
  );
}
