import { z } from "zod";

/** `JobRead.comparison` is an untyped object in the OpenAPI schema; this narrows exactly what the UI shows. */
export const comparisonSchema = z
  .object({
    reproduced: z.boolean(),
    previous_reliability_score: z.number(),
    current_reliability_score: z.number(),
    reliability_score_difference: z.number(),
    matched_specifications: z.number(),
    unmatched_specifications: z.number(),
    max_abs_effect_difference: z.number().nullable(),
    same_dataset: z.boolean(),
    same_plan: z.boolean(),
    same_specification_set: z.boolean(),
    same_dominant_conclusion: z.boolean(),
  })
  .loose();

export type Comparison = z.infer<typeof comparisonSchema>;

export const parseComparison = (v: unknown): Comparison | null => {
  const r = comparisonSchema.safeParse(v);
  return r.success ? r.data : null;
};

export const reproSchema = z
  .object({
    seed: z.number().nullable().optional(),
    plan_sha256: z.string().optional(),
    specification_set_sha256: z.string().optional(),
    dataset: z.object({ sha256: z.string().nullable().optional(), id: z.string().optional(), size_bytes: z.number().optional() }).loose().optional(),
    environment: z.object({ python: z.string().optional(), app_version: z.string().optional(), platform: z.string().optional(), libraries: z.record(z.string(), z.string()).optional() }).loose().optional(),
  })
  .loose();

export type ReproMeta = z.infer<typeof reproSchema>;
export const parseRepro = (v: unknown): ReproMeta => {
  const r = reproSchema.safeParse(v ?? {});
  return r.success ? r.data : {};
};
