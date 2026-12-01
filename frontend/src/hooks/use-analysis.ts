"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { analyses, datasets } from "@/lib/api";
import { qk } from "@/lib/queries/keys";
import type { AnalysisCreate } from "@/types/api";

export const useUploadDataset = () =>
  useMutation({ mutationFn: (file: File) => datasets.upload(file) });

export const useDatasetProfile = (datasetId: string | undefined) =>
  useQuery({ queryKey: qk.profile(datasetId ?? ""), queryFn: () => datasets.profile(datasetId!), enabled: !!datasetId });

export function useCreateAnalysis() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Pick<AnalysisCreate, "dataset_id" | "question">) => analyses.create(body),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.history() }),
  });
}

export const useAnalysis = (id: string) =>
  useQuery({ queryKey: qk.analysis(id), queryFn: () => analyses.get(id) });

const PAGE = 50;
export const useAnalysisHistory = () =>
  useInfiniteQuery({
    queryKey: qk.history(),
    initialPageParam: 0,
    queryFn: ({ pageParam }) => analyses.list({ limit: PAGE, offset: pageParam }),
    getNextPageParam: (last) => (last.offset + last.items.length < last.total ? last.offset + PAGE : undefined),
  });
