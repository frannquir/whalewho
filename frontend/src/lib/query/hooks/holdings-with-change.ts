"use client";

import { useQueries } from "@tanstack/react-query";
import { getToken } from "@/lib/api/endpoints";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";
import type { Holding } from "@/lib/api/types";

export interface HoldingWithChange extends Holding {
  priceChange24h: number | null;
  changeLoading: boolean;
}

/**
 * The holdings endpoint has no 24h-change field (only spot price), so the
 * treemap fetches it per-mint from /tokens/{mint} — the endpoint that
 * actually has it. Small holdings counts (a handful of positions) keep this
 * cheap; a failed/pending lookup just renders that cell neutral, never blocks
 * the rest of the treemap.
 */
export function useHoldingsWithChange(holdings: Holding[]): HoldingWithChange[] {
  const results = useQueries({
    queries: holdings.map((h) => ({
      queryKey: queryKeys.tokens.overview(h.mint),
      queryFn: () => getToken(h.mint),
      staleTime: STALE_TIME.tokenOverview,
      retry: false,
    })),
  });

  return holdings.map((h, i) => {
    const r = results[i];
    const change = r.data?.data.price_change_24h;
    return {
      ...h,
      priceChange24h: change !== null && change !== undefined ? Number(change) : null,
      changeLoading: r.isLoading,
    };
  });
}
