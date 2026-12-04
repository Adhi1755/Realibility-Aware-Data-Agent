"use client";

import { ArrowRight, CheckCircle2, RefreshCw, ShieldAlert, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Section } from "@/components/ui/section";
import { describeError } from "@/components/ui/state";
import { useReadinessActions } from "@/hooks/use-readiness";
import type { ColumnReadiness, ReadinessReport, TaskSpec } from "@/types/api";
import { STATE_LABEL } from "./labels";

const TASKS: { value: TaskSpec["type"] | ""; label: string }[] = [
  { value: "", label: "General (no specific analysis)" }, { value: "eda", label: "Exploratory analysis" }, { value: "correlation", label: "Correlation" },
  { value: "regression", label: "Linear regression" }, { value: "classification", label: "Classification" }, { value: "time_series", label: "Time series" },
];
const field = "h-9 rounded-lg border border-border-strong bg-surface px-3 text-sm outline-none focus:border-fg";

function Tile({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "warn" | "fail" | "ok" }) {
  return <div className="rounded-2xl border border-border bg-surface-2/50 px-4 py-3.5"><p className="text-xs text-faint">{label}</p><p className={`tabular mt-1 text-xl font-semibold tracking-tight ${tone === "warn" ? "text-warn" : tone === "fail" ? "text-fail" : tone === "ok" ? "text-ok" : "text-fg"}`}>{value}</p>{hint && <p className="mt-0.5 text-[11px] text-faint">{hint}</p>}</div>;
}

