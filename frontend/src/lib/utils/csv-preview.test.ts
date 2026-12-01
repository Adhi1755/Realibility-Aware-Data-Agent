import { describe, expect, it } from "vitest";
import { parseCsvPreview } from "./csv-preview";

describe("parseCsvPreview", () => {
  it("parses header and rows, including quotes and CRLF", () => {
    const p = parseCsvPreview('id,name,note\r\n1,"Smith, J","said ""hi"""\r\n2,Lee,\r\n');
    expect(p.header).toEqual(["id", "name", "note"]);
    expect(p.rows).toEqual([["1", "Smith, J", 'said "hi"'], ["2", "Lee", ""]]);
  });
  it("limits rows and flags truncation", () => {
    const text = "a,b\n" + Array.from({ length: 20 }, (_, i) => `${i},${i}`).join("\n");
    const p = parseCsvPreview(text, 5);
    expect(p.rows).toHaveLength(5);
    expect(p.truncated).toBe(true);
  });
  it("handles BOM, blank lines and no trailing newline", () => {
    const p = parseCsvPreview("﻿x,y\n\n1,2");
    expect(p.header).toEqual(["x", "y"]);
    expect(p.rows).toEqual([["1", "2"]]);
  });
  it("returns an empty preview for empty input", () => {
    expect(parseCsvPreview("")).toEqual({ header: [], rows: [], truncated: false });
  });
});
