import { Suspense } from "react";
import type { Metadata } from "next";
import { QueryClient, dehydrate, HydrationBoundary } from "@tanstack/react-query";
import { getTokenCached } from "@/lib/api/server";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";
import { TokenPageClient } from "@/components/token/token-page-client";
import { TokenPageSkeleton } from "@/components/token/token-page-skeleton";

export const dynamic = "force-dynamic";

interface Params {
  mint: string;
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { mint } = await params;
  try {
    const { data: token } = await getTokenCached(mint);
    const name = token.symbol ?? token.name ?? `${mint.slice(0, 4)}…${mint.slice(-4)}`;
    return {
      title: `${name} — Solana Analytics`,
      description: `Live price, chart, and trade activity for ${name} on Solana.`,
    };
  } catch {
    return { title: "Token — Solana Analytics" };
  }
}

/**
 * Split out so the page shell can flush before this resolves. Everything that
 * waits on the network lives here; everything above it streams immediately.
 */
async function TokenData({ mint }: { mint: string }) {
  const queryClient = new QueryClient();

  // Only successful queries dehydrate (TanStack's default
  // `shouldDehydrateQuery`), so an unknown mint simply arrives unhydrated and
  // the client resolves it — `useTokenOverview` sets `retry: false` on 404, so
  // that lands on the not-found state in one round trip rather than three.
  await queryClient.prefetchQuery({
    queryKey: queryKeys.tokens.overview(mint),
    queryFn: () => getTokenCached(mint),
    staleTime: STALE_TIME.tokenOverview,
  });

  return (
    <HydrationBoundary state={dehydrate(queryClient)}>
      <TokenPageClient mint={mint} />
    </HydrationBoundary>
  );
}

export default async function TokenPage({ params }: { params: Promise<Params> }) {
  const { mint } = await params;

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
      <Suspense fallback={<TokenPageSkeleton />}>
        <TokenData mint={mint} />
      </Suspense>
    </div>
  );
}
