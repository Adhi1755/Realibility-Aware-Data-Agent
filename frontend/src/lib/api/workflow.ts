import { parseStatus } from "@/lib/schemas/contract";
import type { JobList, RerunRequest, RunWorkflowRequest, WorkflowStatus } from "@/types/api";
import { apiFetch } from "./client";

export const workflow = {
  run: async (id: string, body: RunWorkflowRequest = {}) =>
    parseStatus(await apiFetch<unknown>(`/analyses/${id}/run`, { method: "POST", body })),
  rerun: async (id: string, body: RerunRequest = {}) =>
    parseStatus(await apiFetch<unknown>(`/analyses/${id}/rerun`, { method: "POST", body })),
  cancel: async (id: string) => parseStatus(await apiFetch<unknown>(`/analyses/${id}/cancel`, { method: "POST" })),
  status: async (id: string, signal?: AbortSignal): Promise<WorkflowStatus> =>
    parseStatus(await apiFetch<unknown>(`/analyses/${id}/status`, { signal })),
  jobs: (id: string, params: { limit?: number; offset?: number } = {}) =>
    apiFetch<JobList>(`/analyses/${id}/jobs`, { query: params }),
};
