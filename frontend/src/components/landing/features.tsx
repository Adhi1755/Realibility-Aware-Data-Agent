"use client";

import { Calculator, FileSearch, GitBranch, Layers, RotateCcw, ShieldCheck } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";

function Mini({ children }: { children: ReactNode }) {
  return <div className="glow-frame p-3 sm:p-5"><div className="rounded-3xl border border-border bg-surface p-5 text-left shadow-soft sm:p-6">{children}</div></div>;
}

function VerifiedVisual() {
  const rows = [["Totals recomputed", "ok"], ["Rows reconcile", "ok"], ["Chart matches table", "ok"], ["Winner is the maximum", "ok"]];
  return (
    <Mini>
      <p className="text-xs font-medium text-faint">Verification</p>
      <p className="mt-1 text-xl font-medium tracking-tight text-fg">14 / 14 checks passed</p>
      <ul className="mt-4 space-y-2.5">{rows.map(([t], i) => <li key={t} style={{ "--d": `${i * 0.35}s` } as React.CSSProperties} className="tick-in flex items-center gap-3 text-sm text-muted"><span className="grid size-5 place-items-center rounded-full bg-ok/15 text-ok"><ShieldCheck className="size-3" aria-hidden /></span>{t}</li>)}</ul>
    </Mini>
  );
}

const EDGES: [number, number, number, number][] = [[0, 1, 1, 0], [0, 1, 1, 2], [1, 0, 2, 1], [1, 2, 2, 1], [2, 1, 3, 1]];

function LineageVisual() {
  const nodes = [["Dataset", 0, 1], ["revenue", 1, 0], ["channel", 1, 2], ["Group + sum", 2, 1], ["Result", 3, 1]] as const;
  return (
    <Mini>
      <p className="text-xs font-medium text-faint">Data truth graph</p>
      <svg viewBox="0 0 420 170" className="mt-3 w-full" role="img" aria-label="Illustration of a lineage graph from dataset to result">
        {EDGES.map(([a, b, c, d], i) => (
          <path key={i} d={`M${a * 105 + 78} ${b * 62 + 28} C ${a * 105 + 100} ${b * 62 + 28}, ${c * 105 + 20} ${d * 62 + 28}, ${c * 105 + 28} ${d * 62 + 28}`} fill="none" className="flow stroke-accent/60" strokeWidth="1.5" />
        ))}
        {nodes.map(([t, x, y]) => (
          <g key={t}><rect x={x * 105 + 6} y={y * 62 + 10} width="86" height="36" rx="12" className={t === "Result" ? "fill-fg" : "fill-surface-2"} /><text x={x * 105 + 49} y={y * 62 + 33} textAnchor="middle" className={`text-[11px] ${t === "Result" ? "fill-white" : "fill-fg"}`}>{t}</text></g>
        ))}
      </svg>
    </Mini>
  );
}

function ReliabilityVisual() {
  const dots = [0.12, 0.2, 0.26, 0.33, 0.4, 0.45, 0.52, 0.58, 0.65, 0.7, 0.78, 0.85];
  return (
    <Mini>
      <p className="text-xs font-medium text-faint">Reliability across 30 analyses</p>
      <p className="mt-1 text-3xl font-medium tracking-tight text-fg">30 / 30 <span className="text-sm font-normal text-muted">agree</span></p>
      <svg viewBox="0 0 300 80" className="mt-3 w-full" role="img" aria-label="Illustrative specification curve"><line x1="0" y1="76" x2="300" y2="76" className="stroke-border" />
        {dots.map((v, i) => <circle key={i} cx={10 + i * 25} cy={70 - v * 60} r="4" className="dot-pulse fill-accent" style={{ "--d": `${i * 0.2}s` } as React.CSSProperties} />)}</svg>
    </Mini>
  );
}

