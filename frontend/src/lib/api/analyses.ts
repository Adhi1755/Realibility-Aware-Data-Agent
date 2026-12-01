import type { AnalysisCreate, AnalysisRead, AnalysisSummaryList } from "@/types/api";
import { apiFetch } from "./client";

export const analyses = {
  /** `plan_now: false` so the whole workflow (including planning) is driven by POST /analyses/{id}/run. */
  create: (body: Pick<AnalysisCreate, "dataset_id" | "question">) =>
    apiFetch<AnalysisRead>("/analyses", { method: "POST", body: { ...body, plan_now: false } }),
  get: (id: string) => apiFetch<AnalysisRead>(`/analyses/${id}`),
  list: (params: { limit?: number; offset?: number; status?: string; dataset_id?: string } = {}) =>
    apiFetch<AnalysisSummaryList>("/analyses", { query: params }),
};
