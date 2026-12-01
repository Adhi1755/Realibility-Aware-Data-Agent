"use client";

import { useQuery } from "@tanstack/react-query";
import { FileSpreadsheet, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Section } from "@/components/ui/section";
import { Skeleton } from "@/components/ui/skeleton";
import { Meter } from "@/components/ui/stat";
import { ErrorState } from "@/components/ui/state";
import { Tabs } from "@/components/ui/tabs";
import { useDatasetProfile } from "@/hooks/use-analysis";
import { datasets } from "@/lib/api";
import { qk } from "@/lib/queries/keys";
import { fmtBytes, fmtNumber, fmtPercent, fmtScore } from "@/lib/utils/format";
import type { DatasetProfile, DatasetRead } from "@/types/api";

const PREVIEW_ROWS = 100;

function PreviewTable({ datasetId }: { datasetId: string }) {
  const q = useQuery({ queryKey: qk.preview(datasetId), queryFn: () => datasets.preview(datasetId, PREVIEW_ROWS), staleTime: Infinity });
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  return (
    <div>
      <p className="mb-3 text-xs text-faint">Showing {p.shown_rows.toLocaleString()} of {p.total_rows.toLocaleString()} rows, read from the stored file.</p>
      <div className="max-h-[calc(100dvh-16rem)] overflow-auto rounded-xl border border-border">
        <table className="w-full min-w-max border-collapse text-left text-xs">
          <caption className="sr-only">First rows of the dataset</caption>
          <thead className="sticky top-0 z-10 bg-surface-2">
            <tr><th scope="col" className="w-10 border-b border-border px-3 py-2 text-right font-normal text-faint">#</th>
              {p.columns.map((c) => <th key={c} scope="col" className="border-b border-border px-3 py-2 font-mono font-medium text-muted">{c}</th>)}</tr>
          </thead>
          <tbody>
            {p.rows.map((r, i) => (
              <tr key={i} className="border-b border-border/60 last:border-0 odd:bg-surface-2/30">
                <th scope="row" className="tabular px-3 py-1.5 text-right font-normal text-faint">{i + 1}</th>
                {r.map((v, j) => <td key={j} className="tabular max-w-56 truncate px-3 py-1.5 text-fg">{v ?? <span className="text-faint">—</span>}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const TYPE_TONE = { numeric: "accent", categorical: "neutral", datetime: "warn", boolean: "ok" } as const;

function ColumnsTable({ profile }: { profile: DatasetProfile }) {
  return (
    <div className="overflow-auto rounded-xl border border-border">
      <table className="w-full min-w-max text-left text-xs">
        <thead className="bg-surface-2 text-faint"><tr>{["Column", "Type", "Missing", "Unique", "Min", "Median", "Max"].map((h) => <th key={h} scope="col" className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>
          {profile.columns.map((c) => (
            <tr key={c.name} className="border-t border-border">
              <td className="px-3 py-2 font-mono text-fg">{c.name}</td>
              <td className="px-3 py-2"><Badge tone={TYPE_TONE[c.inferred_type as keyof typeof TYPE_TONE] ?? "neutral"}>{c.inferred_type}</Badge></td>
              <td className="tabular px-3 py-2">{fmtPercent(c.missing_pct)}</td>
              <td className="tabular px-3 py-2">{c.unique_count}</td>
              <td className="tabular px-3 py-2 text-fg">{c.numeric ? fmtNumber(c.numeric.min, 4) : "—"}</td>
              <td className="tabular px-3 py-2 text-fg">{c.numeric ? fmtNumber(c.numeric.median, 4) : "—"}</td>
              <td className="tabular px-3 py-2 text-fg">{c.numeric ? fmtNumber(c.numeric.max, 4) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const PARTS: [string, string][] = [["completeness", "Completeness"], ["uniqueness", "Uniqueness (no duplicate rows)"], ["outlier_free", "Outlier-free values"], ["column_validity", "Non-constant columns"]];

function Quality({ dataset, profile }: { dataset: DatasetRead; profile: DatasetProfile }) {
  const q = dataset.quality_score;
  const b = profile.quality_breakdown as unknown as Record<string, number> & { weights: Record<string, number> };
  return (
    <div>
      <Section title="Data quality score">
        <div className="flex items-baseline gap-2"><span className="tabular text-4xl font-semibold tracking-tight text-fg">{fmtScore(q)}</span><span className="text-sm text-faint">/ 100</span></div>
        <Meter value={q ?? 0} tone={q == null ? "accent" : q >= 80 ? "ok" : q >= 60 ? "warn" : "fail"} label="Data quality score" className="mt-3 h-2" />
        <p className="mt-2 text-xs text-faint">A weighted sum of the four measures below. A high score does not mean the data suits every analysis.</p>
      </Section>
      <Section title="How it is calculated">
        <ul className="divide-y divide-border rounded-xl border border-border">
          {PARTS.map(([k, label]) => (
            <li key={k} className="flex items-center justify-between gap-4 px-4 py-2.5 text-[13px]">
              <span className="text-fg">{label}</span>
              <span className="tabular text-muted">{fmtPercent((b[k] ?? 0) * 100)} × weight {b.weights?.[k] ?? "—"}</span>
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Counts">
        <p className="text-[13px]">{profile.missing_cell_count.toLocaleString()} missing cells ({fmtPercent(profile.missing_cell_pct)}) · {profile.duplicate_row_count.toLocaleString()} duplicate rows ({fmtPercent(profile.duplicate_row_pct)})</p>
      </Section>
    </div>
  );
}

/** Claude-style side panel for the attached dataset: preview, column profile and quality. */
export function DatasetPanel({ datasetId, onClose }: { datasetId: string; onClose: () => void }) {
  const profile = useDatasetProfile(datasetId);
  const dataset = useQuery({ queryKey: ["dataset", datasetId], queryFn: () => datasets.get(datasetId) });
  const ready = profile.data && dataset.data;

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <header className="flex items-center gap-3 border-b border-border px-5 py-4">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent"><FileSpreadsheet className="size-5" aria-hidden /></span>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-sm font-semibold text-fg">{dataset.data?.original_filename ?? "Dataset"}</h2>
          {dataset.data && <p className="tabular text-xs text-muted">{dataset.data.row_count.toLocaleString()} rows · {dataset.data.column_count} columns · {fmtBytes(dataset.data.file_size_bytes)}</p>}
        </div>
        <button type="button" onClick={onClose} aria-label="Close dataset preview" className="rounded-lg p-2 text-muted hover:bg-hover hover:text-fg"><X className="size-4" aria-hidden /></button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {profile.isError || dataset.isError ? <ErrorState error={profile.error ?? dataset.error} onRetry={() => { profile.refetch(); dataset.refetch(); }} />
          : !ready ? <Skeleton className="h-72 w-full" />
          : <Tabs label="Dataset details" items={[
              { id: "preview", label: "Preview", content: <PreviewTable datasetId={datasetId} /> },
              { id: "columns", label: "Columns", badge: <Badge>{profile.data.columns.length}</Badge>, content: <ColumnsTable profile={profile.data} /> },
              { id: "quality", label: "Quality", content: <Quality dataset={dataset.data} profile={profile.data} /> },
            ]} />}
      </div>
    </div>
  );
}
