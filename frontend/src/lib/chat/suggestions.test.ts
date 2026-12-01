import { describe, expect, it } from "vitest";
import type { DatasetProfile } from "@/types/api";
import { suggestQuestions } from "./suggestions";

const col = (name: string, type: string, constant = false) => ({ name, inferred_type: type, is_constant: constant }) as DatasetProfile["columns"][number];
const profile = (columns: DatasetProfile["columns"]) => ({ columns }) as DatasetProfile;

describe("suggestQuestions", () => {
  it("builds questions from numeric columns, last numeric column as the outcome", () => {
    const q = suggestQuestions(profile([col("order_id", "numeric"), col("advertising_spend", "numeric"), col("price", "numeric"), col("region", "categorical"), col("sales", "numeric")]));
    expect(q[0]).toBe("Does advertising spend significantly affect sales?");
    expect(q.some((x) => x.includes("order id"))).toBe(false);
    expect(q.length).toBeLessThanOrEqual(3);
  });
  it("returns nothing without two usable numeric columns", () => {
    expect(suggestQuestions(profile([col("a", "numeric"), col("b", "categorical")]))).toEqual([]);
  });
});
