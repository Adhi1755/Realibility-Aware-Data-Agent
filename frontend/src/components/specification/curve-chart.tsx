"use client";

import { useMemo, useRef, useState } from "react";
import { useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";
import { cn } from "@/lib/utils/cn";
import { fmtNumber, fmtP, fmtSigned } from "@/lib/utils/format";
import { CONCLUSION_LABEL, DIMENSION_LABEL } from "@/lib/constants/labels";
import { levelName, specNo } from "@/lib/utils/spec";
import type { CurvePoint, SpecificationCurve } from "@/types/api";

const M = { left: 205, right: 24, top: 20, bottom: 34 };
const CHART_H = 300;
const ROW_H = 20;
const STEP = 24; // px per specification; the container scrolls horizontally on narrow screens

type Row = { key: string; label: string; group: string; on: (p: CurvePoint) => boolean };

function buildRows(curve: SpecificationCurve): Row[] {
  const levels = (d: string) => curve.dimensions.find((x) => x.dimension === d)?.levels ?? [];
  const covs = [...new Set(curve.points.flatMap((p) => p.choices.covariates))].sort();
  return [
    ...levels("outlier_strategy").map((l) => ({ key: `o-${l}`, label: levelName(l), group: DIMENSION_LABEL.outlier_strategy!, on: (p: CurvePoint) => p.choices.outlier_strategy === l })),
    ...levels("standard_error").map((l) => ({ key: `s-${l}`, label: levelName(l), group: DIMENSION_LABEL.standard_error!, on: (p: CurvePoint) => p.choices.standard_error === l })),
    ...covs.map((c) => ({ key: `c-${c}`, label: c, group: DIMENSION_LABEL.covariates!, on: (p: CurvePoint) => p.choices.covariates.includes(c) })),
    ...levels("model").map((l) => ({ key: `m-${l}`, label: levelName(l), group: DIMENSION_LABEL.model!, on: (p: CurvePoint) => p.choices.model === l })),
  ];
}

function niceTicks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || 1;
  const raw = span / (n - 1);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const start = Math.ceil(lo / step) * step;
  const out: number[] = [];
  for (let v = start; v <= hi + 1e-9; v += step) out.push(Number(v.toPrecision(10)));
  return out;
}

