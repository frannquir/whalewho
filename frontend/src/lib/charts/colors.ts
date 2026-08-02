/**
 * Chart color roles, read as CSS custom properties (see globals.css) so light
 * and dark values swap automatically. Values are `var(--token)` strings — SVG
 * `fill`/`stroke` attributes resolve CSS variables directly in every
 * evergreen browser, so these can be passed straight to Recharts props.
 *
 * Fixed categorical order — never cycle or reassign by rank (dataviz skill).
 */
export const SERIES = [
  "var(--series-1)",
  "var(--series-2)",
  "var(--series-3)",
  "var(--series-4)",
  "var(--series-5)",
  "var(--series-6)",
  "var(--series-7)",
  "var(--series-8)",
] as const;

/**
 * Reserved for state/direction (never a series). `good`/`critical` fail CVD
 * separation as a bare color pair (ΔE 4.1 under deutan simulation — measured
 * with the dataviz skill's validator) — matching the standard crypto
 * green/red convention was judged worth it, but EVERY use must carry a
 * redundant non-color cue: an icon, a +/- sign, or axis position (never
 * color alone). See PriceChange / directional badges.
 */
export const STATUS = {
  good: "var(--status-good)",
  warning: "var(--status-warning)",
  serious: "var(--status-serious)",
  critical: "var(--status-critical)",
} as const;

export const CHART_INK = {
  primary: "var(--chart-ink)",
  secondary: "var(--chart-ink-secondary)",
  muted: "var(--chart-ink-muted)",
} as const;

export const CHART_GRID = "var(--chart-grid)";
export const CHART_AXIS = "var(--chart-axis)";
export const CHART_SURFACE = "var(--chart-surface)";

/** Single-hue sequential ramp (blue), lightest -> darkest, for magnitude/heatmaps. */
export const SEQUENTIAL = [
  "var(--seq-100)",
  "var(--seq-150)",
  "var(--seq-200)",
  "var(--seq-250)",
  "var(--seq-300)",
  "var(--seq-350)",
  "var(--seq-400)",
  "var(--seq-450)",
  "var(--seq-500)",
  "var(--seq-550)",
  "var(--seq-600)",
  "var(--seq-650)",
  "var(--seq-700)",
] as const;

/** Picks a sequential step (0 = lightest) for a value normalized to [0, 1]. */
export function sequentialStep(t: number): string {
  const clamped = Math.min(1, Math.max(0, t));
  const idx = Math.round(clamped * (SEQUENTIAL.length - 1));
  return SEQUENTIAL[idx];
}
