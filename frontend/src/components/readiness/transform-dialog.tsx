"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeError } from "@/components/ui/state";
import { useReadinessActions } from "@/hooks/use-readiness";
import { readiness } from "@/lib/api";
import type { Recommendation, TransformSpecInput } from "@/types/api";
import { DATE_FORMAT_LABEL, KIND_LABEL, SUPPORTED_DATE_FORMATS } from "./labels";

type Spec = TransformSpecInput;
const field = "h-9 rounded-lg border border-border-strong bg-surface px-3 text-sm outline-none focus:border-fg";
const STATUS_TEXT: Record<string, { label: string; cls: string }> = {
  valid_conversion: { label: "Valid conversion", cls: "text-ok" }, requires_handling: { label: "Requires handling", cls: "text-fail" }, becomes_missing: { label: "Becomes missing", cls: "text-warn" },
  changed: { label: "Changed", cls: "text-accent" }, removed: { label: "Removed", cls: "text-fail" }, unchanged: { label: "Unchanged", cls: "text-faint" },
};

function Editor({ spec, set, rec, failed }: { spec: Spec; set: (s: Spec) => void; rec?: Recommendation | null; failed: number }) {
  const k = spec.kind;
  const policy = (spec.failed_policy as string) ?? "abort";
  return (
    <div className="space-y-4">
      {k === "convert_datetime" && (
        <label className="block text-sm"><span className="mb-1 block font-medium text-fg">Date format{rec?.requires_choice && <span className="ml-2 text-warn">— the intended format cannot be inferred; please choose</span>}</span>
          <select className={field} value={spec.format as string} onChange={(e) => set({ ...spec, format: e.target.value })}>
            {((rec?.choices?.length ? [...rec.choices, ...SUPPORTED_DATE_FORMATS.filter((f) => !(rec.choices ?? []).includes(f))] : SUPPORTED_DATE_FORMATS)).map((f) => <option key={f} value={f}>{DATE_FORMAT_LABEL[f] ?? f}</option>)}
          </select></label>
      )}
      {k === "convert_boolean" && (
        <fieldset><legend className="mb-1 text-sm font-medium text-fg">Mapping</legend>
          <div className="flex flex-wrap gap-3">{Object.entries(spec.mapping as Record<string, boolean>).map(([token, v]) => (
            <label key={token} className="flex items-center gap-2 text-sm"><span className="rounded bg-surface-2 px-2 py-1 font-mono text-xs">{token}</span><ArrowRight className="size-3.5 text-faint" aria-hidden />
              <select className={field} value={String(v)} onChange={(e) => set({ ...spec, mapping: { ...(spec.mapping as object), [token]: e.target.value === "true" } })}><option value="true">true</option><option value="false">false</option></select></label>
          ))}</div></fieldset>
      )}
      {k === "set_missing_markers" && (
        <fieldset><legend className="mb-1 text-sm font-medium text-fg">Treat these exact strings as missing</legend>
          <div className="flex flex-wrap gap-3">{((rec?.params?.markers as string[]) ?? (spec.markers as string[])).map((m) => {
            const on = (spec.markers as string[]).includes(m);
            return <label key={m} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={on} onChange={() => set({ ...spec, markers: on ? (spec.markers as string[]).filter((x) => x !== m) : [...(spec.markers as string[]), m] })} /><span className="font-mono text-xs">{m}</span></label>;
          })}</div><p className="mt-1 text-xs text-muted">Strings like “unknown” can be genuine categories; only tick what you are sure means “no value”.</p></fieldset>
      )}
      {k === "normalize_categories" && (
        <fieldset><legend className="mb-1 text-sm font-medium text-fg">Rename labels (untick to leave one unchanged)</legend>
          <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">{Object.entries(spec.mapping as Record<string, string>).map(([from, to]) => (
            <div key={from} className="flex items-center gap-2 text-sm"><span className="w-40 shrink-0 truncate rounded bg-surface-2 px-2 py-1 font-mono text-xs" title={JSON.stringify(from)}>{JSON.stringify(from)}</span><ArrowRight className="size-3.5 text-faint" aria-hidden />
              <input className={`${field} flex-1`} value={to} onChange={(e) => set({ ...spec, mapping: { ...(spec.mapping as object), [from]: e.target.value } })} aria-label={`Canonical label for ${from}`} />
              <button type="button" className="text-xs text-muted hover:text-fail" onClick={() => { const m = { ...(spec.mapping as Record<string, string>) }; delete m[from]; set({ ...spec, mapping: m }); }}>Remove</button></div>
          ))}</div></fieldset>
      )}
      {k === "impute" && (
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm"><span className="mb-1 block font-medium text-fg">Method</span><select className={field} value={spec.method as string} onChange={(e) => set({ ...spec, method: e.target.value })}>
            <option value="mean">Mean (numbers)</option><option value="median">Median (numbers)</option><option value="mode">Most frequent value</option><option value="constant">Constant value</option></select></label>
          {spec.method === "constant" && <label className="text-sm"><span className="mb-1 block font-medium text-fg">Value</span><input className={field} value={String(spec.value ?? "")} onChange={(e) => set({ ...spec, value: e.target.value })} /></label>}
        </div>
      )}
      {k === "treat_outliers" && (
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm"><span className="mb-1 block font-medium text-fg">Method</span><select className={field} value={spec.method as string} onChange={(e) => set({ ...spec, method: e.target.value, threshold: undefined })}><option value="iqr">IQR (1.5 × IQR)</option><option value="zscore">Z-score (|z| &gt; 3)</option></select></label>
          <label className="text-sm"><span className="mb-1 block font-medium text-fg">Action</span><select className={field} value={spec.action as string} onChange={(e) => set({ ...spec, action: e.target.value })}><option value="clip">Clip to the bounds</option><option value="drop">Remove the rows</option></select></label>
        </div>
      )}
      {(k === "convert_numeric" || k === "convert_datetime" || k === "convert_boolean") && (
        <fieldset className="rounded-xl border border-border p-4"><legend className="px-1 text-sm font-medium text-fg">Values that cannot be converted{failed ? ` (${failed.toLocaleString()})` : ""}</legend>
          <label className="flex items-start gap-2 text-sm"><input type="radio" name="policy" className="mt-1" checked={policy === "abort"} onChange={() => set({ ...spec, failed_policy: "abort", approved_failed_as_missing: false })} /><span><b className="font-medium text-fg">Do not convert</b> while any value fails — keep the original type.</span></label>
          <label className="mt-2 flex items-start gap-2 text-sm"><input type="radio" name="policy" className="mt-1" checked={policy === "to_missing"} onChange={() => set({ ...spec, failed_policy: "to_missing" })} /><span><b className="font-medium text-fg">Convert and set failed values to missing</b> — the unconvertible values are lost from the working copy (the original file keeps them).</span></label>
          {policy === "to_missing" && <label className="ml-6 mt-2 flex items-start gap-2 rounded-lg bg-warn/[0.07] p-2.5 text-sm"><input type="checkbox" className="mt-1" checked={!!spec.approved_failed_as_missing} onChange={(e) => set({ ...spec, approved_failed_as_missing: e.target.checked })} /><span>I approve turning these values into missing values.</span></label>}
        </fieldset>
      )}
      {(k === "drop_duplicates" || k === "drop_rows_missing" || k === "drop_columns" || k === "treat_outliers") && (
        <label className="flex items-start gap-2 rounded-lg bg-warn/[0.07] p-3 text-sm"><input type="checkbox" className="mt-1" checked={!!spec.approved} onChange={(e) => set({ ...spec, approved: e.target.checked })} />
          <span>I understand this changes the working dataset and approve it. The original file is not modified and you can undo it.</span></label>
      )}
    </div>
  );
}

