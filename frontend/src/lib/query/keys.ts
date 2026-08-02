import type { Interval } from "@/lib/api/types";

/**
 * Every query key used in the app, centralized so invalidation and prefetch
 * never have to guess at another module's key shape.
 */
export const queryKeys = {
  tokens: {
    trending: (limit?: number) => ["tokens", "trending", { limit }] as const,
    overview: (mint: string) => ["tokens", mint, "overview"] as const,
    candles: (mint: string, interval: Interval, limit?: number) =>
      ["tokens", mint, "candles", { interval, limit }] as const,
    trades: (mint: string, limit?: number) => ["tokens", mint, "trades", { limit }] as const,
  },
  wallets: {
    summary: (address: string) => ["wallets", address, "summary"] as const,
    holdings: (address: string) => ["wallets", address, "holdings"] as const,
    trades: (address: string, limit?: number) => ["wallets", address, "trades", { limit }] as const,
    stats: (address: string, days?: number) => ["wallets", address, "stats", { days }] as const,
  },
  meta: {
    statsOverview: () => ["meta", "stats-overview"] as const,
    providers: () => ["meta", "providers"] as const,
  },
} as const;
