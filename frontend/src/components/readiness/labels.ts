import type { Tone } from "@/components/ui/badge";

export const STATE_LABEL: Record<string, { label: string; tone: Tone; blurb: string }> = {
  passed: { label: "Passed", tone: "ok", blurb: "No blocking or open review items." },
  needs_review: { label: "Needs review", tone: "warn", blurb: "Possible problems remain; analysis is not blocked." },
  blocked: { label: "Blocked", tone: "fail", blurb: "A required step cannot safely proceed." },
};
export const CONF_LABEL: Record<string, { label: string; tone: Tone }> = {
  high: { label: "High confidence", tone: "ok" }, medium: { label: "Medium confidence", tone: "warn" }, low: { label: "Low confidence", tone: "neutral" },
};
export const STATUS_LABEL: Record<string, { label: string; tone: Tone }> = {
  ok: { label: "No action", tone: "neutral" }, needs_action: { label: "Needs review", tone: "warn" }, converted: { label: "Corrected", tone: "ok" },
  ignored: { label: "Ignored", tone: "neutral" }, kept_original: { label: "Kept original", tone: "neutral" },
};
export const KIND_LABEL: Record<string, string> = {
  convert_numeric: "Convert to number", convert_datetime: "Convert to date", convert_boolean: "Convert to yes / no", convert_text: "Keep as text",
  set_missing_markers: "Mark as missing", normalize_categories: "Merge labels", drop_duplicates: "Remove duplicates", drop_rows_missing: "Remove rows with missing values",
  drop_columns: "Drop columns", impute: "Fill missing values", treat_outliers: "Treat outliers",
};
export const SEMANTIC_LABEL: Record<string, string> = {
  identifier: "Identifier", measurement: "Measurement", rating_or_ordinal: "Rating / ordinal", boolean: "Yes / no", datetime: "Date / time", category: "Category", text: "Text", empty: "Empty",
};
export const DATE_FORMAT_LABEL: Record<string, string> = {
  "%Y-%m-%d": "YYYY-MM-DD", "%Y/%m/%d": "YYYY/MM/DD", "%d/%m/%Y": "DD/MM/YYYY (day first)", "%m/%d/%Y": "MM/DD/YYYY (month first)", "%d-%m-%Y": "DD-MM-YYYY", "%m-%d-%Y": "MM-DD-YYYY",
  "%d.%m.%Y": "DD.MM.YYYY", "%m.%d.%Y": "MM.DD.YYYY", "%d %b %Y": "DD Mon YYYY", "%d %B %Y": "DD Month YYYY", "%b %d, %Y": "Mon DD, YYYY", "%B %d, %Y": "Month DD, YYYY",
  "%Y-%m-%d %H:%M:%S": "YYYY-MM-DD HH:MM:SS", "%Y-%m-%dT%H:%M:%S": "YYYY-MM-DDTHH:MM:SS", "%Y-%m-%d %H:%M": "YYYY-MM-DD HH:MM", "%d/%m/%Y %H:%M": "DD/MM/YYYY HH:MM", "%m/%d/%Y %H:%M": "MM/DD/YYYY HH:MM",
};
export const SUPPORTED_DATE_FORMATS = Object.keys(DATE_FORMAT_LABEL);
