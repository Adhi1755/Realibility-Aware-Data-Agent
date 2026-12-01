"use client";

import { useQuery } from "@tanstack/react-query";
import { provenance, reports, runs, workflow } from "@/lib/api";
import { qk } from "@/lib/queries/keys";

/** Reports are immutable snapshots per job; refetch only when invalidated (e.g. after a rerun). */
const STATIC = { staleTime: 60_000, refetchOnWindowFocus: false } as const;

export const useAnalysisReport = (id: string, enabled = true) =>
  useQuery({ queryKey: qk.report(id), queryFn: () => reports.get(id), enabled, ...STATIC });

export const useSensitivity = (id: string, enabled = true) =>
  useQuery({ queryKey: qk.sensitivity(id), queryFn: () => reports.sensitivity(id), enabled, ...STATIC });

export const useSpecificationCurve = (id: string, enabled = true) =>
  useQuery({ queryKey: qk.curve(id), queryFn: () => reports.specificationCurve(id), enabled, ...STATIC });

export const useProvenance = (id: string) =>
  useQuery({ queryKey: qk.provenance(id), queryFn: () => provenance.get(id), ...STATIC });

export const useJobs = (id: string) =>
  useQuery({ queryKey: qk.jobs(id), queryFn: () => workflow.jobs(id, { limit: 50 }), staleTime: 10_000 });

export const useRuns = (id: string, enabled = true) =>
  useQuery({ queryKey: qk.runs(id), queryFn: () => runs.list(id, { limit: 200 }), enabled, ...STATIC });

export const useAudits = (id: string, enabled = true) =>
  useQuery({ queryKey: qk.audits(id), queryFn: () => runs.audits(id, { limit: 200 }), enabled, ...STATIC });

export const useRun = (runId: string | null) =>
  useQuery({ queryKey: qk.run(runId ?? ""), queryFn: () => runs.get(runId!), enabled: !!runId, ...STATIC });

export const useRunAudit = (runId: string | null) =>
  useQuery({ queryKey: qk.runAudit(runId ?? ""), queryFn: () => runs.audit(runId!), enabled: !!runId, ...STATIC });
