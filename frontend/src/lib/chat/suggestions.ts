import type { DatasetProfile } from "@/types/api";

const label = (n: string) => n.replace(/_/g, " ");

/** Starter questions built only from the column names/types of the uploaded dataset. */
export function suggestQuestions(profile: DatasetProfile, max = 3): string[] {
  const numeric = profile.columns.filter((c) => c.inferred_type === "numeric" && !/(^id$|_id$|^id_|^index$)/i.test(c.name) && !c.is_constant);
  if (numeric.length < 2) return [];
  const target = numeric[numeric.length - 1]!;
  const predictors = numeric.filter((c) => c.name !== target.name);
  const out = predictors.slice(0, max - 1).map((p) => `Does ${label(p.name)} significantly affect ${label(target.name)}?`);
  if (predictors[0]) out.push(`Is ${label(predictors[0].name)} correlated with ${label(target.name)}?`);
  return out.slice(0, max);
}
