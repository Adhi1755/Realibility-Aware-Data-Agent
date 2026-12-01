import type { ReactNode } from "react";
import { cn } from "@/lib/utils/cn";

export function Stat({ label, value, hint, className }: { label: string; value: ReactNode; hint?: ReactNode; className?: string }) {
  return (
    <div className={cn("min-w-0", className)}>
      <p className="text-xs font-medium text-faint">{label}</p>
      <p className="tabular mt-1.5 truncate text-2xl font-semibold tracking-tight text-fg">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

export function Meter({ value, max = 100, tone = "accent", label, className }: { value: number; max?: number; tone?: "accent" | "ok" | "warn" | "fail"; label: string; className?: string }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const color = { accent: "bg-accent", ok: "bg-ok", warn: "bg-warn", fail: "bg-fail" }[tone];
  return (
    <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={Number.isFinite(value) ? value : 0}
      className={cn("h-1.5 w-full overflow-hidden rounded-full bg-hover", className)}>
      <div data-bar className={cn("h-full origin-left rounded-full", color)} style={{ width: `${pct}%` }} />
    </div>
  );
}
