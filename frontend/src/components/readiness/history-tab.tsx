"use client";

import { RotateCcw, Undo2 } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useReadinessActions } from "@/hooks/use-readiness";
import type { TransformationRead } from "@/types/api";
import { KIND_LABEL } from "./labels";

export function HistoryTab({ datasetId, history, fingerprint }: { datasetId: string; history: TransformationRead[]; fingerprint: string | null | undefined }) {
  const { undo, reset } = useReadinessActions(datasetId);
  const [confirm, setConfirm] = useState(false);
  const applied = history.filter((h) => h.status === "applied");
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" loading={undo.isPending} disabled={applied.length === 0} onClick={() => undo.mutate()} icon={<Undo2 className="size-3.5" aria-hidden />}>Undo last change</Button>
        {confirm ? (
          <span role="alert" className="flex flex-wrap items-center gap-2 rounded-xl border border-fail/30 bg-fail/[0.06] px-3 py-1.5 text-sm text-fail">Discard all {applied.length} change(s) and return to the original data?
            <Button size="sm" variant="danger" loading={reset.isPending} onClick={() => reset.mutate(undefined, { onSuccess: () => setConfirm(false) })}>Yes, reset</Button><Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button></span>
        ) : <Button size="sm" variant="secondary" disabled={applied.length === 0} onClick={() => setConfirm(true)} icon={<RotateCcw className="size-3.5" aria-hidden />}>Reset to original</Button>}
        <p className="ml-auto text-xs text-faint">Working-copy fingerprint: <span className="font-mono">{fingerprint ? `${fingerprint.slice(0, 12)}…` : "original data"}</span></p>
      </div>
      {history.length === 0 ? <p className="rounded-2xl border border-dashed border-border-strong px-6 py-12 text-center text-sm text-muted">No changes yet. Your working copy is identical to the uploaded file.</p> : (
        <ol className="space-y-2.5">
          {history.map((h) => {
            const r = h.report as Record<string, unknown>;
            return (
              <li key={h.id} className={`rounded-2xl border border-border p-4 text-[13px] ${h.status === "undone" ? "opacity-55" : ""}`}>
                <div className="flex flex-wrap items-center gap-2"><span className="tabular grid size-6 place-items-center rounded-full bg-surface-2 text-xs font-semibold">{h.sequence}</span><b className="font-medium text-fg">{KIND_LABEL[h.kind] ?? h.kind}</b>
                  <span className="font-mono text-xs text-muted">{h.columns.join(", ")}</span><Badge tone={h.status === "applied" ? "ok" : "neutral"}>{h.status === "applied" ? "applied" : "undone"}</Badge>{h.source === "bulk_safe" && <Badge tone="accent">safe bulk</Badge>}
                  <span className="ml-auto text-xs text-faint">{new Date(h.created_at).toLocaleString()}</span></div>
                <p className="mt-1.5 text-muted">{String(r["summary"] ?? "")}</p>
                <p className="tabular mt-1 text-xs text-faint">{String(r["previous_type"] ?? "—")} → {String(r["new_type"] ?? "—")} · {Number(r["affected_values"] ?? 0).toLocaleString()} affected · {Number(r["converted"] ?? 0).toLocaleString()} converted · {Number(r["failed"] ?? 0).toLocaleString()} failed · {Number(r["new_missing"] ?? 0).toLocaleString()} new missing · rows {String(r["rows_before"])} → {String(r["rows_after"])}</p>
                {Array.isArray(r["warnings"]) && (r["warnings"] as string[]).length > 0 && <ul className="mt-1.5 list-disc pl-5 text-xs text-warn">{(r["warnings"] as string[]).map((w) => <li key={w}>{w}</li>)}</ul>}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
