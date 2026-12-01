import type { ReactNode } from "react";
import { cn } from "@/lib/utils/cn";

/** A titled block inside a panel: consistent heading, spacing and optional hint. */
export function Section({ title, hint, children, className }: { title: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("border-t border-border pt-5 first:border-t-0 first:pt-0 [&:not(:first-child)]:mt-5", className)}>
      <h4 className="text-[13px] font-semibold text-fg">{title}</h4>
      {hint && <p className="mt-0.5 text-xs text-faint">{hint}</p>}
      <div className="mt-3">{children}</div>
    </section>
  );
}

/** Two-column label/value list. */
export function KeyValue({ rows }: { rows: { label: string; value: ReactNode; mono?: boolean }[] }) {
  return (
    <dl className="divide-y divide-border rounded-xl border border-border">
      {rows.map((r) => (
        <div key={r.label} className="grid grid-cols-[10rem_1fr] gap-4 px-4 py-2.5 text-[13px] max-sm:grid-cols-1 max-sm:gap-1">
          <dt className="text-muted">{r.label}</dt>
          <dd className={cn("min-w-0 break-words text-fg", r.mono && "font-mono text-xs")}>{r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Metric({ label, value, tone }: { label: string; value: ReactNode; tone?: "ok" | "warn" | "fail" }) {
  return (
    <div className="rounded-xl border border-border bg-surface-2/50 px-4 py-3">
      <p className="text-[11px] font-medium text-faint">{label}</p>
      <p className={cn("tabular mt-1 text-lg font-semibold text-fg", tone === "ok" && "text-ok", tone === "warn" && "text-warn", tone === "fail" && "text-fail")}>{value}</p>
    </div>
  );
}
