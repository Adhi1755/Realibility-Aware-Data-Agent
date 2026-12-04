"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/state";
import { readiness } from "@/lib/api";
import { qk } from "@/lib/queries/keys";
import { cn } from "@/lib/utils/cn";

const PAGE = 25;
const FLAG: Record<string, { text: string; cls: string; title: string }> = {
  null: { text: "null", cls: "text-fail italic", title: "Null: no value in the file" }, empty: { text: "empty", cls: "text-warn italic", title: "Empty string" },
  whitespace: { text: "spaces", cls: "text-warn italic", title: "Whitespace only" }, marker: { text: "", cls: "bg-warn/15", title: "Looks like a missing-value marker (e.g. NA, unknown) — not assumed missing" },
};

export function DataTab({ datasetId, version }: { datasetId: string; version: string }) {
  const [view, setView] = useState<"working" | "original">("working");
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: [...qk.readinessRows(datasetId, view, page), version], queryFn: () => readiness.rows(datasetId, view, page, PAGE), placeholderData: (p) => p });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total_rows / PAGE)) : 1;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Which data" className="flex rounded-full bg-surface-2 p-1">{(["working", "original"] as const).map((v) => <button key={v} type="button" aria-pressed={view === v} onClick={() => { setView(v); setPage(1); }} className={cn("rounded-full px-4 py-1.5 text-sm font-medium transition-colors", view === v ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg")}>{v === "working" ? "Working data" : "Original text"}</button>)}</div>
        <p className="text-xs text-muted">{view === "working" ? "What the analysis will use, after your approved corrections." : "Every cell exactly as written in the file."}</p>
        <div className="ml-auto flex items-center gap-2 text-sm text-muted"><span className="tabular">Page {page} of {pages}</span>
          <Button size="sm" variant="secondary" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} icon={<ChevronLeft className="size-4" aria-hidden />} />
          <Button size="sm" variant="secondary" aria-label="Next page" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} icon={<ChevronRight className="size-4" aria-hidden />} /></div>
      </div>
      {q.isPending ? <Skeleton className="h-72 w-full" /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="max-h-[calc(92dvh-17rem)] overflow-auto rounded-2xl border border-border">
          <table className="w-full min-w-max border-collapse text-left text-xs">
            <caption className="sr-only">Dataset rows</caption>
            <thead className="sticky top-0 z-10 bg-surface-2"><tr><th scope="col" className="w-12 border-b border-border px-3 py-2 text-right font-normal text-faint">#</th>{q.data.columns.map((c) => <th key={c} scope="col" className="border-b border-border px-3 py-2 font-mono font-medium text-muted">{c}</th>)}</tr></thead>
            <tbody>{q.data.rows.map((r, i) => (
              <tr key={i} className="border-b border-border/60 odd:bg-surface-2/30">
                <th scope="row" className="tabular px-3 py-1.5 text-right font-normal text-faint">{(page - 1) * PAGE + i + 1}</th>
                {r.map((v, j) => { const f = FLAG[q.data.flags[i]?.[j] ?? ""]; return (
                  <td key={j} title={f?.title} className={cn("tabular max-w-56 truncate px-3 py-1.5 text-fg", f?.cls)}>{v === null || v === "" || (v ?? "").trim() === "" ? (f?.text || "—") : v}</td>); })}
              </tr>))}</tbody>
          </table>
        </div>
      )}
      <p className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[11px] text-faint"><span><span className="text-fail italic">null</span> no value</span><span><span className="text-warn italic">empty / spaces</span> blank text</span><span><span className="rounded bg-warn/15 px-1">marker</span> looks like NA / unknown (kept as written)</span></p>
    </div>
  );
}
