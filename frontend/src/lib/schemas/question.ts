import { z } from "zod";

export const OUTLIER_OPTIONS = [
  { value: "none", label: "None" },
  { value: "iqr_filter", label: "IQR filter" },
  { value: "winsorize", label: "Winsorize" },
] as const;

export const SE_OPTIONS = [
  { value: "classical", label: "Classical" },
  { value: "HC3", label: "HC3 (robust)" },
] as const;

export const MAX_SPECS_DEFAULT = 30;
export const MAX_SPECS_LIMIT = 200;
export const MIN_SPECS = 4;

export const questionSchema = z.object({
  question: z.string().trim().min(5, "Ask a question of at least 5 characters.").max(2000, "Keep the question under 2000 characters."),
  maxRuns: z.number().int("Use a whole number.").min(MIN_SPECS, `At least ${MIN_SPECS} specifications are needed.`).max(MAX_SPECS_LIMIT, `At most ${MAX_SPECS_LIMIT}.`),
  outlierStrategies: z.array(z.enum(["none", "iqr_filter", "winsorize"])).min(1, "Choose at least one outlier option."),
  standardErrors: z.array(z.enum(["classical", "HC3"])).min(1, "Choose at least one standard-error option."),
  candidateCovariates: z.array(z.string()),
});

export type QuestionForm = z.infer<typeof questionSchema>;

export const defaultQuestionForm: QuestionForm = {
  question: "",
  maxRuns: MAX_SPECS_DEFAULT,
  outlierStrategies: ["none", "iqr_filter", "winsorize"],
  standardErrors: ["classical", "HC3"],
  candidateCovariates: [],
};
