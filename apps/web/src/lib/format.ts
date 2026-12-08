const nf = new Intl.NumberFormat("en-GB");

export const fmtInt = (v: number | null | undefined) => (v == null ? "—" : nf.format(Math.round(v)));
export const fmtNum = (v: number | null | undefined, digits = 2) =>
  v == null || Number.isNaN(v)
    ? "—"
    : v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
export const fmtPct = (v: number | null | undefined, digits = 0) =>
  v == null
    ? "—"
    : `${(v * 100).toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
export const fmtUnit = (v: number | null | undefined, unit: string, digits = 2) =>
  v == null ? "—" : `${fmtNum(v, digits)} ${unit}`;

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return d.toISOString().slice(0, 10);
}
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return `${d.toISOString().slice(0, 10)} ${d.toISOString().slice(11, 16)}Z`;
}
export function fmtMonth(iso: string): string {
  const [y, m] = iso.split("-");
  return `${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(m) - 1]} ${y.slice(2)}`;
}
export const toTs = (iso: string) => new Date(iso.endsWith("Z") ? iso : iso + "Z").getTime();

export const titleCase = (s: string) => s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const humanize = (s: string | null | undefined) => (s ? s.replace(/_/g, " ") : "—");

export const OUTCOME_ORDER = [
  "verified_successful",
  "temporary_improvement",
  "no_improvement",
  "recurrence",
  "worsened",
  "unknown",
] as const;
export const OUTCOME_LABEL: Record<string, string> = {
  verified_successful: "Verified successful",
  temporary_improvement: "Temporary improvement",
  no_improvement: "No improvement",
  recurrence: "Recurrence",
  worsened: "Worsened",
  unknown: "Unknown / unverified",
};
/** colour + glyph (never colour alone) */
export const OUTCOME_STYLE: Record<string, { color: string; glyph: string; cssVar: string }> = {
  verified_successful: { color: "text-moss", glyph: "●", cssVar: "--moss" },
  temporary_improvement: { color: "text-ochre", glyph: "◐", cssVar: "--ochre" },
  no_improvement: { color: "text-slate", glyph: "○", cssVar: "--slate" },
  recurrence: { color: "text-vermilion", glyph: "↻", cssVar: "--vermilion" },
  worsened: { color: "text-vermilion", glyph: "▲", cssVar: "--vermilion" },
  unknown: { color: "text-dim", glyph: "?", cssVar: "--dim" },
};
export const SEVERITY_STYLE: Record<string, { color: string; glyph: string; rank: number }> = {
  low: { color: "text-steel", glyph: "▁", rank: 0 },
  medium: { color: "text-ochre", glyph: "▃", rank: 1 },
  high: { color: "text-amber", glyph: "▅", rank: 2 },
  critical: { color: "text-vermilion", glyph: "▇", rank: 3 },
};

export function cssColor(varName: string, alpha = 1): string {
  const raw = getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
  if (!raw) return "#888888";
  const [r, g, b] = raw.split(/\s+/);
  return `rgba(${r},${g},${b},${alpha})`;
}

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}
