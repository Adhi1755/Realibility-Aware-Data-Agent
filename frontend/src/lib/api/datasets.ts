import type { DatasetPreview, DatasetProfile, DatasetRead } from "@/types/api";
import { apiFetch } from "./client";

export const datasets = {
  upload(file: File, signal?: AbortSignal) {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<DatasetRead>("/datasets/upload", { method: "POST", form, signal });
  },
  get: (id: string) => apiFetch<DatasetRead>(`/datasets/${id}`),
  preview: (id: string, rows = 50) => apiFetch<DatasetPreview>(`/datasets/${id}/preview`, { query: { rows } }),
  profile: (id: string) => apiFetch<DatasetProfile>(`/datasets/${id}/profile`),
};
