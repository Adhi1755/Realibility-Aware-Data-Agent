/** Minimal RFC-4180 reader for the first rows of a CSV, used only for the pre-upload-style preview. */
export type CsvPreview = { header: string[]; rows: string[][]; truncated: boolean };

export function parseCsvPreview(text: string, maxRows = 8): CsvPreview {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let inQuotes = false;
  let complete = true;

  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!;
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') { cell += '"'; i++; } else inQuotes = false;
      } else cell += ch;
      continue;
    }
    if (ch === '"') inQuotes = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); cell = "";
      rows.push(row); row = [];
      if (rows.length > maxRows) break;
    } else cell += ch;
  }
  if (rows.length <= maxRows && (cell !== "" || row.length)) {
    row.push(cell);
    rows.push(row);
  } else if (inQuotes) complete = false;

  const clean = rows.filter((r) => r.some((c) => c.trim() !== ""));
  const [header = [], ...body] = clean;
  return { header: header.map((h, i) => h.replace(/^﻿/, "") || `column ${i + 1}`), rows: body.slice(0, maxRows), truncated: body.length >= maxRows || !complete };
}

export async function readCsvPreview(file: File, maxRows = 8): Promise<CsvPreview | null> {
  if (!/\.csv$/i.test(file.name)) return null;
  try {
    return parseCsvPreview(await file.slice(0, 96 * 1024).text(), maxRows);
  } catch {
    return null;
  }
}
