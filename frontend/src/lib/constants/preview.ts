/**
 * ILLUSTRATIVE marketing preview for the landing page only. These numbers are NOT real results and
 * are never used anywhere outside <ReportPreview/>, which labels them as an example.
 */
export const ILLUSTRATIVE_PREVIEW = {
  score: 91.4,
  level: "VERY HIGH",
  specs: 30,
  // normalised 0..1 heights of an example specification curve, ascending
  curve: [0.05, 0.08, 0.12, 0.14, 0.2, 0.22, 0.26, 0.3, 0.33, 0.36, 0.4, 0.42, 0.46, 0.5, 0.53, 0.56, 0.6, 0.63, 0.67, 0.7, 0.74, 0.78, 0.82, 0.86, 0.9, 0.94, 1],
  bars: [
    { label: "Conclusion agreement", value: 100 },
    { label: "Significance stability", value: 100 },
    { label: "Effect stability", value: 57 },
    { label: "Audit pass rate", value: 100 },
    { label: "Data quality", value: 99 },
  ],
} as const;
