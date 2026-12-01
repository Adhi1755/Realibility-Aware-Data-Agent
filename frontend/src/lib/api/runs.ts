import type { AnalysisRun, AnalysisRunList, AuditResult, AuditResultList, RunStatus } from "@/types/api";
import { apiFetch } from "./client";

export const runs = {
  list: (analysisId: string, params: { status?: RunStatus; limit?: number; offset?: number } = {}) =>
    apiFetch<AnalysisRunList>(`/analyses/${analysisId}/runs`, { query: params }),
  get: (runId: string) => apiFetch<AnalysisRun>(`/runs/${runId}`),
  audit: (runId: string) => apiFetch<AuditResult>(`/runs/${runId}/audit`),
  audits: (analysisId: string, params: { verdict?: string; limit?: number; offset?: number } = {}) =>
    apiFetch<AuditResultList>(`/analyses/${analysisId}/audits`, { query: params }),
};
