"use client";

import { CheckCircle2, MinusCircle, XCircle, AlertTriangle } from "lucide-react";
import { Badge, conclusionTone, verdictTone } from "@/components/ui/badge";
import { Disclosure } from "@/components/ui/disclosure";
import { Drawer } from "@/components/ui/drawer";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/state";
import { useRun, useRunAudit } from "@/hooks/use-analysis-report";
import { ApiError } from "@/lib/api/client";
import { METHOD_LABEL, VERDICT_LABEL } from "@/lib/constants/labels";
import { fmtDate, fmtDuration, fmtNumber, fmtP, fmtSigned } from "@/lib/utils/format";
import { covariateText, levelName, specNo } from "@/lib/utils/spec";
import type { AuditCheck } from "@/types/api";

const CHECK_ICON: Record<AuditCheck["status"], React.ReactNode> = {
  passed: <CheckCircle2 className="size-4 text-ok" aria-label="passed" />,
  failed: <XCircle className="size-4 text-fail" aria-label="failed" />,
  warning: <AlertTriangle className="size-4 text-warn" aria-label="warning" />,
  skipped: <MinusCircle className="size-4 text-faint" aria-label="skipped" />,
};

function KV({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex justify-between gap-6 py-1.5"><dt className="text-muted">{k}</dt><dd className="tabular min-w-0 break-words text-right text-fg">{v}</dd></div>;
}

function RunBody({ runId }: { runId: string }) {
  const run = useRun(runId);
  const audit = useRunAudit(runId);

  if (run.isPending) return <div className="space-y-4"><Skeleton className="h-8 w-48" /><Skeleton className="h-40" /><Skeleton className="h-32" /></div>;
  if (run.isError) return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  const r = run.data, s = r.specification, res = r.result;
  const a = audit.data;
  const auditMissing = audit.isError && audit.error instanceof ApiError && audit.error.status === 404;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-xl font-semibold tracking-tight">Specification #{specNo(r.run_index)}</h3>
        {r.is_baseline && <Badge tone="accent">Baseline</Badge>}
        {a && <Badge tone={verdictTone(a.verdict)}>{VERDICT_LABEL[a.verdict]}</Badge>}
        {r.status === "failed" && <Badge tone="fail">Execution failed</Badge>}
      </div>

      <dl className="divide-y divide-border rounded-xl border border-border px-4 text-sm">
        <KV k="Method" v={METHOD_LABEL[s.model] ?? s.model} />
        <KV k="Target" v={<span className="font-mono text-xs">{s.target}</span>} />
        <KV k="Predictor" v={<span className="font-mono text-xs">{s.predictor}</span>} />
        <KV k="Covariates" v={<span className="font-mono text-xs">{covariateText(s.covariates ?? [])}</span>} />
        <KV k="Outliers" v={levelName(s.outlier_strategy)} />
        <KV k="Standard error" v={levelName(s.standard_error)} />
      </dl>

      {res ? (
        <dl className="divide-y divide-border rounded-xl border border-border px-4 text-sm">
          <KV k="Effect" v={<span className="text-base font-semibold">{fmtSigned(res.effect_estimate, 4)}</span>} />
          <KV k={`${Math.round(res.confidence_interval.level * 100)}% CI`} v={`${fmtNumber(res.confidence_interval.lower, 4)} — ${fmtNumber(res.confidence_interval.upper, 4)}`} />
          <KV k="p-value" v={fmtP(res.p_value)} />
          <KV k="Conclusion" v={<Badge tone={!res.significant ? "neutral" : conclusionTone(res.direction === "positive" ? "positive" : "negative")}>{!res.significant ? "Insignificant" : res.direction}</Badge>} />
          <KV k="Sample size" v={res.sample_size.toLocaleString()} />
          {(res.rows_dropped_outliers > 0 || res.values_modified_outliers > 0) && <KV k="Outlier handling" v={res.rows_dropped_outliers ? `${res.rows_dropped_outliers} rows removed` : `${res.values_modified_outliers} values winsorized`} />}
        </dl>
      ) : (
        <div role="alert" className="rounded-xl border border-fail/30 bg-fail/[0.05] p-4 text-sm">
          <p className="font-medium text-fail">No result: {r.error_code ?? "execution failed"}</p>
          {r.error_message && <p className="mt-1 text-muted">{r.error_message}</p>}
        </div>
      )}

      <div className="space-y-3">
        {audit.isPending && <Skeleton className="h-24" />}
        {auditMissing && <p className="text-sm text-muted">This run has not been audited yet.</p>}
        {audit.isError && !auditMissing && <ErrorState error={audit.error} onRetry={() => audit.refetch()} />}
        {a && (
          <>
            <Disclosure title="Deterministic checks" defaultOpen={a.deterministic_verdict === "FAIL"} meta={<Badge tone={verdictTone(a.deterministic_verdict)}>{VERDICT_LABEL[a.deterministic_verdict]}</Badge>}>
              <ul className="space-y-2">{a.checks.map((c) => <li key={c.name} className="flex items-start gap-2.5">{CHECK_ICON[c.status]}<span><span className="font-mono text-xs text-fg">{c.name}</span><br /><span className="text-[13px]">{c.message}</span></span></li>)}</ul>
            </Disclosure>
            <Disclosure title="Reproducibility" meta={<Badge tone={a.reproducibility.status === "verified" ? "ok" : a.reproducibility.status === "skipped" ? "neutral" : "fail"}>{a.reproducibility.status}</Badge>}>
              <p>{a.reproducibility.message}</p>
              {a.reproducibility.max_abs_difference != null && <p className="mt-2 font-mono text-xs">max |Δ| = {a.reproducibility.max_abs_difference}</p>}
              {(a.reproducibility.mismatched_fields?.length ?? 0) > 0 && <p className="mt-2 text-fail">Mismatched: {a.reproducibility.mismatched_fields?.join(", ")}</p>}
            </Disclosure>
            <Disclosure title="LLM review" meta={<Badge tone={a.llm_status === "completed" ? (a.llm_review ? verdictTone(a.llm_review.verdict) : "neutral") : "neutral"}>{a.llm_review ? VERDICT_LABEL[a.llm_review.verdict] : a.llm_status}</Badge>}>
              {a.llm_review ? (
                <div className="space-y-3">
                  <p className="text-fg">{a.llm_review.summary}</p>
                  <div><p className="text-xs text-faint">Methodological appropriateness</p><p>{a.llm_review.methodological_appropriateness}</p></div>
                  <div><p className="text-xs text-faint">Variable usage</p><p>{a.llm_review.variable_usage}</p></div>
                  <div><p className="text-xs text-faint">Statistical reasoning</p><p>{a.llm_review.statistical_reasoning}</p></div>
                  {a.llm_review.warnings.length > 0 && <ul className="list-disc space-y-1 pl-5 text-warn">{a.llm_review.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
                  {a.llm_model && <p className="font-mono text-xs text-faint">{a.llm_model}</p>}
                </div>
              ) : <p>{a.llm_error ?? `Review ${a.llm_status}.`}</p>}
            </Disclosure>
            {(a.failure_reasons.length > 0 || a.warnings.length > 0) && (
              <ul className="space-y-1.5 text-sm">
                {a.failure_reasons.map((f) => <li key={f} className="text-fail">✗ {f}</li>)}
                {a.warnings.map((w) => <li key={w} className="text-warn">⚠ {w}</li>)}
              </ul>
            )}
          </>
        )}
        <Disclosure title="Execution metadata">
          <dl className="divide-y divide-border text-sm">
            <KV k="Status" v={r.status} />
            <KV k="Duration" v={fmtDuration(r.duration_ms)} />
            <KV k="Started" v={fmtDate(r.started_at, true)} />
            <KV k="Finished" v={fmtDate(r.finished_at, true)} />
            <KV k="Specification hash" v={<span className="font-mono text-xs">{r.spec_hash.slice(0, 16)}…</span>} />
            <KV k="Run ID" v={<span className="font-mono text-xs">{r.id}</span>} />
            {r.error_code && <KV k="Error code" v={r.error_code} />}
          </dl>
        </Disclosure>
      </div>
    </div>
  );
}

export function RunDetailDrawer({ runId, onClose }: { runId: string | null; onClose: () => void }) {
  return (
    <Drawer open={!!runId} onClose={onClose} title="Specification detail">
      {runId && <RunBody runId={runId} />}
    </Drawer>
  );
}
