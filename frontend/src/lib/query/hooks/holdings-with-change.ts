"use client";

import { useMemo } from "react";
import { useQueries } from "@tanstack/react-query";
import { getToken } from "@/lib/api/endpoints";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";
import type { Holding } from "@/lib/api/types";

export interface HoldingWithChange extends Holding {
  priceChange24h: number | null;
  changeLoading: boolean;
}

/** Treemap cells below this share of the portfolio collapse into "Other". */
const OTHER_THRESHOLD_PCT = 1;

/**
 * The holdings endpoint carries spot price but no 24h change, so the treemap's
 * colour has to come from /tokens/{mint} — one call per position.
 *
 * Only positions that get their own cell are fetched. Everything under
 * `OTHER_THRESHOLD_PCT` is folded into a single neutral "Other" cell, so
 * fetching its change would buy nothing and, on a long tail of dust positions,
 * costs one provider call each. A pending or failed lookup renders that cell
 * neutral rather than blocking the treemap.
 */
export function useHoldingsWithChange(holdings: Holding[]): HoldingWithChange[] {
  const needsChange = useMemo(() => {
    const total = holdings.reduce((sum, h) => sum + (h.value_usd ? Number(h.value_usd) : 0), 0);
    if (total <= 0) return new Set<string>();
    return new Set(
      holdings
        .filter((h) => h.value_usd && (Number(h.value_usd) / total) * 100 >= OTHER_THRESHOLD_PCT)
        .map((h) => h.mint),
    );
  }, [holdings]);

  const results = useQueries({
    queries: holdings.map((h) => ({
      queryKey: queryKeys.tokens.overview(h.mint),
      queryFn: () => getToken(h.mint),
      staleTime: STALE_TIME.tokenOverview,
      retry: false,
      enabled: needsChange.has(h.mint),
    })),
  });

  return holdings.map((h, i) => {
    const result = results[i];
    const change = result.data?.data.price_change_24h;
    return {
      ...h,
      priceChange24h: change !== null && change !== undefined ? Number(change) : null,
      changeLoading: needsChange.has(h.mint) && result.isLoading,
    };
  });
}
