"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Section } from "@/components/ui/section";
import { readiness } from "@/lib/api";
import type { ColumnReadiness, ReadinessReport, TransformSpecInput } from "@/types/api";

const field = "h-9 rounded-lg border border-border-strong bg-surface px-3 text-sm outline-none focus:border-fg";

function Rows({ cols, rows, nums }: { cols: string[]; rows: (string | null)[][]; nums: number[] }) {
  return (
    <div className="mt-3 max-h-64 overflow-auto rounded-xl border border-border"><table className="w-full min-w-max text-left text-xs">
      <thead className="sticky top-0 bg-surface-2 text-faint"><tr><th className="px-3 py-2 font-normal">#</th>{cols.map((c) => <th key={c} className="px-3 py-2 font-mono font-medium">{c}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-border"><td className="tabular px-3 py-1.5 text-faint">{nums[i]}</td>{r.map((v, j) => <td key={j} className="max-w-48 truncate px-3 py-1.5 text-fg">{v ?? <span className="text-faint">—</span>}</td>)}</tr>)}</tbody></table></div>
  );
}

export function IssuesTab({ datasetId, report, version, onOpenTransform }: { datasetId: string; report: ReadinessReport; version: string; onOpenTransform: (spec: TransformSpecInput, c?: ColumnReadiness) => void }) {
  const o = report.overview;
  const numeric = report.columns.filter((c) => c.current_label.includes("number"));
  const [dupes, setDupes] = useState(false);
  const [outCol, setOutCol] = useState(numeric[0]?.name ?? "");
  const [method, setMethod] = useState<"iqr" | "zscore">("iqr");
  const [outGo, setOutGo] = useState(false);
  const d = useQuery({ queryKey: ["dataset", datasetId, "inspect-dupes", version], queryFn: () => readiness.inspect(datasetId, { kind: "duplicates" }), enabled: dupes });
  const out = useQuery({ queryKey: ["dataset", datasetId, "inspect-out", outCol, method, version], queryFn: () => readiness.inspect(datasetId, { kind: "outliers", column: outCol, method }), enabled: outGo && !!outCol });
  const withMissing = report.columns.filter((c) => c.missing_count > 0);
  const grouped = (["error", "warning", "info"] as const).map((sev) => [sev, report.issues.filter((i) => i.severity === sev)] as const).filter(([, l]) => l.length);

  return (
    <div>
      <Section title="All detected issues" hint="Confirmed errors are facts about the file. Possible issues are warnings that depend on what the data means.">
        {grouped.length === 0 ? <p className="text-sm text-muted">No issues detected.</p> : grouped.map(([sev, list]) => (
          <div key={sev} className="mb-4"><p className="mb-2 text-xs font-semibold capitalize text-faint">{sev === "error" ? "Errors" : sev === "warning" ? "Warnings" : "Notes"} ({list.length})</p>
            <ul className="divide-y divide-border rounded-2xl border border-border">{list.map((i, k) => (
              <li key={i.code + k} className="flex gap-3 px-4 py-3 text-[13px]"><Badge tone={sev === "error" ? "fail" : sev === "warning" ? "warn" : "neutral"}>{i.certainty}</Badge>
                <span className="text-muted">{i.column && <b className="mr-1.5 font-mono text-xs font-medium text-fg">{i.column}</b>}{i.message}{i.action && <span className="text-faint"> — {i.action}</span>}</span></li>))}</ul></div>))}
      </Section>

      <Section title="Duplicate rows" hint="Exact repeats of an earlier row. They may be legitimate (repeated events) or entry errors, so nothing is removed automatically.">
        <div className="flex flex-wrap items-center gap-2"><span className="text-sm text-fg">{o.duplicate_rows.toLocaleString()} duplicate row(s)</span>
          <Button size="sm" variant="secondary" disabled={!o.duplicate_rows} onClick={() => setDupes(true)}>Inspect rows</Button>
          <Button size="sm" disabled={!o.duplicate_rows} onClick={() => onOpenTransform({ kind: "drop_duplicates", approved: false })}>Remove duplicates…</Button></div>
        {dupes && d.data && <><p className="mt-2 text-xs text-muted">{d.data.detail} Showing {d.data.rows.length} of {d.data.total_flagged}.</p><Rows cols={d.data.columns} rows={d.data.rows} nums={d.data.row_numbers} /></>}
      </Section>

      <Section title="Outliers" hint="Unusual values flagged by a rule. An outlier can be a genuine observation; treat it only if you have a reason.">
        {numeric.length === 0 ? <p className="text-sm text-muted">No numeric columns.</p> : <>
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-sm"><span className="mb-1 block font-medium text-fg">Column</span><select className={field} value={outCol} onChange={(e) => { setOutCol(e.target.value); setOutGo(false); }}>{numeric.map((c) => <option key={c.name}>{c.name}</option>)}</select></label>
            <label className="text-sm"><span className="mb-1 block font-medium text-fg">Method</span><select className={field} value={method} onChange={(e) => { setMethod(e.target.value as "iqr" | "zscore"); setOutGo(false); }}><option value="iqr">IQR</option><option value="zscore">Z-score</option></select></label>
            <Button size="sm" variant="secondary" onClick={() => setOutGo(true)}>Inspect</Button>
            <Button size="sm" disabled={!outGo || !out.data?.total_flagged} onClick={() => onOpenTransform({ kind: "treat_outliers", column: outCol, method, action: "clip", approved: false })}>Treat outliers…</Button></div>
          {outGo && out.data && <><p className="mt-2 text-xs text-muted">{out.data.total_flagged} value(s) flagged. {out.data.detail}</p>{out.data.rows.length > 0 && <Rows cols={out.data.columns} rows={out.data.rows} nums={out.data.row_numbers} />}</>}</>}
      </Section>

      <Section title="Missing values" hint="Missing = null, empty, or spaces only. Choose what to do per column; nothing is imputed automatically.">
        {withMissing.length === 0 ? <p className="text-sm text-muted">No missing values.</p> : (
          <div className="overflow-x-auto rounded-2xl border border-border"><table className="w-full text-left text-[13px]"><thead className="bg-surface-2 text-xs text-faint"><tr>{["Column", "Missing", "Actions"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>{withMissing.map((c) => (
              <tr key={c.name} className="border-t border-border"><td className="px-3 py-2.5 font-mono text-xs text-fg">{c.name}</td><td className="tabular px-3 py-2.5">{c.missing_count.toLocaleString()} ({c.missing_pct}%)</td>
                <td className="px-3 py-2.5"><div className="flex flex-wrap gap-1.5">
                  <Button size="sm" variant="secondary" onClick={() => onOpenTransform({ kind: "impute", column: c.name, method: c.current_label.includes("number") ? "median" : "mode" }, c)}>Fill…</Button>
                  <Button size="sm" variant="secondary" onClick={() => onOpenTransform({ kind: "drop_rows_missing", columns: [c.name], approved: false }, c)}>Drop rows…</Button>
                  <Button size="sm" variant="ghost" onClick={() => onOpenTransform({ kind: "drop_columns", columns: [c.name], approved: false }, c)}>Drop column…</Button></div></td></tr>))}</tbody></table></div>)}
        <p className="mt-2 text-xs text-faint">“Keep missing values” needs no action — leave the column as it is.</p>
      </Section>
    </div>
  );
}