const ROWS = [
  { icon: Calculator, title: "Computed, not guessed", body: "The language model only reads your question. Every number comes from a fixed set of allowlisted operations — never from model-written code — and is recomputed by a second implementation before it is called verified.", points: ["Totals, rankings, trends, counts, correlations", "Row accounting: total = used + excluded", "Failed checks hide the result instead of shipping it"], visual: <VerifiedVisual /> },
  { icon: GitBranch, title: "Traceable to your data", body: "Open any answer to see the dataset fingerprint, the columns, filters and row counts at every step, as an interactive graph. Re-run it later and RADA tells you whether it reproduces.", points: ["Execution record saved per answer", "Reproduction vs run on different data", "Honest when the source file is gone"], visual: <LineageVisual /> },
  { icon: Layers, title: "Tests whether a conclusion holds", body: "For “does X affect Y?” RADA runs 20–30 defensible analyses, audits each one and reports how stable the result is — and which choice could change it.", points: ["Covariates, outliers and standard errors varied", "Independent audit of every run", "Prototype score, clearly labelled"], visual: <ReliabilityVisual /> },
];

const SMALL = [
  { icon: FileSearch, title: "Honest uncertainty", body: "Verified, verified with data limits, statistical evidence or insufficient evidence — every answer says which." },
  { icon: RotateCcw, title: "Reproducible reruns", body: "Re-run any saved analysis and see an exact reproduction, a run on new data, or why it can’t be repeated." },
  { icon: ShieldCheck, title: "Plain-language explanations", body: "Prose is checked against the result, so a wrong winner, figure or direction is rejected before you read it." },
];

export function Features() {
  const root = useRef<HTMLElement>(null);
  useMotion(root, (el) => {
    el.querySelectorAll("[data-row]").forEach((row) => {
      gsap.fromTo(row.querySelectorAll("[data-from]"), { y: 36, opacity: 0 }, { y: 0, opacity: 1, duration: 0.8, ease: "power3.out", stagger: 0.12, scrollTrigger: { trigger: row, start: "top 78%", once: true } });
    });
    gsap.fromTo(el.querySelectorAll("[data-card]"), { y: 28, opacity: 0 }, { y: 0, opacity: 1, duration: 0.6, ease: "power3.out", stagger: 0.1, scrollTrigger: { trigger: el.querySelector("[data-cards]"), start: "top 85%", once: true } });
  });
  return (
    <section ref={root} id="features" className="bg-surface">
      <div className="mx-auto max-w-6xl px-5 py-24 sm:px-8">
        <h2 className="display mx-auto max-w-3xl text-center text-[clamp(2rem,5vw,3.6rem)]">Trust you can inspect, not just a confident answer.</h2>
        <div className="mt-24 space-y-32">
          {ROWS.map((r, i) => (
            <div key={r.title} data-row className="grid items-center gap-10 lg:grid-cols-2 lg:gap-20">
              <div data-from data-reveal className={i % 2 ? "lg:order-2" : ""}>
                <span className="grid size-12 place-items-center rounded-2xl bg-surface-2 text-fg"><r.icon className="size-5" aria-hidden /></span>
                <h3 className="display mt-6 text-[clamp(1.7rem,3.4vw,2.6rem)]">{r.title}</h3>
                <p className="mt-4 text-[17px] leading-relaxed text-muted">{r.body}</p>
                <ul className="mt-6 space-y-2.5">{r.points.map((p) => <li key={p} className="flex items-center gap-3 text-[15px] text-fg"><span className="size-1.5 rounded-full bg-accent" />{p}</li>)}</ul>
              </div>
              <div data-from data-reveal>{r.visual}</div>
            </div>
          ))}
        </div>
        <ul data-cards className="mt-32 grid gap-5 md:grid-cols-3">
          {SMALL.map(({ icon: Icon, title, body }) => (
            <li key={title} data-card data-reveal className="lift rounded-3xl bg-surface-2 p-8">
              <Icon className="size-6 text-fg" aria-hidden />
              <h3 className="mt-8 text-xl font-medium tracking-tight text-fg">{title}</h3>
              <p className="mt-2 text-[15px] leading-relaxed text-muted">{body}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
