import { cell, type Chart } from "@/lib/query/record";

const W = 640;

/** Chart drawn only from `result.chart` (which the backend verified equals the result table). */
export function ResultChart({ chart }: { chart: Chart }) {
  const vals = chart.values.map((v) => v ?? 0);
  const max = Math.max(...vals, 0);
  const min = Math.min(...vals, 0);
  const span = max - min || 1;
  const summary = `${chart.type} chart of ${chart.y_label} by ${chart.x_label}: ${chart.labels.map((l, i) => `${l} ${cell(chart.values[i])}`).join(", ")}`;

  if (chart.type === "bar") {
    const rowH = 28;
    const labelW = 150;
    const h = chart.labels.length * rowH + 8;
    return (
      <svg viewBox={`0 0 ${W} ${h}`} role="img" aria-label={summary} className="w-full text-fg">
        {chart.labels.map((label, i) => {
          const v = chart.values[i] ?? 0;
          const w = Math.max(1, ((Math.abs(v)) / (Math.max(Math.abs(max), Math.abs(min)) || 1)) * (W - labelW - 90));
          return (
            <g key={`${label}-${i}`} transform={`translate(0 ${i * rowH + 4})`}>
              <text x={labelW - 8} y={16} textAnchor="end" className="fill-muted text-[12px]">{label.length > 22 ? `${label.slice(0, 21)}…` : label}</text>
              <rect x={labelW} y={4} width={w} height={18} rx={4} className={v < 0 ? "fill-fail/70" : "fill-accent"} />
              <text x={labelW + w + 6} y={17} className="tabular fill-fg text-[12px]">{cell(chart.values[i])}</text>
            </g>
          );
        })}
      </svg>
    );
  }

  const H = 170, padL = 8, padB = 26, padT = 10;
  const n = chart.labels.length;
  const x = (i: number) => padL + (n === 1 ? (W - padL * 2) / 2 : (i / (n - 1)) * (W - padL * 2));
  const y = (v: number) => padT + (1 - (v - min) / span) * (H - padT - padB);
  const tick = (i: number) => n <= 8 || i % Math.ceil(n / 8) === 0 || i === n - 1;

  if (chart.type === "line") {
    const pts = chart.values.map((v, i) => (v === null ? null : `${x(i)},${y(v)}`)).filter(Boolean).join(" ");
    return (
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} className="w-full">
        <line x1={padL} x2={W - padL} y1={y(Math.max(min, 0))} y2={y(Math.max(min, 0))} className="stroke-border-strong" />
        <polyline points={pts} fill="none" strokeWidth={2} className="stroke-accent" />
        {chart.values.map((v, i) => v !== null && <circle key={i} cx={x(i)} cy={y(v)} r={3} className="fill-accent" />)}
        {chart.labels.map((l, i) => tick(i) && <text key={i} x={x(i)} y={H - 8} textAnchor="middle" className="fill-faint text-[11px]">{l}</text>)}
        <text x={W - padL} y={10} textAnchor="end" className="tabular fill-faint text-[11px]">max {cell(max)}</text>
      </svg>
    );
  }

  const bw = (W - padL * 2) / n;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} className="w-full">
      {vals.map((v, i) => (
        <rect key={i} x={padL + i * bw + 1} y={y(v)} width={Math.max(1, bw - 2)} height={Math.max(0, y(0) - y(v))} rx={2} className="fill-accent" />
      ))}
      {chart.labels.map((l, i) => tick(i) && <text key={i} x={padL + i * bw + bw / 2} y={H - 8} textAnchor="middle" className="fill-faint text-[10px]">{l.split("–")[0]}</text>)}
    </svg>
  );
}
