import { CONCLUSION_LABEL } from "@/lib/constants/labels";
import type { FinalReport } from "@/types/api";

/** Wording only: every number comes straight from the backend's headline. */
export function supportingSentence(r: FinalReport): string {
  const h = r.headline;
  const conclusion = h.dominant_conclusion ? CONCLUSION_LABEL[h.dominant_conclusion]!.toLowerCase() : "a";
  if (h.supporting_runs === h.valid_runs && h.valid_runs === h.total_runs) {
    return `${h.supporting_runs} / ${h.total_runs} specifications support the same conclusion.`;
  }
  const tail = h.total_runs > h.valid_runs ? ` ${h.total_runs - h.valid_runs} of ${h.total_runs} specifications were excluded as invalid.` : "";
  return `${h.supporting_runs} of ${h.valid_runs} valid specifications support a ${conclusion} conclusion.${tail}`;
}
