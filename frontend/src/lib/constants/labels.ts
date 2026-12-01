import type { WorkflowState } from "@/types/api";

export const WORKFLOW_STEPS: { id: WorkflowState; label: string; blurb: string }[] = [
  { id: "planning", label: "Planning", blurb: "Determining an analytical approach" },
  { id: "primary_analysis", label: "Primary analysis", blurb: "Calculating the initial estimate" },
  { id: "generating_specifications", label: "Generating specifications", blurb: "Building the analytical multiverse" },
  { id: "running_multiverse", label: "Running multiverse", blurb: "Executing every defensible specification" },
  { id: "auditing", label: "Auditing", blurb: "Independently checking each analysis" },
  { id: "calculating_reliability", label: "Calculating reliability", blurb: "Measuring whether the conclusion holds" },
];

export const ACTIVE_STATES: WorkflowState[] = [
  "planning", "primary_analysis", "generating_specifications", "running_multiverse", "auditing", "calculating_reliability",
];
export const TERMINAL_STATES: WorkflowState[] = ["completed", "failed", "cancelled"];

export const DIMENSION_LABEL: Record<string, string> = {
  covariates: "Covariates",
  outlier_strategy: "Outlier strategy",
  standard_error: "Standard errors",
  model: "Model",
};

export const LEVEL_LABEL: Record<string, string> = {
  none: "None",
  iqr_filter: "IQR filter",
  winsorize: "Winsorize",
  zscore_filter: "Z-score filter",
  classical: "Classical",
  HC0: "HC0", HC1: "HC1", HC2: "HC2", HC3: "HC3",
  simple_linear_regression: "Simple OLS",
  multiple_linear_regression: "Multiple OLS",
  pearson_correlation: "Pearson",
  spearman_correlation: "Spearman",
};

export const METHOD_LABEL: Record<string, string> = {
  simple_linear_regression: "Simple linear regression (OLS)",
  multiple_linear_regression: "Multiple linear regression (OLS)",
  pearson_correlation: "Pearson correlation",
  spearman_correlation: "Spearman correlation",
};

export const CONCLUSION_LABEL: Record<string, string> = {
  positive: "Positive",
  negative: "Negative",
  insignificant: "Insignificant",
};

export const VERDICT_LABEL: Record<string, string> = {
  PASS: "Pass",
  PASS_WITH_WARNING: "Pass with warning",
  FAIL: "Fail",
};

/** Friendly copy for backend error codes; unknown codes fall back to the backend message. */
export const ERROR_COPY: Record<string, string> = {
  invalid_analysis_plan: "The planner proposed an analysis that doesn't fit this dataset's columns or types.",
  data_not_ready: "The data is not ready for this analysis. Open Data readiness to see what needs attention and fix it.",
  transformation_blocked: "That change would lose data or needs your approval. Open the preview to see why.",
  invalid_transformation: "That correction does not fit this dataset.",
  dataset_too_large: "This dataset is too large for interactive data readiness.",
  llm_error: "The language-model service could not complete the request.",
  llm_not_configured: "The language-model service isn't configured on the server (missing API key).",
  insufficient_specifications: "Too few valid analytical specifications could be generated for this question.",
  analysis_execution_failed: "The data cannot support the requested analysis (for example, too few rows or no variation).",
  interrupted: "The server restarted before the workflow finished.",
  dataset_file_missing: "The stored dataset file is no longer available.",
  file_too_large: "The uploaded file exceeds the allowed size.",
  unsupported_file_type: "Only CSV and XLSX files are supported.",
  empty_dataset: "The file contains no usable rows.",
  invalid_file: "The file could not be read as a valid CSV or XLSX dataset.",
  network_error: "Cannot reach the RADA backend. Check that it is running and reachable.",
  contract_mismatch: "The server returned data in an unexpected shape.",
};
