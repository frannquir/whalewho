import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { getWallet, getWalletHoldings, getWalletStats, getWalletTrades } from "@/lib/api/endpoints";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";

export function useWalletSummary(address: string | undefined) {
  return useQuery({
    queryKey: queryKeys.wallets.summary(address ?? ""),
    queryFn: ({ signal }) => getWallet(address as string, signal),
    enabled: Boolean(address),
    staleTime: STALE_TIME.walletSummary,
  });
}

export function useWalletHoldings(address: string | undefined) {
  return useQuery({
    queryKey: queryKeys.wallets.holdings(address ?? ""),
    queryFn: ({ signal }) => getWalletHoldings(address as string, signal),
    enabled: Boolean(address),
    staleTime: STALE_TIME.walletHoldings,
  });
}

export function useWalletStats(address: string | undefined, days = 30) {
  return useQuery({
    queryKey: queryKeys.wallets.stats(address ?? "", days),
    queryFn: ({ signal }) => getWalletStats(address as string, { days }, signal),
    enabled: Boolean(address),
    staleTime: STALE_TIME.walletStats,
  });
}

export function useWalletTrades(address: string | undefined, limit = 50) {
  return useInfiniteQuery({
    queryKey: queryKeys.wallets.trades(address ?? "", limit),
    queryFn: ({ pageParam, signal }) =>
      getWalletTrades(address as string, { limit, cursor: pageParam }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) =>
      lastPage.data.page_info.has_more ? lastPage.data.page_info.next_cursor : undefined,
    enabled: Boolean(address),
    staleTime: STALE_TIME.walletTrades,
  });
}
