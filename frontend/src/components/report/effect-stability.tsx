import { Card, Eyebrow } from "@/components/ui/card";
import { fmtNumber, fmtSigned } from "@/lib/utils/format";
import type { FinalReport } from "@/types/api";

/** Number line from the backend's min / median / max (and the primary estimate); positions are display scaling only. */
export function EffectStability({ report }: { report: FinalReport }) {
  const e = report.reliability.effect;
  if (!e) return null;
  const cap = report.reliability.config.effect_dispersion_cap;
  const primary = report.primary_result?.effect_estimate;
  const values = [e.minimum, e.maximum, e.median, ...(primary != null ? [primary] : [])];
  const lo = Math.min(...values), hi = Math.max(...values);
  const pad = (hi - lo || Math.abs(hi) || 1) * 0.12;
  const a = lo - pad, b = hi + pad;
  const x = (v: number) => ((v - a) / (b - a)) * 100;
  const stable = report.headline.conclusion_stability === 100;
  const disp = e.dispersion_in_standard_errors;
  const rel = e.relative_dispersion;

  return (
    <Card className="p-6 sm:p-8">
      <Eyebrow>Effect stability</Eyebrow>
      <h2 className="mt-1 text-sm text-muted">Effect range across {report.reliability.valid_runs} valid specifications</h2>

      <figure className="mt-10" aria-label={`Effect estimates range from ${fmtNumber(e.minimum)} to ${fmtNumber(e.maximum)}, median ${fmtNumber(e.median)}`}>
        <div className="relative mx-3 h-16">
          <div className="absolute inset-x-0 top-1/2 h-px bg-border-strong" />
          <div className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-accent/40" style={{ left: `${x(e.minimum)}%`, width: `${x(e.maximum) - x(e.minimum)}%` }} />
          {[{ v: e.minimum, l: "min" }, { v: e.maximum, l: "max" }].map((p) => (
            <span key={p.l} className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-accent bg-bg" style={{ left: `${x(p.v)}%` }} />
          ))}
          <span className="absolute top-1/2 h-6 w-0.5 -translate-x-1/2 -translate-y-1/2 bg-fg" style={{ left: `${x(e.median)}%` }} />
          {primary != null && <span className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rotate-45 bg-warn" style={{ left: `${x(primary)}%` }} title="Primary analysis estimate" />}
          <span className="tabular absolute -bottom-3 -translate-x-1/2 text-sm font-medium" style={{ left: `${x(e.minimum)}%` }}>{fmtNumber(e.minimum, 3)}</span>
          <span className="tabular absolute -bottom-3 -translate-x-1/2 text-sm font-medium" style={{ left: `${x(e.maximum)}%` }}>{fmtNumber(e.maximum, 3)}</span>
          <span className="tabular absolute -top-5 -translate-x-1/2 whitespace-nowrap text-xs text-muted" style={{ left: `${x(e.median)}%` }}>median {fmtNumber(e.median, 3)}</span>
        </div>
        <figcaption className="mt-8 flex flex-wrap gap-x-5 gap-y-1 text-xs text-faint">
          <span><span className="mr-1.5 inline-block size-2.5 rounded-full border-2 border-accent align-middle" />min / max</span>
          <span><span className="mr-1.5 inline-block h-3 w-0.5 bg-fg align-middle" />median</span>
          {primary != null && <span><span className="mr-1.5 inline-block size-2 rotate-45 bg-warn align-middle" />primary analysis ({fmtSigned(primary, 3)})</span>}
        </figcaption>
      </figure>

      <dl className="mt-8 grid gap-6 border-t border-border pt-6 sm:grid-cols-3">
        <div><dt className="text-xs text-faint">Relative spread</dt><dd className="tabular mt-1.5 text-2xl font-semibold">{rel == null ? "—" : `${(rel * 100).toFixed(0)}%`}</dd></div>
        <div><dt className="text-xs text-faint">Spread (max − min)</dt><dd className="tabular mt-1.5 text-2xl font-semibold">{fmtNumber(e.range, 3)}</dd></div>
        <div><dt className="text-xs text-faint">Std. deviation</dt><dd className="tabular mt-1.5 text-2xl font-semibold">{fmtNumber(e.std, 3)}</dd></div>
      </dl>
      <p className="mt-6 text-sm leading-relaxed text-muted">
        The estimated effect changes across analytical choices
        {stable ? ", but the overall conclusion remains the same in every valid specification." : ", and the conclusion is not the same in every valid specification."}
        {" "}Relative spread is the standard deviation of the estimates divided by the larger of the typical effect size and its typical standard error{disp != null ? ` (${disp.toFixed(2)} standard errors)` : ""}; the effect-stability score reaches 0 at {cap * 100}%.
      </p>
    </Card>
  );
}
