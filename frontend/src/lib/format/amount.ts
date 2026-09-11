import Decimal from "decimal.js";

type Numeric = string | number | Decimal;

function toDecimal(value: Numeric): Decimal {
  return value instanceof Decimal ? value : new Decimal(value);
}

function groupThousands(digits: string): string {
  const [whole, frac] = digits.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return frac !== undefined ? `${grouped}.${frac}` : grouped;
}

/**
 * How many decimal places to show so a value keeps roughly `sigFigs`
 * significant digits once it drops below 1 — a fixed 2dp would render most
 * memecoin prices (e.g. 0.000002904) as "0.00".
 */
function adaptiveDecimals(d: Decimal, sigFigs = 4, max = 10, min = 2): number {
  if (d.isZero()) return min;
  const exp = d.abs().e; // base-10 exponent of the leading digit
  if (exp >= 0) return min;
  return Math.min(max, Math.max(min, -exp + (sigFigs - 1)));
}

/** Strips trailing fractional zeros (and a bare trailing dot) from a fixed-point string. */
function trimTrailingZeros(digits: string): string {
  if (!digits.includes(".")) return digits;
  return digits.replace(/0+$/, "").replace(/\.$/, "");
}

/**
 * Formats an already-scaled token quantity: up to 6dp when >= 1 (trimmed of
 * trailing zeros, so whole numbers print clean), more precision below 1 so
 * small balances don't collapse to "0".
 */
export function formatAmount(value: Numeric | null | undefined, opts: { compact?: boolean } = {}): string {
  if (value === null || value === undefined) return "—";
  const d = toDecimal(value);
  if (opts.compact) return formatCompact(d);
  if (d.isZero()) return "0";
  const exp = d.abs().e;
  const decimals = exp >= 0 ? 6 : Math.min(8, -exp + 3);
  const sign = d.isNegative() ? "-" : "";
  return `${sign}${groupThousands(trimTrailingZeros(d.abs().toFixed(decimals)))}`;
}

/**
 * Formats a raw base-unit amount (e.g. `amount_raw` + `decimals`) without ever
 * routing the raw integer through `Number()` — it can exceed 2^53.
 */
export function formatRawAmount(
  raw: Numeric | null | undefined,
  decimals: number,
  opts: { compact?: boolean } = {},
): string {
  if (raw === null || raw === undefined) return "—";
  const scaled = toDecimal(raw).div(new Decimal(10).pow(decimals));
  return formatAmount(scaled, opts);
}

/** Formats a USD value with adaptive precision for sub-cent prices. */
export function formatUsd(value: Numeric | null | undefined, opts: { compact?: boolean } = {}): string {
  if (value === null || value === undefined) return "—";
  const d = toDecimal(value);
  if (opts.compact) return formatCompact(d, { prefix: "$" });
  const decimals = adaptiveDecimals(d, 4, 10);
  const sign = d.isNegative() ? "-" : "";
  return `${sign}$${groupThousands(d.abs().toFixed(decimals))}`;
}

/**
 * Formats a discrete count as a grouped integer.
 *
 * Counts are not magnitudes: `formatCompact` renders 0 as "0.00", which on a
 * label like "0.00 trades indexed" reads as a bug because it is one. Anything
 * countable — tokens tracked, trades indexed — belongs here instead.
 */
export function formatCount(value: Numeric | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return groupThousands(toDecimal(value).trunc().toFixed(0));
}

const COMPACT_UNITS: { value: number; suffix: string }[] = [
  { value: 1e12, suffix: "T" },
  { value: 1e9, suffix: "B" },
  { value: 1e6, suffix: "M" },
  { value: 1e3, suffix: "K" },
];

/** Formats large magnitudes as e.g. "1.28B", "622.81K". */
export function formatCompact(
  value: Numeric | null | undefined,
  opts: { prefix?: string } = {},
): string {
  if (value === null || value === undefined) return "—";
  const d = toDecimal(value);
  const prefix = opts.prefix ?? "";
  const sign = d.isNegative() ? "-" : "";
  const abs = d.abs();
  for (const unit of COMPACT_UNITS) {
    if (abs.gte(unit.value)) {
      return `${sign}${prefix}${abs.div(unit.value).toFixed(2)}${unit.suffix}`;
    }
  }
  return `${sign}${prefix}${abs.toFixed(2)}`;
}

/** Formats a signed percentage, e.g. "+12.34%" / "-2.56%". */
export function formatPercent(value: Numeric | null | undefined, opts: { decimals?: number } = {}): string {
  if (value === null || value === undefined) return "—";
  const d = toDecimal(value);
  const decimals = opts.decimals ?? 2;
  const sign = d.isNegative() ? "-" : d.isZero() ? "" : "+";
  return `${sign}${d.abs().toFixed(decimals)}%`;
}
