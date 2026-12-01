import { describe, expect, it } from "vitest";
import { dayGroup, matchesConversation } from "./search";
import type { Conversation } from "./types";

const conv = (over: Partial<Conversation> = {}): Conversation => ({
  id: "1", title: "Sales review", createdAt: "", updatedAt: "", dataset: { id: "d", name: "marketing_sales.csv", rows: 1, columns: 1 },
  messages: [{ id: "m", role: "user", at: "", text: "Which region had the highest revenue?" }], ...over,
});

describe("chat search", () => {
  it("matches title, dataset name and user questions case-insensitively", () => {
    expect(matchesConversation(conv(), "SALES")).toBe(true);
    expect(matchesConversation(conv(), "marketing")).toBe(true);
    expect(matchesConversation(conv(), "highest revenue")).toBe(true);
    expect(matchesConversation(conv(), "zebra")).toBe(false);
    expect(matchesConversation(conv(), "  ")).toBe(true);
  });
  it("groups by recency", () => {
    const now = new Date("2026-10-10T12:00:00Z").getTime();
    expect(dayGroup("2026-10-10T01:00:00Z", now)).toBe("Today");
    expect(dayGroup("2026-10-09T01:00:00Z", now)).toBe("Yesterday");
    expect(dayGroup("2026-10-05T01:00:00Z", now)).toBe("Previous 7 days");
    expect(dayGroup("2026-09-01T01:00:00Z", now)).toBe("Older");
  });
});
