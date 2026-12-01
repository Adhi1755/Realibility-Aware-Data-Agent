"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { readiness } from "@/lib/api";
import { qk } from "@/lib/queries/keys";
import type { ReadinessReport, TaskSpec, TransformSpecInput } from "@/types/api";

export const taskKey = (t?: TaskSpec | null) => (t ? JSON.stringify(t) : undefined);

export const useReadiness = (datasetId: string | undefined, task?: TaskSpec | null) =>
  useQuery({ queryKey: qk.readiness(datasetId ?? "", taskKey(task)), queryFn: () => readiness.get(datasetId!, task), enabled: !!datasetId, staleTime: 10_000 });

/** After any change the working dataset differs, so every dataset-derived view is refreshed. */
export function useReadinessActions(datasetId: string) {
  const qc = useQueryClient();
  const refresh = (report?: ReadinessReport) => {
    if (report) qc.setQueryData(qk.readiness(datasetId), report);
    qc.invalidateQueries({ queryKey: ["dataset", datasetId] });
  };
  return {
    apply: useMutation({ mutationFn: (spec: TransformSpecInput) => readiness.apply(datasetId, spec), onSuccess: (r) => refresh(r.report) }),
    applySafe: useMutation({ mutationFn: () => readiness.applySafe(datasetId), onSuccess: (r) => refresh(r.report) }),
    undo: useMutation({ mutationFn: () => readiness.undo(datasetId), onSuccess: refresh }),
    reset: useMutation({ mutationFn: () => readiness.reset(datasetId), onSuccess: refresh }),
    decide: useMutation({ mutationFn: (v: { column: string; decision: "ignore" | "keep_original" | "clear" }) => readiness.decide(datasetId, v.column, v.decision), onSuccess: refresh }),
    rerun: useMutation({ mutationFn: (task?: TaskSpec | null) => readiness.rerun(datasetId, task), onSuccess: refresh }),
  };
}
