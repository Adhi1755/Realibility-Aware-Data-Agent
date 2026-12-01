"use client";

import { ArrowUp, FileSpreadsheet, Plus, SlidersHorizontal } from "lucide-react";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { CheckGroup } from "@/components/upload/question-form";
import { MAX_SPECS_LIMIT, MIN_SPECS, OUTLIER_OPTIONS, SE_OPTIONS } from "@/lib/schemas/question";
import type { AnalysisOptions } from "@/lib/mutations/start-analysis";
import { cn } from "@/lib/utils/cn";

export type UploadStatus = { kind: "uploading" | "processing" | "error"; name?: string; message?: string };
export type ComposerHandle = { openFilePicker: () => void; focus: () => void };

type Props = {
  hasDataset: boolean; busy: boolean; status: UploadStatus | null; options: AnalysisOptions; onOptions: (o: AnalysisOptions) => void;
  onSend: (text: string) => Promise<boolean> | boolean; onPickFile: (f: File) => void; numericColumns: string[];
  dataset?: { name: string; rows: number; columns: number }; onPreview?: () => void; previewOpen?: boolean;
};

/** Claude-style input: attachments sit on top inside the box, tools bottom-left, send bottom-right. */
export const Composer = forwardRef<ComposerHandle, Props>(function Composer(
  { hasDataset, busy, status, options, onOptions, onSend, onPickFile, numericColumns, dataset, onPreview, previewOpen }, ref,
) {
  const [text, setText] = useState("");
  const [showOptions, setShowOptions] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const uploading = status?.kind === "uploading" || status?.kind === "processing";
  useImperativeHandle(ref, () => ({ openFilePicker: () => file.current?.click(), focus: () => area.current?.focus() }), []);

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    const fit = () => { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 220)}px`; };
    fit();
    const ro = new ResizeObserver(fit); // width changes (layout settling, panels opening) re-wrap the text
    ro.observe(el);
    return () => ro.disconnect();
  }, [text]);

  const send = async () => {
    if (!hasDataset || busy || !text.trim()) return;
    setError(null);
    if (await onSend(text)) setText("");
    else setError("Ask a question of at least 5 characters.");
  };

  return (
    <div className="mx-auto w-full max-w-3xl px-4">
      {showOptions && hasDataset && (
        <div id="analysis-options" className="mb-2 space-y-4 rounded-2xl border border-border bg-surface p-4 shadow-soft">
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="maxRuns" className="text-sm font-medium">Maximum specifications</label>
            <input id="maxRuns" type="number" min={MIN_SPECS} max={MAX_SPECS_LIMIT} value={options.maxRuns}
              onChange={(e) => onOptions({ ...options, maxRuns: Number(e.target.value) })}
              className="tabular h-9 w-24 rounded-lg border border-border-strong bg-bg px-3 text-sm outline-none focus:border-accent" />
            <span className="text-xs text-faint">{MIN_SPECS}–{MAX_SPECS_LIMIT} · used by the full reliability analysis</span>
          </div>
          <CheckGroup legend="Outlier handling" options={OUTLIER_OPTIONS} value={options.outlierStrategies} onChange={(v) => v.length && onOptions({ ...options, outlierStrategies: v })} />
          <CheckGroup legend="Standard errors" options={SE_OPTIONS} value={options.standardErrors} onChange={(v) => v.length && onOptions({ ...options, standardErrors: v })} />
          {numericColumns.length > 0 && <CheckGroup legend="Candidate covariates to test (optional)" options={numericColumns.map((n) => ({ value: n, label: n }))} value={options.candidateCovariates} onChange={(v) => onOptions({ ...options, candidateCovariates: v })} />}
        </div>
      )}

      <div className={cn("rounded-[26px] border bg-surface shadow-soft", error ? "border-fail/50" : "border-border-strong")}>
        {(status || dataset) && (
          <div className="flex flex-wrap gap-2 px-4 pt-3.5">
            {dataset && onPreview && (
              <button type="button" onClick={onPreview} aria-pressed={previewOpen} title="Preview dataset"
                className="flex max-w-full items-center gap-2.5 rounded-xl border border-border bg-surface-2/60 px-3 py-2 text-left text-sm transition-colors hover:border-accent">
                <FileSpreadsheet className="size-4 shrink-0 text-accent" aria-hidden />
                <span className="truncate font-medium text-fg">{dataset.name}</span>
                <span className="tabular shrink-0 text-xs text-faint">{dataset.rows.toLocaleString()} × {dataset.columns}</span>
              </button>
            )}
            {status && (
              <div role={status.kind === "error" ? "alert" : "status"} className={cn("inline-flex max-w-full items-center gap-2.5 rounded-xl border px-3 py-2 text-sm", status.kind === "error" ? "border-fail/35 text-fail" : "border-border bg-surface-2/60 text-muted")}>
                {uploading ? <span className="size-4 animate-spin rounded-full border-2 border-accent border-t-transparent" aria-hidden /> : <FileSpreadsheet className="size-4 shrink-0" aria-hidden />}
                <span className="truncate">{status.kind === "uploading" ? `Uploading ${status.name ?? "file"}…` : status.kind === "processing" ? `Profiling ${status.name ?? "dataset"}…` : status.message}</span>
              </div>
            )}
          </div>
        )}
        <textarea
          ref={area} rows={1} value={text} disabled={!hasDataset} onChange={(e) => setText(e.target.value)} maxLength={2000}
          aria-label="Ask a question about your data"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }}
          placeholder={hasDataset ? "Ask a question about your data…" : "Attach a CSV or XLSX file to begin"}
          className="block max-h-56 w-full resize-none bg-transparent px-5 pb-1 pt-4 text-[15.5px] outline-none placeholder:text-faint disabled:cursor-not-allowed"
        />
        <div className="flex items-center justify-between px-3 pb-3">
          <div className="flex items-center gap-1.5">
            <button type="button" onClick={() => file.current?.click()} disabled={uploading || hasDataset} aria-label="Add a CSV or XLSX file" title={hasDataset ? "One dataset per chat — start a new chat for another file" : "Add a CSV or XLSX file"}
              className="grid size-9 place-items-center rounded-lg border border-border-strong text-muted transition-colors hover:bg-hover hover:text-fg disabled:opacity-40">
              <Plus className="size-[18px]" aria-hidden />
            </button>
            <input ref={file} type="file" accept=".csv,.xlsx" className="sr-only" tabIndex={-1} aria-label="Choose a CSV or XLSX file"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) onPickFile(f); e.target.value = ""; }} />
            {hasDataset && (
              <button type="button" onClick={() => setShowOptions((o) => !o)} aria-expanded={showOptions} aria-controls="analysis-options" aria-label="Analysis options" title="Analysis options"
                className={cn("grid size-9 place-items-center rounded-lg text-muted transition-colors hover:bg-hover hover:text-fg", showOptions && "bg-accent-soft text-accent")}>
                <SlidersHorizontal className="size-4" aria-hidden />
              </button>
            )}
          </div>
          <button type="button" onClick={() => void send()} disabled={!hasDataset || busy || !text.trim()} aria-label="Send message"
            className="grid size-9 place-items-center rounded-full bg-action text-action-fg transition-[transform,opacity] hover:scale-105 disabled:opacity-35 disabled:hover:scale-100">
            <ArrowUp className="size-[18px]" aria-hidden />
          </button>
        </div>
      </div>
      {error && <p role="alert" className="mt-2 px-2 text-xs text-fail">{error}</p>}
    </div>
  );
});
