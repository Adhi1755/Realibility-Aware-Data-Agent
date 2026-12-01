import type { ReactNode } from "react";
import { cn } from "@/lib/utils/cn";

export type Tone = "ok" | "warn" | "fail" | "neutral" | "accent";

const tones: Record<Tone, string> = {
  ok: "bg-ok/12 text-ok",
  warn: "bg-warn/12 text-warn",
  fail: "bg-fail/12 text-fail",
  neutral: "bg-hover text-muted",
  accent: "bg-accent-soft text-accent",
};

export function Badge({ tone = "neutral", icon, children, className }: { tone?: Tone; icon?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium", tones[tone], className)}>
      {icon}
      {children}
    </span>
  );
}

export const levelTone = (level: string): Tone =>
  level === "VERY_HIGH" || level === "HIGH" ? "ok" : level === "MODERATE" ? "warn" : "fail";

export const verdictTone = (v: string): Tone => (v === "PASS" ? "ok" : v === "PASS_WITH_WARNING" ? "warn" : "fail");

export const conclusionTone = (c: string | null | undefined): Tone =>
  c === "positive" ? "ok" : c === "negative" ? "fail" : "neutral";
