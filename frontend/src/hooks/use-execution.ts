"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { queries } from "@/lib/api";
import { qk } from "@/lib/queries/keys";

export const useExecution = (id: string) => useQuery({ queryKey: qk.execution(id), queryFn: () => queries.get(id), staleTime: Infinity });
export const useExecutionGraph = (id: string, enabled: boolean) =>
  useQuery({ queryKey: qk.executionGraph(id), queryFn: () => queries.graph(id), enabled, staleTime: Infinity });

export function useRerunExecution(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (againstDatasetId?: string) => queries.rerun(id, againstDatasetId),
    onSuccess: (out) => { if (out.execution) qc.setQueryData(qk.execution(out.execution.id), out.execution); },
  });
}