export function CurveChart({ curve, selectedId, onSelect }: { curve: SpecificationCurve; selectedId: string | null; onSelect: (p: CurvePoint) => void }) {
  const pts = curve.points;
  const rows = useMemo(() => buildRows(curve), [curve]);
  const [hover, setHover] = useState<{ p: CurvePoint; x: number; y: number } | null>(null);
  const root = useRef<HTMLDivElement>(null);

  const width = M.left + M.right + Math.max(pts.length, 1) * STEP;
  const matrixTop = CHART_H + 8;
  const height = matrixTop + rows.length * ROW_H + 12;

  const { y, ticks } = useMemo(() => {
    const lo = Math.min(...pts.map((p) => p.ci_lower), ...pts.map((p) => p.effect));
    const hi = Math.max(...pts.map((p) => p.ci_upper), ...pts.map((p) => p.effect));
    const pad = (hi - lo || Math.abs(hi) || 1) * 0.08;
    const a = lo - pad, b = hi + pad;
    return { y: (v: number) => M.top + (1 - (v - a) / (b - a)) * (CHART_H - M.top - M.bottom), ticks: niceTicks(a, b, 6) };
  }, [pts]);
  const x = (i: number) => M.left + STEP / 2 + i * STEP;

  useMotion(root, (el) => {
    gsap.fromTo(el.querySelectorAll("[data-pt]"), { scale: 0, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.35, ease: "back.out(1.7)", stagger: { each: 0.012, from: "start" }, delay: 0.1 });
  }, [pts.length]);

  const med = curve.summary.effect_median;
  const zeroInRange = ticks.some((t) => t === 0) || (Math.min(...pts.map((p) => p.ci_lower)) < 0 && Math.max(...pts.map((p) => p.ci_upper)) > 0);

  let lastGroup = "";
  return (
    <div ref={root} className="relative">
      <div className="overflow-x-auto pb-2" tabIndex={0} role="region" aria-label="Specification curve (scrollable)">
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="block" role="group" aria-label={`Specification curve of ${pts.length} specifications ranked by effect estimate`}>
          {/* y grid + axis */}
          {ticks.map((t) => (
            <g key={t}>
              <line x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} stroke="currentColor" className="text-border" />
              <text x={M.left - 10} y={y(t)} textAnchor="end" dominantBaseline="middle" className="fill-muted text-xs tabular">{fmtNumber(t, 3)}</text>
            </g>
          ))}
          <text transform={`translate(14 ${CHART_H / 2}) rotate(-90)`} textAnchor="middle" className="fill-faint text-xs">Effect estimate</text>
          {zeroInRange && <line x1={M.left} x2={width - M.right} y1={y(0)} y2={y(0)} stroke="currentColor" className="text-border-strong" strokeDasharray="2 3" />}
          {med != null && (
            <g>
              <line x1={M.left} x2={width - M.right} y1={y(med)} y2={y(med)} stroke="currentColor" className="text-accent/60" strokeDasharray="5 4" />
              <text x={width - M.right} y={y(med) - 5} textAnchor="end" className="fill-accent text-[10px]">median {fmtNumber(med, 3)}</text>
            </g>
          )}

          {/* selected column band across chart + matrix */}
          {pts.map((p, i) => p.run_id === selectedId && <rect key="sel" x={x(i) - STEP / 2} y={M.top - 8} width={STEP} height={height - M.top} className="fill-hover" />)}

          {/* points */}
          {pts.map((p, i) => {
            const selected = p.run_id === selectedId;
            const cx = x(i), cy = y(p.effect);
            const tone = p.conclusion === "positive" ? { fill: "fill-ok", stroke: "stroke-ok" } : p.conclusion === "negative" ? { fill: "fill-fail", stroke: "stroke-fail" } : { fill: "fill-bg", stroke: "stroke-muted" };
            const label = `Specification ${specNo(p.run_index)}: effect ${fmtSigned(p.effect, 4)}, ${CONCLUSION_LABEL[p.conclusion]!.toLowerCase()}, audit ${p.audit_verdict.replace(/_/g, " ").toLowerCase()}`;
            return (
              <g key={p.run_id} data-pt role="button" tabIndex={0} aria-label={label} aria-pressed={selected}
                style={{ transformBox: "fill-box", transformOrigin: "center", cursor: "pointer" }}
                onMouseEnter={() => setHover({ p, x: cx, y: cy })} onMouseLeave={() => setHover(null)}
                onFocus={() => setHover({ p, x: cx, y: cy })} onBlur={() => setHover(null)}
                onClick={() => onSelect(p)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(p); } }}>
                <line x1={cx} x2={cx} y1={y(p.ci_upper)} y2={y(p.ci_lower)} className={cn(tone.stroke, "opacity-45")} strokeWidth={1.5} />
                <rect x={cx - STEP / 2} y={M.top - 8} width={STEP} height={CHART_H - M.top} fill="transparent" />
                {p.conclusion === "negative" ? (
                  <rect x={cx - 4.5} y={cy - 4.5} width={9} height={9} transform={`rotate(45 ${cx} ${cy})`} className={tone.fill} />
                ) : p.conclusion === "insignificant" ? (
                  <circle cx={cx} cy={cy} r={4.5} className={cn(tone.fill, tone.stroke)} strokeWidth={2} />
                ) : (
                  <circle cx={cx} cy={cy} r={4.5} className={tone.fill} />
                )}
                {p.is_baseline && <circle cx={cx} cy={cy} r={8} className="fill-none stroke-accent" strokeWidth={1.5} />}
                {selected && <circle cx={cx} cy={cy} r={11} className="fill-none stroke-fg" strokeWidth={1.5} />}
              </g>
            );
          })}
          <text x={M.left} y={CHART_H - 6} className="fill-faint text-xs">← lowest effect</text>
          <text x={width - M.right} y={CHART_H - 6} textAnchor="end" className="fill-faint text-xs">highest effect →</text>

          {/* specification choices matrix, same x scale */}
          {rows.map((r, ri) => {
            const top = matrixTop + ri * ROW_H;
            const header = r.group !== lastGroup ? (lastGroup = r.group) : null;
            return (
              <g key={r.key}>
                {header && <line x1={8} x2={width - M.right} y1={top - 1} y2={top - 1} stroke="currentColor" className="text-border" />}
                <text x={M.left - 10} y={top + ROW_H / 2} textAnchor="end" dominantBaseline="middle" className="fill-muted text-xs">{r.label}</text>
                {header && <text x={8} y={top + ROW_H / 2} dominantBaseline="middle" className="fill-faint text-[9px] font-medium">{header}</text>}
                {pts.map((p, i) => (
                  <circle key={p.run_id} cx={x(i)} cy={top + ROW_H / 2} r={r.on(p) ? 3.4 : 1.4} className={r.on(p) ? "fill-fg" : "fill-border-strong"} />
                ))}
              </g>
            );
          })}
        </svg>
      </div>

      {hover && (
        <div role="status" className={cn("pointer-events-none absolute z-10 w-60 rounded-xl border border-border-strong bg-surface-2 p-3 text-xs shadow-xl")}
          style={{ left: Math.min(Math.max(hover.x - (root.current?.querySelector("[role=region]")?.scrollLeft ?? 0) - 120, 0), Math.max((root.current?.clientWidth ?? 600) - 244, 0)), top: hover.y + 28 }}>
          <p className="font-medium text-fg">Specification #{specNo(hover.p.run_index)}{hover.p.is_baseline ? " · baseline" : ""}</p>
          <dl className="mt-1.5 space-y-0.5 text-muted">
            <div className="flex justify-between"><dt>Effect</dt><dd className="tabular text-fg">{fmtSigned(hover.p.effect, 4)}</dd></div>
            <div className="flex justify-between"><dt>95% CI</dt><dd className="tabular text-fg">{fmtNumber(hover.p.ci_lower, 3)} — {fmtNumber(hover.p.ci_upper, 3)}</dd></div>
            <div className="flex justify-between"><dt>p-value</dt><dd className="tabular text-fg">{fmtP(hover.p.p_value)}</dd></div>
            <div className="flex justify-between"><dt>Conclusion</dt><dd className="text-fg">{CONCLUSION_LABEL[hover.p.conclusion]}</dd></div>
            <div className="flex justify-between"><dt>Audit</dt><dd className="text-fg">{hover.p.audit_verdict.replace(/_/g, " ")}</dd></div>
          </dl>
        </div>
      )}
    </div>
  );
}
