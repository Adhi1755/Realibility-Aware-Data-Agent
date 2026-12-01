import type { AskResponse, ExecutionRead, ProvenanceGraph, QueryRerunResponse } from "@/types/api";
import { apiFetch } from "./client";

export const queries = {
  /** Interpret → compute → independently verify → record. `route` says whether the verified engine answered. */
  ask: (datasetId: string, question: string) =>
    apiFetch<AskResponse>(`/datasets/${datasetId}/ask`, { method: "POST", body: { question } }),
  get: (id: string) => apiFetch<ExecutionRead>(`/queries/${id}`),
  graph: (id: string) => apiFetch<ProvenanceGraph>(`/queries/${id}/graph`),
  rerun: (id: string, againstDatasetId?: string) =>
    apiFetch<QueryRerunResponse>(`/queries/${id}/rerun`, { method: "POST", body: againstDatasetId ? { against_dataset_id: againstDatasetId } : {} }),
};
