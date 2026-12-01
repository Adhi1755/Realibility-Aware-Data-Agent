import { AlertTriangle, CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { Card, Eyebrow } from "@/components/ui/card";
import { cn } from "@/lib/utils/cn";
import type { AuditOverview } from "@/types/api";

function Count({ n, label, tone }: { n: number; label: string; tone?: "ok" | "warn" | "fail" }) {
  return (
    <div>
      <p className={cn("tabular text-4xl font-semibold tracking-tight", tone === "ok" && "text-ok", tone === "warn" && "text-warn", tone === "fail" && n > 0 && "text-fail")}>{n}</p>
      <p className="mt-1 text-xs font-medium text-faint">{label}</p>
    </div>
  );
}

export function AuditSummary({ audit, href }: { audit: AuditOverview; href?: string }) {
  const v = audit.verdicts;
  const verified = audit.reproducibility.verified ?? 0;
  const reviewed = audit.llm_reviews.completed ?? 0;
  return (
    <Card className="p-6 sm:p-8">
      <div className="flex items-start justify-between gap-4">
        <Eyebrow>Audit summary</Eyebrow>
        {href && <Link href={href} className="text-sm text-accent hover:underline">Inspect individual runs →</Link>}
      </div>
      <div className="mt-6 grid grid-cols-2 gap-6 sm:grid-cols-4">
        <Count n={audit.audited_runs} label="Audited" />
        <Count n={v.PASS ?? 0} label="Pass" tone="ok" />
        <Count n={v.PASS_WITH_WARNING ?? 0} label="Pass with warning" tone="warn" />
        <Count n={v.FAIL ?? 0} label="Fail" tone="fail" />
      </div>
      <ul className="mt-8 space-y-3 border-t border-border pt-6 text-sm">
        {audit.top_warnings.map((w) => (
          <li key={w.text} className="flex items-start gap-2.5 text-muted"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden /><span className="min-w-0"><span className="text-fg">{w.text}</span> <span className="tabular text-faint">· {w.count} {w.count === 1 ? "specification" : "specifications"}</span></span></li>
        ))}
        {audit.top_failure_reasons.map((w) => (
          <li key={w.text} className="flex items-start gap-2.5 text-muted"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-fail" aria-hidden /><span className="min-w-0"><span className="text-fg">{w.text}</span> <span className="tabular text-faint">· {w.count}</span></span></li>
        ))}
        <li className="flex items-center gap-2.5 text-muted"><CheckCircle2 className={cn("size-4 shrink-0", verified === audit.audited_runs ? "text-ok" : "text-warn")} aria-hidden /><span><span className="text-fg">Reproducibility</span> <span className="tabular">· {verified} / {audit.audited_runs} verified</span></span></li>
        <li className="flex items-center gap-2.5 text-muted"><CheckCircle2 className={cn("size-4 shrink-0", reviewed === audit.audited_runs ? "text-ok" : "text-warn")} aria-hidden /><span><span className="text-fg">Methodological review</span> <span className="tabular">· {reviewed} / {audit.audited_runs} completed</span></span></li>
      </ul>
    </Card>
  );
}