export function TransformDialog({ datasetId, initial, rec, onClose }: { datasetId: string; initial: Spec | null; rec?: Recommendation | null; onClose: () => void }) {
  const [spec, setSpec] = useState<Spec | null>(initial);
  const { apply } = useReadinessActions(datasetId);
  useEffect(() => setSpec(initial), [initial]);
  const key = spec ? JSON.stringify(spec) : "";
  const prev = useQuery({ queryKey: ["dataset", datasetId, "transform-preview", key], queryFn: () => readiness.preview(datasetId, spec!), enabled: !!spec, placeholderData: (p) => p, staleTime: 0 });
  const p = prev.data;
  const submit = () => spec && apply.mutate(spec, { onSuccess: onClose });

  return (
    <Modal open={!!spec} onClose={onClose} size="lg" title={spec ? (KIND_LABEL[spec.kind] ?? spec.kind) + (spec.column ? ` — ${String(spec.column)}` : "") : ""} subtitle="Preview first. Nothing changes until you apply."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={apply.isPending} disabled={!p?.can_apply || prev.isFetching}>Apply to working copy</Button></>}>
      {spec && (
        <div className="space-y-5">
          <Editor spec={spec} set={setSpec} rec={rec} failed={p?.failed ?? 0} />
          {prev.isError && <p role="alert" className="text-sm text-fail">{describeError(prev.error).body}</p>}
          {p && (
            <div className={prev.isFetching ? "opacity-60 transition-opacity" : "transition-opacity"}>
              <p className="text-sm font-medium text-fg">{p.summary}</p>
              <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5 text-xs">
                {[["Values affected", p.affected_values], ["Converted", p.converted], ["Failed", p.failed], ["New missing", p.new_missing], ["Rows", p.rows_before === p.rows_after ? p.rows_after : `${p.rows_before} → ${p.rows_after}`]].map(([l, v]) => (
                  <div key={String(l)} className="rounded-xl border border-border bg-surface-2/50 px-3 py-2"><dt className="text-faint">{l}</dt><dd className="tabular mt-0.5 text-base font-semibold text-fg">{typeof v === "number" ? v.toLocaleString() : v}</dd></div>))}
              </dl>
              {(p.previous_type || p.new_type) && <p className="mt-2 text-xs text-muted">Type: {p.previous_type ?? "—"} → <b className="text-fg">{p.new_type ?? "—"}</b></p>}
              {p.blocking.length > 0 && <ul role="alert" className="mt-3 space-y-1 rounded-xl border border-fail/30 bg-fail/[0.06] p-3 text-[13px] text-fail">{p.blocking.map((b) => <li key={b} className="flex gap-2"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />{b}</li>)}</ul>}
              {p.warnings.length > 0 && <ul className="mt-3 space-y-1 rounded-xl border border-warn/30 bg-warn/[0.05] p-3 text-[13px] text-muted">{p.warnings.map((w) => <li key={w} className="flex gap-2"><AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warn" aria-hidden />{w}</li>)}</ul>}
              {p.sample.length > 0 && (
                <div className="mt-4 overflow-x-auto rounded-xl border border-border"><table className="w-full text-left text-xs"><caption className="sr-only">Before and after sample</caption>
                  <thead className="bg-surface-2 text-faint"><tr><th className="px-3 py-2 font-medium">Row</th><th className="px-3 py-2 font-medium">Original value</th><th className="px-3 py-2 font-medium">Proposed value</th><th className="px-3 py-2 font-medium">Status</th></tr></thead>
                  <tbody>{p.sample.map((r) => { const s = STATUS_TEXT[r.status] ?? STATUS_TEXT["unchanged"]!; return (
                    <tr key={r.row} className="border-t border-border"><td className="tabular px-3 py-1.5 text-faint">{r.row}</td><td className="max-w-64 truncate px-3 py-1.5 font-mono text-fg">{r.original === null ? <span className="text-faint">null</span> : JSON.stringify(r.original)}</td>
                      <td className="max-w-64 truncate px-3 py-1.5 font-mono text-fg">{r.proposed === null ? <span className="text-faint">—</span> : r.proposed}</td><td className={`px-3 py-1.5 font-medium ${s.cls}`}>{s.label}</td></tr>); })}</tbody></table>
                  <p className="border-t border-border px-3 py-1.5 text-[11px] text-faint">Problem rows are shown first, then examples of valid ones.</p></div>)}
            </div>
          )}
          {rec && <div className="flex flex-wrap items-center gap-2 text-xs text-muted"><Badge tone={rec.confidence === "high" ? "ok" : rec.confidence === "medium" ? "warn" : "neutral"}>{rec.confidence} confidence</Badge>{rec.reasons[0]}</div>}
          {apply.isError && <p role="alert" className="text-sm text-fail">{describeError(apply.error).body}</p>}
        </div>
      )}
    </Modal>
  );
}
