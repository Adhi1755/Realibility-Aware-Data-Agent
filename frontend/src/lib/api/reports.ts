import { parseReport } from "@/lib/schemas/contract";
import type { ReliabilityReport, SensitivityReport, SpecificationCurve } from "@/types/api";
import { apiFetch } from "./client";

export const reports = {
  get: async (id: string) => parseReport(await apiFetch<unknown>(`/analyses/${id}/report`)),
  reliability: (id: string) => apiFetch<ReliabilityReport>(`/analyses/${id}/reliability`),
  sensitivity: (id: string) => apiFetch<SensitivityReport>(`/analyses/${id}/sensitivity`),
  specificationCurve: (id: string) => apiFetch<SpecificationCurve>(`/analyses/${id}/specification-curve`),
};