function TaskPicker({ columns, task, setTask }: { columns: ColumnReadiness[]; task: TaskSpec | null; setTask: (t: TaskSpec | null) => void }) {
  const names = columns.map((c) => c.name);
  const type = task?.type ?? "";
  const set = (patch: Partial<TaskSpec>) => task && setTask({ ...task, ...patch });
  return (
    <div className="space-y-3 rounded-2xl border border-border p-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm"><span className="mb-1 block font-medium text-fg">Check readiness for</span>
          <select className={field} value={type} onChange={(e) => setTask(e.target.value ? { type: e.target.value as TaskSpec["type"], target: null, predictors: [], time_column: null } : null)}>{TASKS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></label>
        {task && task.type !== "eda" && task.type !== "time_series" && <label className="text-sm"><span className="mb-1 block font-medium text-fg">{task.type === "correlation" ? "First column" : "Target"}</span>
          <select className={field} value={task.target ?? ""} onChange={(e) => set({ target: e.target.value || null })}><option value="">Choose…</option>{names.map((n) => <option key={n}>{n}</option>)}</select></label>}
        {task?.type === "time_series" && <><label className="text-sm"><span className="mb-1 block font-medium text-fg">Time column</span><select className={field} value={task.time_column ?? ""} onChange={(e) => set({ time_column: e.target.value || null })}><option value="">Choose…</option>{names.map((n) => <option key={n}>{n}</option>)}</select></label>
          <label className="text-sm"><span className="mb-1 block font-medium text-fg">Value column</span><select className={field} value={task.target ?? ""} onChange={(e) => set({ target: e.target.value || null })}><option value="">Choose…</option>{names.map((n) => <option key={n}>{n}</option>)}</select></label></>}
      </div>
      {task && task.type !== "time_series" && (
        <fieldset><legend className="mb-1 text-sm font-medium text-fg">{task.type === "correlation" ? "Second column" : task.type === "eda" ? "Columns" : "Predictors / features"}</legend>
          <div className="flex max-h-24 flex-wrap gap-x-4 gap-y-1.5 overflow-y-auto">{names.filter((n) => n !== task.target || task.type === "eda").map((n) => {
            const on = (task.predictors ?? []).includes(n);
            return <label key={n} className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={on} onChange={() => set({ predictors: on ? (task.predictors ?? []).filter((x) => x !== n) : [...(task.predictors ?? []), n] })} /><span className="font-mono">{n}</span></label>;
          })}</div></fieldset>
      )}
      {!task && <p className="text-xs text-muted">Pick an analysis to see the checks that depend on it (e.g. whether the target is numeric). Missing values and outliers alone never block an analysis.</p>}
    </div>
  );
}

export function OverviewTab({ datasetId, report, task, setTask, onContinue, onGoColumns }: {
  datasetId: string; report: ReadinessReport; task: TaskSpec | null; setTask: (t: TaskSpec | null) => void; onContinue: () => void; onGoColumns: () => void;
}) {
  const { applySafe, rerun } = useReadinessActions(datasetId);
  const o = report.overview;
  const st = STATE_LABEL[report.readiness.status] ?? STATE_LABEL["needs_review"]!;
  const blocked = report.readiness.status === "blocked";
  const safeCount = report.columns.filter((c) => c.status === "needs_action" && c.recommendation?.safe_to_bulk_apply).length;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <Tile label="Rows × columns" value={`${o.rows.toLocaleString()} × ${o.columns}`} hint={o.rows !== o.original_rows || o.columns !== o.original_columns ? `originally ${o.original_rows.toLocaleString()} × ${o.original_columns}` : `${o.file_type.toUpperCase()} · ${(o.file_size_bytes / 1024).toFixed(0)} KB`} />
        <Tile label="Duplicate rows" value={o.duplicate_rows.toLocaleString()} tone={o.duplicate_rows ? "warn" : undefined} />
        <Tile label="Missing values" value={o.missing_cells.toLocaleString()} hint={`${o.missing_pct}% of cells${o.marker_like_cells ? ` · ${o.marker_like_cells} marker-like` : ""}`} />
        <Tile label="Possible type mismatches" value={String(o.columns_with_type_mismatch)} tone={o.columns_with_type_mismatch ? "warn" : "ok"} hint="columns to review" />
        <Tile label="Issues detected" value={String(o.issue_count)} tone={o.issue_count ? "warn" : "ok"} hint="warnings and errors" />
        <Tile label="Data-quality score" value={o.quality_score == null ? "—" : `${o.quality_score.toFixed(1)} / 100`} hint="existing score; not readiness" />
        <Tile label="Corrections applied" value={String(o.transformations_applied)} hint="to the working copy" />
        <div className="rounded-2xl border border-border px-4 py-3.5"><p className="text-xs text-faint">Data readiness</p><p className="mt-1.5"><Badge tone={st.tone} className="px-3 py-1 text-sm">{st.label}</Badge></p></div>
      </div>

      <Section title="Readiness" hint="Separate from the quality score and judged for the analysis you intend to run.">
        <TaskPicker columns={report.columns} task={task} setTask={setTask} />
        <div className={`mt-4 rounded-2xl border p-4 ${blocked ? "border-fail/30 bg-fail/[0.04]" : report.readiness.status === "passed" ? "border-ok/30 bg-ok/[0.04]" : "border-warn/30 bg-warn/[0.04]"}`}>
          <p className="flex items-center gap-2 text-sm font-medium text-fg">{blocked ? <ShieldAlert className="size-4 text-fail" aria-hidden /> : <CheckCircle2 className="size-4 text-ok" aria-hidden />}{report.readiness.headline}</p>
          {report.readiness.checks.length > 0 && (
            <ul className="mt-3 space-y-2">{report.readiness.checks.map((c, i) => (
              <li key={c.code + i} className="flex gap-2.5 text-[13px] text-muted"><Badge tone={c.level === "blocking" ? "fail" : c.level === "review" ? "warn" : "neutral"}>{c.level === "blocking" ? "blocking" : c.level === "review" ? "review" : "note"}</Badge>
                <span>{c.message}{c.action && <span className="text-faint"> — {c.action}</span>}</span></li>))}</ul>)}
          <p className="mt-3 text-[11px] text-faint">{report.readiness.disclaimer}</p>
        </div>
      </Section>

      <div className="flex flex-wrap items-center gap-2.5 border-t border-border pt-5">
        <Button variant="secondary" loading={applySafe.isPending} disabled={safeCount === 0} title={safeCount === 0 ? "No high-confidence, lossless correction is available" : "Apply every high-confidence, lossless correction"} onClick={() => applySafe.mutate()} icon={<Sparkles className="size-4" aria-hidden />}>Apply all safe corrections{safeCount ? ` (${safeCount})` : ""}</Button>
        <Button variant="secondary" loading={rerun.isPending} onClick={() => rerun.mutate(task)} icon={<RefreshCw className="size-4" aria-hidden />}>Re-run profiling</Button>
        <Button variant="ghost" onClick={onGoColumns}>Review columns</Button>
        <Button className="ml-auto" disabled={blocked} onClick={onContinue} icon={<ArrowRight className="size-4" aria-hidden />}>Continue to analysis</Button>
      </div>
      {applySafe.isError && <p role="alert" className="rounded-xl border border-fail/30 bg-fail/[0.06] px-4 py-3 text-sm text-fail">Could not apply the safe corrections: {describeError(applySafe.error).body}{describeError(applySafe.error).requestId ? ` (request ${describeError(applySafe.error).requestId})` : ""}</p>}
      {rerun.isError && <p role="alert" className="rounded-xl border border-fail/30 bg-fail/[0.06] px-4 py-3 text-sm text-fail">Could not re-run profiling: {describeError(rerun.error).body}</p>}
      {applySafe.data && !applySafe.isPending && (
        <div role="status" className="rounded-xl border border-ok/30 bg-ok/[0.05] px-4 py-3 text-sm text-muted">
          <p className="font-medium text-fg">{applySafe.data.applied.length ? `Applied ${applySafe.data.applied.length} safe correction(s): ${applySafe.data.applied.map((a) => a.columns.join(", ")).join("; ")}.` : "No safe correction could be applied."}</p>
          {applySafe.data.skipped.length > 0 && <p className="mt-1">Left for your review: {applySafe.data.skipped.map((s) => `${s.column} (${s.reason})`).join("; ")}.</p>}
        </div>
      )}
      {safeCount === 0 && !applySafe.data && (
        <p className="text-sm text-muted">
          Nothing is eligible for one-click correction right now. “Safe” means high confidence, lossless, and no value that fails to convert
          {report.columns.some((c) => c.status === "needs_action") ? <> — {report.columns.filter((c) => c.status === "needs_action").length} column(s) still need your review in the <button type="button" onClick={onGoColumns} className="font-medium text-accent underline underline-offset-2">Columns tab</button>.</> : <> — and every recommendation has already been handled.</>}
        </p>
      )}
      {blocked && <p className="text-sm text-fail">Continue is disabled while there are blocking issues for the chosen analysis.</p>}
    </div>
  );
}
