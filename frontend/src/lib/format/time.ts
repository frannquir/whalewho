const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** Formats an ISO timestamp as "14s ago", "5m ago", "2h ago", "3d ago", falling back to a date. */
export function relativeTime(value: string | Date, now: Date = new Date()): string {
  const then = typeof value === "string" ? new Date(value) : value;
  const diffSec = Math.max(0, Math.round((now.getTime() - then.getTime()) / 1000));

  if (diffSec < 5) return "just now";
  if (diffSec < MINUTE) return `${diffSec}s ago`;
  if (diffSec < HOUR) return `${Math.round(diffSec / MINUTE)}m ago`;
  if (diffSec < DAY) return `${Math.round(diffSec / HOUR)}h ago`;
  if (diffSec < 30 * DAY) return `${Math.round(diffSec / DAY)}d ago`;

  return then.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
