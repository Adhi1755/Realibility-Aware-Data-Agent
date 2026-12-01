/** Pure display helpers. Nothing here computes analytics; it only formats backend values. */

const SUPERSCRIPT: Record<string, string> = {
  "-": "⁻", "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
};

export function superscript(n: number | string): string {
  return String(n).split("").map((c) => SUPERSCRIPT[c] ?? c).join("");
}

export function fmtNumber(value: number | null | undefined, digits = 4): string {
  if (value == null || !Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  return new Intl.NumberFormat("en-US", { maximumSignificantDigits: digits }).format(value);
}

export function fmtSigned(value: number | null | undefined, digits = 4): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${fmtNumber(Math.abs(value), digits)}`;
}

/** 6.2e-24 -> "6.2 × 10⁻²⁴"; 0.0312 -> "0.0312". */
export function fmtP(p: number | null | undefined): string {
  if (p == null || !Number.isFinite(p)) return "—";
  if (p === 0) return "< 10⁻³⁰⁰";
  if (p >= 0.001) return p.toFixed(p >= 0.1 ? 2 : 3);
  const [mantissa, exponent] = p.toExponential(1).split("e");
  return `${mantissa} × 10${superscript(Number(exponent))}`;
}

export function fmtPercent(value: number | null | undefined, digits = 1): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value.toFixed(digits).replace(/\.0+$/, "")}%`;
}

export function fmtScore(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? "—" : value.toFixed(2);
}

export function fmtDate(iso: string | null | undefined, withTime = false): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat("en-US", {
    month: "short", day: "numeric", year: "numeric", ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}),
  }).format(d);
}

export function fmtDuration(ms: number | null | undefined): string {
  if (ms == null) return "—";
  return ms < 1000 ? `${ms.toFixed(ms < 10 ? 1 : 0)} ms` : `${(ms / 1000).toFixed(2)} s`;
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}

export const humanize = (key: string): string => {
  const s = key.replace(/_/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
};

/** VERY_HIGH -> "Very high" */
export const levelLabel = (level: string): string => {
  const t = level.replace(/_/g, " ").toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
};

export const shortHash = (h: string | null | undefined, n = 10): string => (h ? `${h.slice(0, n)}…` : "—");
