"use client";

import { FileSpreadsheet } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { STATE_LABEL } from "@/components/readiness/labels";
import { useReadiness } from "@/hooks/use-readiness";
import { ErrorState } from "@/components/ui/state";
import { useDatasetProfile } from "@/hooks/use-analysis";
import { datasets } from "@/lib/api";
import { suggestQuestions } from "@/lib/chat/suggestions";
import type { DatasetMessage as Msg } from "@/lib/chat/types";
import { fmtBytes, fmtScore } from "@/lib/utils/format";
import { AssistantRow, prose } from "./messages";

/** The upload appears as an attachment card (click to open the preview panel) followed by RADA's profile summary. */
export function DatasetMessage({ message, canAsk, onAsk, onPreview, onReview }: { message: Msg; canAsk: boolean; onAsk: (q: string) => void; onPreview: () => void; onReview: () => void }) {
  const profile = useDatasetProfile(message.datasetId);
  const ready = useReadiness(message.datasetId);
  const dataset = useQuery({ queryKey: ["dataset", message.datasetId], queryFn: () => datasets.get(message.datasetId) });
  if (profile.isPending || dataset.isPending) return <Skeleton className="h-28 w-full" />;
  if (profile.isError || dataset.isError) return <ErrorState error={profile.error ?? dataset.error} onRetry={() => { profile.refetch(); dataset.refetch(); }} />;
  const d = dataset.data;
  const suggestions = suggestQuestions(profile.data);

  return (
    <>
      <div className="msg-in flex justify-end">
        <button type="button" onClick={onPreview} aria-label={`Preview ${d.original_filename}`}
          className="lift flex max-w-full items-center gap-3 rounded-2xl border border-border bg-surface px-4 py-3 text-left shadow-sm">
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent"><FileSpreadsheet className="size-5" aria-hidden /></span>
          <span className="min-w-0">
            <span className="block truncate text-sm font-medium text-fg">{d.original_filename}</span>
            <span className="tabular block text-xs text-muted">{d.file_type.toUpperCase()} · {d.row_count.toLocaleString()} rows × {d.column_count} columns · {fmtBytes(d.file_size_bytes)}</span>
          </span>
        </button>
      </div>
      <AssistantRow getCopyText={() => `${d.original_filename}: ${d.row_count} rows, ${d.column_count} columns, data quality ${fmtScore(d.quality_score)}/100.`}>
        <p className={prose}>
          I&apos;ve profiled <span className="font-semibold">{d.original_filename}</span>: {d.row_count.toLocaleString()} rows and {d.column_count} columns, with a data-quality score of{" "}
          <span className="font-semibold">{fmtScore(d.quality_score)}/100</span>. Open the preview on the right for the rows, column profile and how the score is calculated — or ask a question.
        </p>
        {ready.data && (
          <div className="rounded-2xl border border-border bg-surface p-4 shadow-soft">
            <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium text-fg">Data readiness</span><Badge tone={STATE_LABEL[ready.data.readiness.status]?.tone}>{STATE_LABEL[ready.data.readiness.status]?.label}</Badge></div>
            <p className="mt-1.5 text-[13px] text-muted">{ready.data.readiness.headline} {ready.data.overview.columns_with_type_mismatch > 0 && `${ready.data.overview.columns_with_type_mismatch} column(s) may be stored as the wrong type. `}{ready.data.overview.duplicate_rows > 0 && `${ready.data.overview.duplicate_rows} duplicate row(s). `}{ready.data.overview.missing_cells > 0 && `${ready.data.overview.missing_cells.toLocaleString()} missing value(s).`}</p>
            <Button className="mt-3" size="sm" onClick={onReview}>Review data readiness</Button>
          </div>
        )}
        {suggestions.length > 0 && (
          <div>
            <p className="mb-2 text-sm text-muted">You could ask</p>
            <div className="flex flex-wrap gap-2">
              {suggestions.map((q) => (
                <button key={q} type="button" disabled={!canAsk} onClick={() => onAsk(q)}
                  className="rounded-full border border-border-strong bg-surface px-4 py-2 text-left text-sm text-fg transition-colors hover:border-accent hover:bg-accent-soft disabled:opacity-50">{q}</button>
              ))}
            </div>
          </div>
        )}
      </AssistantRow>
    </>
  );
}
