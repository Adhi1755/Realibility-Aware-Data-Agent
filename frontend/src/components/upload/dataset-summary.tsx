import { FileSpreadsheet } from "lucide-react";
import { Card, Eyebrow } from "@/components/ui/card";
import { Meter } from "@/components/ui/stat";
import type { DatasetRead } from "@/types/api";
import { fmtBytes, fmtScore } from "@/lib/utils/format";

export function DatasetSummary({ dataset }: { dataset: DatasetRead }) {
  const q = dataset.quality_score;
  return (
    <Card className="p-6">
      <div className="flex items-start gap-4">
        <span className="grid size-11 shrink-0 place-items-center rounded-xl border border-border-strong bg-surface-2"><FileSpreadsheet className="size-5 text-accent" aria-hidden /></span>
        <div className="min-w-0">
          <h2 className="truncate text-lg font-normal">{dataset.original_filename}</h2>
          <p className="mt-1 text-sm text-muted tabular">
            {dataset.row_count.toLocaleString()} rows · {dataset.column_count} columns · {fmtBytes(dataset.file_size_bytes)}
          </p>
        </div>
      </div>
      <div className="mt-6">
        <Eyebrow>Data quality</Eyebrow>
        <div className="mt-2 flex items-baseline gap-2"><span className="tabular text-4xl font-semibold tracking-tight">{fmtScore(q)}</span><span className="text-sm text-faint">/ 100</span></div>
        <Meter value={q ?? 0} tone={q == null ? "accent" : q >= 80 ? "ok" : q >= 60 ? "warn" : "fail"} label="Data quality score" className="mt-3 h-2" />
        <p className="mt-2 text-xs text-faint">Computed by the RADA backend from completeness, uniqueness, outliers and constant columns.</p>
      </div>
    </Card>
  );
}
