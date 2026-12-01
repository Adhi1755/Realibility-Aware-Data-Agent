import type { QuestionForm } from "@/lib/schemas/question";
import type { RunWorkflowRequest } from "@/types/api";

/** Analysis settings (everything in the question form except the question itself). */
export type AnalysisOptions = Omit<QuestionForm, "question">;

export function toRunRequest(form: AnalysisOptions): RunWorkflowRequest {
  return {
    multiverse: {
      max_runs: form.maxRuns,
      outlier_strategies: form.outlierStrategies,
      standard_errors: form.standardErrors,
      candidate_covariates: form.candidateCovariates,
    },
  };
}
