/** Display formatting only. Authoritative numbers (balances, P&L, metrics) always come from the API. */

export type Currency = "INR" | "USD" | string;

const LOCALE: Record<string, string> = { INR: "en-IN", USD: "en-US" };

export function toNum(v: unknown): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n : null;
}

export function fmtMoney(v: unknown, currency: Currency = "USD", digits = 2): string {
  const n = toNum(v);
  if (n === null) return "—";
  return new Intl.NumberFormat(LOCALE[currency] ?? "en-US", {
    style: "currency",
    currency,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(n);
}

export function fmtCompactMoney(v: unknown, currency: Currency = "USD"): string {
  const n = toNum(v);
  if (n === null) return "—";
  return new Intl.NumberFormat(LOCALE[currency] ?? "en-US", { style: "currency", currency, notation: "compact", maximumFractionDigits: 2 }).format(n);
}

export function fmtNum(v: unknown, digits = 2): string {
  const n = toNum(v);
  if (n === null) return "—";
  return n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtInt(v: unknown): string {
  const n = toNum(v);
  if (n === null) return "—";
  return Math.round(n).toLocaleString("en-US");
}

export function fmtCompact(v: unknown): string {
  const n = toNum(v);
  if (n === null) return "—";
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(n);
}

/** Fraction → percent. ``signed`` prefixes + for positive values. */
export function fmtPct(v: unknown, digits = 2, signed = false): string {
  const n = toNum(v);
  if (n === null) return "—";
  const s = (n * 100).toFixed(digits);
  return `${signed && n > 0 ? "+" : ""}${s}%`;
}

export function fmtDate(v: string | null | undefined): string {
  if (!v) return "—";
  const d = new Date(v.length === 10 ? `${v}T00:00:00Z` : v);
  if (Number.isNaN(d.getTime())) return v;
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: v.length === 10 ? "UTC" : undefined });
}

export function fmtDateTime(v: string | null | undefined, timeZone?: string): string {
  if (!v) return "—";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return v;
  return d.toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone, timeZoneName: "short" });
}

export function relTime(v: string | null | undefined): string {
  if (!v) return "never";
  const diff = Date.now() - new Date(v).getTime();
  const m = Math.round(diff / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

export function signClass(v: unknown): string {
  const n = toNum(v);
  if (n === null || n === 0) return "text-muted-foreground";
  return n > 0 ? "text-positive" : "text-negative";
}

export function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}

export const todayIso = () => new Date().toISOString().slice(0, 10);
