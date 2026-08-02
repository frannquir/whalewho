import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { getCandles, getToken, getTokenTrades, getTrending } from "@/lib/api/endpoints";
import { ApiError } from "@/lib/api/client";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";
import type { Interval } from "@/lib/api/types";

export function useTrending(limit = 20) {
  return useQuery({
    queryKey: queryKeys.tokens.trending(limit),
    queryFn: ({ signal }) => getTrending({ limit }, signal),
    staleTime: STALE_TIME.trending,
  });
}

export function useTokenOverview(mint: string | undefined) {
  return useQuery({
    queryKey: queryKeys.tokens.overview(mint ?? ""),
    queryFn: ({ signal }) => getToken(mint as string, signal),
    enabled: Boolean(mint),
    staleTime: STALE_TIME.tokenOverview,
    retry: (failureCount, error) => {
      if (error instanceof ApiError && error.isNotFound) return false;
      return failureCount < 2;
    },
  });
}

export function useCandles(
  mint: string | undefined,
  interval: Interval,
  limit = 200,
  options: { enabled?: boolean } = {},
) {
  return useQuery({
    queryKey: queryKeys.tokens.candles(mint ?? "", interval, limit),
    queryFn: ({ signal }) => getCandles(mint as string, { interval, limit }, signal),
    enabled: Boolean(mint) && (options.enabled ?? true),
    staleTime: STALE_TIME.candles,
    // Switching interval holds the previous series rather than dropping to a
    // skeleton — the chart dims instead of collapsing, so the frame never jumps.
    placeholderData: keepPreviousData,
  });
}

export function useTokenTrades(mint: string | undefined, limit = 50) {
  return useInfiniteQuery({
    queryKey: queryKeys.tokens.trades(mint ?? "", limit),
    queryFn: ({ pageParam, signal }) => getTokenTrades(mint as string, { limit, cursor: pageParam }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) =>
      lastPage.data.page_info.has_more ? lastPage.data.page_info.next_cursor : undefined,
    enabled: Boolean(mint),
    staleTime: STALE_TIME.tokenTrades,
  });
}
