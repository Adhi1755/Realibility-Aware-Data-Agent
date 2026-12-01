/**
 * Runtime guards at the API boundary. They check only the fields the UI relies on (everything else passes
 * through), so a backend change that would break rendering fails loudly with `contract_mismatch` instead of
 * rendering NaN/undefined. Types themselves come from the generated OpenAPI file.
 */
import { z } from "zod";
import { ApiError } from "@/lib/api/client";
import type { FinalReport, WorkflowStatus } from "@/types/api";

const finite = z.number().refine(Number.isFinite);

const reportShape = z
  .object({
    analysis_id: z.string(),
    question: z.string(),
    headline: z
      .object({
        reliability_score: finite,
        reliability_level: z.string(),
        total_runs: z.number().int(),
        valid_runs: z.number().int(),
        supporting_runs: z.number().int(),
        summary: z.string(),
      })
      .loose(),
    reliability: z
      .object({
        components: z.array(z.object({ name: z.string(), value: finite, weight: finite, points: finite }).loose()),
        config: z.object({ conclusion_agreement: finite }).loose(),
        conclusions: z.object({ positive: z.number(), negative: z.number(), insignificant: z.number() }).loose(),
      })
      .loose(),
    specification_curve: z.object({ points: z.array(z.object({ run_id: z.string(), effect: finite }).loose()) }).loose(),
    sensitivity: z.object({ dimensions: z.array(z.object({ dimension: z.string() }).loose()) }).loose(),
    audit: z.object({ verdicts: z.record(z.string(), z.number()) }).loose(),
    disclaimer: z.string(),
  })
  .loose();

const statusShape = z
  .object({
    analysis_id: z.string(),
    workflow_state: z.string(),
    overall_progress: finite,
    steps: z.array(z.object({ step: z.string(), status: z.string(), progress: finite }).loose()),
    counts: z.record(z.string(), z.number()),
    report_available: z.boolean(),
  })
  .loose();

function guard<T>(schema: z.ZodType, what: string, data: unknown): T {
  const parsed = schema.safeParse(data);
  if (!parsed.success) {
    const issue = parsed.error.issues[0];
    throw new ApiError(
      `Unexpected ${what} response from the server.`,
      200,
      "contract_mismatch",
      null,
      { path: issue?.path.join("."), message: issue?.message },
    );
  }
  return data as T;
}

export const parseReport = (data: unknown) => guard<FinalReport>(reportShape, "report", data);
export const parseStatus = (data: unknown) => guard<WorkflowStatus>(statusShape, "status", data);
