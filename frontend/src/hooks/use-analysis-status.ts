"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { workflow } from "@/lib/api";
import { ACTIVE_STATES } from "@/lib/constants/labels";
import { qk } from "@/lib/queries/keys";
import type { RerunRequest, RunWorkflowRequest, WorkflowStatus } from "@/types/api";

export const POLL_MS = 1500;

export const isActive = (s?: Pick<WorkflowStatus, "workflow_state"> | null) =>
  !!s && ACTIVE_STATES.includes(s.workflow_state);

/** Polls only while the workflow is active; React Query stops the timer on unmount / terminal state. */
export function useAnalysisStatus(id: string) {
  const qc = useQueryClient();
  const seen = useRef<string | undefined>(undefined);
  const query = useQuery({
    queryKey: qk.status(id),
    queryFn: ({ signal }) => workflow.status(id, signal),
    refetchInterval: (q) => {
      const s = q.state.data;
      // a freshly created job is "created" for a moment before the orchestrator picks it up
      const queued = s?.workflow_state === "created" && !!s.job_id;
      return isActive(s) || queued ? POLL_MS : false;
    },
    refetchIntervalInBackground: false,
    staleTime: 0,
  });

  // When a workflow reaches a terminal state, everything derived from it is stale (report, jobs, runs, ...).
  const state = query.data?.workflow_state;
  useEffect(() => {
    const finished = state === "completed" || state === "failed" || state === "cancelled";
    if (finished && seen.current && seen.current !== state && isActiveState(seen.current)) {
      for (const key of [qk.report(id), qk.sensitivity(id), qk.curve(id), qk.provenance(id), qk.jobs(id), qk.runs(id), qk.audits(id), qk.analysis(id), qk.history()]) {
        qc.invalidateQueries({ queryKey: key });
      }
    }
    seen.current = state;
  }, [state, id, qc]);

  return query;
}

const isActiveState = (s: string) => (ACTIVE_STATES as string[]).includes(s) || s === "created";

function useInvalidateAnalysis(id: string) {
  const qc = useQueryClient();
  return (status?: WorkflowStatus) => {
    if (status) qc.setQueryData(qk.status(id), status);
    for (const key of [qk.report(id), qk.sensitivity(id), qk.curve(id), qk.provenance(id), qk.jobs(id), qk.runs(id), qk.audits(id), qk.analysis(id), qk.history()]) {
      qc.invalidateQueries({ queryKey: key });
    }
  };
}

export function useRunAnalysis(id: string) {
  const done = useInvalidateAnalysis(id);
  return useMutation({ mutationFn: (body?: RunWorkflowRequest) => workflow.run(id, body ?? {}), onSuccess: done });
}

export function useCancelAnalysis(id: string) {
  const done = useInvalidateAnalysis(id);
  return useMutation({ mutationFn: () => workflow.cancel(id), onSuccess: done });
}

export function useRerunAnalysis(id: string) {
  const done = useInvalidateAnalysis(id);
  return useMutation({ mutationFn: (body?: RerunRequest) => workflow.rerun(id, body ?? {}), onSuccess: done });
}
