import type { ApplyResult, BulkApplyResult, InspectRows, ReadinessReport, RowsPage, TaskSpec, TransformPreview, TransformSpecInput } from "@/types/api";
import { apiFetch } from "./client";

const base = (id: string) => `/datasets/${id}/readiness`;
const taskQuery = (t?: TaskSpec | null) => (t ? { task_type: t.type, target: t.target ?? undefined, predictors: t.predictors ?? [], time_column: t.time_column ?? undefined } : {});

export const readiness = {
  get: (id: string, task?: TaskSpec | null) => apiFetch<ReadinessReport>(base(id), { query: taskQuery(task) }),
  rerun: (id: string, task?: TaskSpec | null) => apiFetch<ReadinessReport>(`${base(id)}/rerun`, { method: "POST", query: taskQuery(task) }),
  rows: (id: string, view: "working" | "original", page: number, pageSize = 25) => apiFetch<RowsPage>(`${base(id)}/rows`, { query: { view, page, page_size: pageSize } }),
  inspect: (id: string, q: { kind: "duplicates" | "outliers"; column?: string; method?: "iqr" | "zscore" }) => apiFetch<InspectRows>(`${base(id)}/inspect`, { query: q }),
  preview: (id: string, spec: TransformSpecInput) => apiFetch<TransformPreview>(`${base(id)}/transformations/preview`, { method: "POST", body: { spec } }),
  apply: (id: string, spec: TransformSpecInput) => apiFetch<ApplyResult>(`${base(id)}/transformations`, { method: "POST", body: { spec, source: "manual" } }),
  applySafe: (id: string) => apiFetch<BulkApplyResult>(`${base(id)}/transformations/apply-safe`, { method: "POST" }),
  undo: (id: string) => apiFetch<ReadinessReport>(`${base(id)}/transformations/undo`, { method: "POST" }),
  reset: (id: string) => apiFetch<ReadinessReport>(`${base(id)}/reset`, { method: "POST" }),
  decide: (id: string, column: string, decision: "ignore" | "keep_original" | "clear") => apiFetch<ReadinessReport>(`${base(id)}/decisions`, { method: "POST", body: { column, decision } }),
};
