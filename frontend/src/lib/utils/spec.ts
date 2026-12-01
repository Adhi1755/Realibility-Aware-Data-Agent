import type { AnalysisSpecification } from "@/lib/utils/spec-types";
import { LEVEL_LABEL } from "@/lib/constants/labels";

export const specNo = (runIndex: number) => runIndex + 1;
export const levelName = (k: string) => LEVEL_LABEL[k] ?? k;
export const covariateText = (c: readonly string[]) => (c.length ? c.join(", ") : "None");
export type { AnalysisSpecification };
