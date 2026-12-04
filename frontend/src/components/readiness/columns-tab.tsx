"use client";

import { ChevronRight, Search } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { KeyValue } from "@/components/ui/section";
import { useReadinessActions } from "@/hooks/use-readiness";
import { cn } from "@/lib/utils/cn";
import type { ColumnReadiness, TransformSpecInput } from "@/types/api";
import { CONF_LABEL, KIND_LABEL, SEMANTIC_LABEL, STATUS_LABEL } from "./labels";

const FILTERS = [["all", "All columns"], ["needs_action", "Needs review"], ["converted", "Corrected"], ["issues", "With issues"]] as const;

function Details({ c }: { c: ColumnReadiness }) {
  const r = c.recommendation;
  const stats = Object.entries(c.stats ?? {}).filter(([, v]) => typeof v !== "object");
  return (
    <div className="grid gap-5 bg-surface-2/40 px-6 py-5 text-[13px] lg:grid-cols-2">
      <div className="space-y-4">
        <KeyValue rows={[
          { label: "Technical type", value: c.storage_type, mono: true }, { label: "Meaning (semantic)", value: `${SEMANTIC_LABEL[c.semantic_type] ?? c.semantic_type}` },
          { label: "Value-based type", value: c.inferred_type }, { label: "Distinct values", value: `${c.distinct_count.toLocaleString()} (${c.unique_pct}% of non-missing)` },
          { label: "Missing", value: `${c.counts.null} null · ${c.counts.empty} empty · ${c.counts.whitespace} spaces only · ${c.counts.marker} marker-like` },
          { label: "Sample values", value: (c.samples ?? []).length ? (c.samples ?? []).map((s) => JSON.stringify(s)).join(", ") : "—" },
        ]} />
        {(c.semantic_reasons ?? []).length > 0 && <ul className="list-disc space-y-1 pl-5 text-muted">{(c.semantic_reasons ?? []).map((x) => <li key={x}>{x}</li>)}</ul>}
        {stats.length > 0 && <KeyValue rows={stats.map(([k, v]) => ({ label: k.replaceAll("_", " "), value: typeof v === "number" ? Number(v.toPrecision(6)).toLocaleString() : String(v) }))} />}
      </div>
      <div className="space-y-4">
        {r && (
          <div>
            <p className="mb-1.5 font-semibold text-fg">Why {KIND_LABEL[r.kind]?.toLowerCase() ?? r.kind}?</p>
            <ul className="list-disc space-y-1 pl-5 text-muted">{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul>
            {r.kind.startsWith("convert") && r.stats.total_non_missing > 0 && <p className="mt-2 text-xs text-muted">{r.stats.convertible.toLocaleString()} of {r.stats.total_non_missing.toLocaleString()} values convert · {r.stats.failed.toLocaleString()} fail · {r.stats.marker_values.toLocaleString()} marker string(s) · {r.stats.new_missing_if_applied.toLocaleString()} would become missing.</p>}
            {r.warnings.map((w) => <p key={w} className="mt-1.5 text-xs text-warn">⚠ {w}</p>)}
          </div>
        )}
        {c.issues.length > 0 && <div><p className="mb-1.5 font-semibold text-fg">Detected issues</p><ul className="space-y-1.5">{c.issues.map((i) => <li key={i.code + i.message} className="flex gap-2 text-muted"><Badge tone={i.severity === "error" ? "fail" : i.severity === "warning" ? "warn" : "neutral"}>{i.certainty === "confirmed" ? i.severity : `possible ${i.severity}`}</Badge><span>{i.message}</span></li>)}</ul></div>}
        {!r && c.issues.length === 0 && <p className="text-muted">Nothing needs attention in this column.</p>}
      </div>
    </div>
  );
}

export function ColumnsTab({ datasetId, columns, onOpenTransform }: { datasetId: string; columns: ColumnReadiness[]; onOpenTransform: (spec: TransformSpecInput, c: ColumnReadiness) => void }) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("all");
  const [open, setOpen] = useState<string | null>(null);
  const { apply, decide } = useReadinessActions(datasetId);
  const rows = useMemo(() => columns.filter((c) => c.name.toLowerCase().includes(q.toLowerCase()) && (filter === "all" || (filter === "issues" ? c.issues.some((i) => i.severity !== "info") : c.status === filter))), [columns, q, filter]);
  const busy = apply.isPending || decide.isPending;

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <label className="relative"><span className="sr-only">Search columns</span><Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search columns" className="h-10 w-60 rounded-full border border-border-strong bg-surface pl-9 pr-4 text-sm outline-none focus:border-fg" /></label>
        <div role="group" aria-label="Filter columns" className="flex flex-wrap gap-1.5">{FILTERS.map(([v, l]) => <button key={v} type="button" aria-pressed={filter === v} onClick={() => setFilter(v)} className={cn("rounded-full border px-3.5 py-1.5 text-sm transition-colors", filter === v ? "border-fg bg-fg text-bg" : "border-border-strong text-muted hover:bg-hover")}>{l}</button>)}</div>
        <p className="ml-auto text-xs text-faint">{rows.length} of {columns.length} columns</p>
      </div>
      {apply.isError && <p role="alert" className="mb-3 text-sm text-fail">That change could not be applied. Open the preview to see why.</p>}
      <div className="overflow-x-auto rounded-2xl border border-border">
        <table className="w-full text-left text-[13px]">
          <caption className="sr-only">Column profile and recommendations</caption>
          <thead className="bg-surface-2 text-xs text-faint"><tr>{["Column", "Current type", "Recommended", "Missing", "Invalid", "Reason", "Status", "Actions"].map((h) => <th key={h} scope="col" className={cn("px-3 py-2.5 font-medium", h === "Reason" && "hidden 2xl:table-cell")}>{h}</th>)}</tr></thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={8} className="px-4 py-10 text-center text-muted">No columns match.</td></tr>}
            {rows.map((c) => {
              const r = c.recommendation;
              const st = STATUS_LABEL[c.status] ?? STATUS_LABEL["ok"]!;
              const direct = !!r && r.safe_to_bulk_apply && !r.requires_choice && r.stats.failed === 0 && r.stats.marker_values === 0;
              const open_ = open === c.name;
              return (
                <Fragment key={c.name}>
                  <tr className="border-t border-border align-top">
                    <td className="px-3 py-3"><button type="button" onClick={() => setOpen(open_ ? null : c.name)} aria-expanded={open_} className="flex items-center gap-1.5 font-mono text-xs font-medium text-fg"><ChevronRight className={cn("size-3.5 text-faint transition-transform", open_ && "rotate-90")} aria-hidden />{c.name}</button></td>
                    <td className="px-3 py-3"><span className="text-fg">{c.current_label}</span><span className="block text-[11px] text-faint">{SEMANTIC_LABEL[c.semantic_type] ?? c.semantic_type}</span></td>
                    <td className="px-3 py-3">{r && c.status !== "converted" ? <><span className="text-fg">{r.target_label}</span><span className="mt-1 block"><Badge tone={CONF_LABEL[r.confidence]?.tone}>{CONF_LABEL[r.confidence]?.label}</Badge></span></> : <span className="text-faint">—</span>}</td>
                    <td className="tabular px-3 py-3 text-fg">{c.missing_count.toLocaleString()}<span className="block text-[11px] text-faint">{c.missing_pct}%</span></td>
                    <td className="tabular px-3 py-3 text-fg">{c.invalid_count ? <span className="text-fail">{c.invalid_count.toLocaleString()}</span> : "0"}</td>
                    <td className="hidden max-w-60 px-3 py-3 text-muted 2xl:table-cell">{r && c.status === "needs_action" ? r.reasons[0] : c.issues[0]?.message ?? "—"}</td>
                    <td className="px-3 py-3"><Badge tone={st.tone}>{st.label}</Badge></td>
                    <td className="px-3 py-3">
                      <div className="flex flex-wrap gap-1.5">
                        {r && c.status === "needs_action" && <>
                          <Button size="sm" variant="secondary" onClick={() => onOpenTransform(r.spec as TransformSpecInput, c)}>Preview</Button>
                          {direct ? <Button size="sm" loading={apply.isPending} disabled={busy} onClick={() => apply.mutate(r.spec as TransformSpecInput)}>Apply</Button>
                            : <Button size="sm" disabled={busy} onClick={() => onOpenTransform(r.spec as TransformSpecInput, c)}>{r.requires_choice || r.stats.failed || r.stats.marker_values || r.kind !== "convert_numeric" ? "Edit & apply" : "Apply"}</Button>}
                          <Button size="sm" variant="ghost" disabled={busy} onClick={() => decide.mutate({ column: c.name, decision: "ignore" })}>Ignore</Button>
                          <Button size="sm" variant="ghost" disabled={busy} onClick={() => decide.mutate({ column: c.name, decision: "keep_original" })}>Keep original</Button>
                        </>}
                        {(c.status === "ignored" || c.status === "kept_original") && <Button size="sm" variant="secondary" disabled={busy} onClick={() => decide.mutate({ column: c.name, decision: "clear" })}>Reconsider</Button>}
                      </div>
                    </td>
                  </tr>
                  {open_ && <tr className="border-t border-border"><td colSpan={8} className="p-0"><Details c={c} /></td></tr>}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
