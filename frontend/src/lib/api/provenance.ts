import type { Provenance, ReadinessResponse } from "@/types/api";
import { apiFetch } from "./client";

export const provenance = {
  get: (id: string) => apiFetch<Provenance>(`/analyses/${id}/provenance`),
};

export const health = {
  ready: () => apiFetch<ReadinessResponse>("/health/ready", {}, "root"),
};
