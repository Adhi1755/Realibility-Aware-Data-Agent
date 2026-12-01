import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useElapsed, useStalled } from "./use-elapsed";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("useElapsed", () => {
  it("formats m:ss and ticks every second while active", () => {
    vi.setSystemTime(new Date("2026-01-01T00:02:05Z"));
    const { result } = renderHook(() => useElapsed("2026-01-01T00:00:00Z", true));
    expect(result.current).toBe("2:05");
    act(() => { vi.advanceTimersByTime(3000); });
    expect(result.current).toBe("2:08");
  });
  it("shows 0:00 without a start time and never goes negative", () => {
    vi.setSystemTime(new Date("2026-01-01T00:00:00Z"));
    expect(renderHook(() => useElapsed(null, true)).result.current).toBe("0:00");
    expect(renderHook(() => useElapsed("2026-01-01T00:00:10Z", true)).result.current).toBe("0:00");
  });
});

describe("useStalled", () => {
  it("flags a stall only after progress stops changing, and clears when it moves", () => {
    const { result, rerender } = renderHook(({ k }) => useStalled(k, true, 10_000), { initialProps: { k: "a" } });
    expect(result.current).toBe(false);
    act(() => { vi.advanceTimersByTime(12_000); });
    expect(result.current).toBe(true);
    rerender({ k: "b" });
    expect(result.current).toBe(false);
    act(() => { vi.advanceTimersByTime(4_000); });
    expect(result.current).toBe(false);
  });
  it("never reports a stall when inactive", () => {
    const { result } = renderHook(() => useStalled("a", false, 1000));
    act(() => { vi.advanceTimersByTime(10_000); });
    expect(result.current).toBe(false);
  });
});
