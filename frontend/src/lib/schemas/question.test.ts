import { describe, expect, it } from "vitest";
import { defaultQuestionForm, questionSchema } from "./question";

const ok = { ...defaultQuestionForm, question: "Does advertising affect sales?" };

describe("questionSchema", () => {
  it("accepts the defaults with a question", () => {
    expect(questionSchema.safeParse(ok).success).toBe(true);
  });
  it("rejects short questions and trims whitespace", () => {
    expect(questionSchema.safeParse({ ...ok, question: "  hi " }).success).toBe(false);
    expect(questionSchema.parse({ ...ok, question: "  Does X affect Y?  " }).question).toBe("Does X affect Y?");
  });
  it("validates limits and option groups", () => {
    expect(questionSchema.safeParse({ ...ok, maxRuns: 3 }).success).toBe(false);
    expect(questionSchema.safeParse({ ...ok, maxRuns: 201 }).success).toBe(false);
    expect(questionSchema.safeParse({ ...ok, maxRuns: 12.5 }).success).toBe(false);
    expect(questionSchema.safeParse({ ...ok, outlierStrategies: [] }).success).toBe(false);
    expect(questionSchema.safeParse({ ...ok, standardErrors: [] }).success).toBe(false);
  });
});
