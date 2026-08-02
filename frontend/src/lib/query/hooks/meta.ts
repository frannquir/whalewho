import { useQuery } from "@tanstack/react-query";
import { getProviders, getStatsOverview } from "@/lib/api/endpoints";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";

export function useStatsOverview() {
  return useQuery({
    queryKey: queryKeys.meta.statsOverview(),
    queryFn: ({ signal }) => getStatsOverview(signal),
    staleTime: STALE_TIME.statsOverview,
  });
}

/** Polls so the /architecture live panel actually looks live. */
export function useProvidersPanel() {
  return useQuery({
    queryKey: queryKeys.meta.providers(),
    queryFn: ({ signal }) => getProviders(signal),
    staleTime: STALE_TIME.providers,
    refetchInterval: 5_000,
  });
}
