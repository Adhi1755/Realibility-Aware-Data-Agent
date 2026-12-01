"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Modal } from "@/components/ui/modal";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/state";
import { Tabs } from "@/components/ui/tabs";
import { useReadiness } from "@/hooks/use-readiness";
import type { ColumnReadiness, Recommendation, TaskSpec, TransformSpecInput } from "@/types/api";
import { ColumnsTab } from "./columns-tab";
import { DataTab } from "./data-tab";
import { HistoryTab } from "./history-tab";
import { STATE_LABEL } from "./labels";
import { IssuesTab } from "./issues-tab";
import { OverviewTab } from "./overview-tab";
import { TransformDialog } from "./transform-dialog";

/** The integrated data-readiness view: overview → columns → data → issues → history, with previewed, approved changes. */
export function ReadinessWorkspace({ datasetId, open, onClose, onContinue }: { datasetId: string; open: boolean; onClose: () => void; onContinue?: () => void }) {
  const [task, setTask] = useState<TaskSpec | null>(null);
  const [dialog, setDialog] = useState<{ spec: TransformSpecInput; rec?: Recommendation | null } | null>(null);
  const [tab, setTab] = useState("overview");
  const q = useReadiness(open ? datasetId : undefined, task);
  const r = q.data;
  const st = r ? STATE_LABEL[r.readiness.status] : null;
  const version = r?.working_fingerprint ?? "original";
  const openTransform = (spec: TransformSpecInput, c?: ColumnReadiness) => setDialog({ spec, rec: c?.recommendation ?? null });

  return (
    <>
      <Modal open={open} onClose={onClose} size="xl" title="Data readiness" className="h-[92dvh]"
        subtitle={<span className="flex flex-wrap items-center gap-2">{r?.overview.filename}{st && <Badge tone={st.tone}>{st.label}</Badge>}{r && r.overview.transformations_applied > 0 && <span>· working copy with {r.overview.transformations_applied} correction(s)</span>}</span>}>
        {q.isPending ? <Skeleton className="h-96 w-full" /> : q.isError || !r ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <Tabs key={tab} label="Data readiness sections" defaultId={tab} items={[
            { id: "overview", label: "Overview", content: <OverviewTab datasetId={datasetId} report={r} task={task} setTask={setTask} onGoColumns={() => setTab("columns")} onContinue={() => { onClose(); onContinue?.(); }} /> },
            { id: "columns", label: "Columns", badge: <Badge tone={r.overview.columns_with_type_mismatch ? "warn" : "neutral"}>{r.overview.columns}</Badge>, content: <ColumnsTab datasetId={datasetId} columns={r.columns} onOpenTransform={(spec, c) => openTransform(spec, c)} /> },
            { id: "data", label: "Data", content: <DataTab datasetId={datasetId} version={version} /> },
            { id: "issues", label: "Issues", badge: <Badge tone={r.overview.issue_count ? "warn" : "neutral"}>{r.overview.issue_count}</Badge>, content: <IssuesTab datasetId={datasetId} report={r} version={version} onOpenTransform={(spec, c) => openTransform(spec, c)} /> },
            { id: "history", label: "History", badge: <Badge>{r.history.filter((h) => h.status === "applied").length}</Badge>, content: <HistoryTab datasetId={datasetId} history={r.history} fingerprint={r.working_fingerprint} /> },
          ]} />
        )}
      </Modal>
      <TransformDialog datasetId={datasetId} initial={dialog?.spec ?? null} rec={dialog?.rec} onClose={() => setDialog(null)} />
    </>
  );
}
