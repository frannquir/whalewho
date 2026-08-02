import type { Metadata } from "next";
import { QueryClient, dehydrate, HydrationBoundary } from "@tanstack/react-query";
import { getToken } from "@/lib/api/endpoints";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";
import { TokenPageClient } from "@/components/token/token-page-client";

export const dynamic = "force-dynamic";

interface Params {
  mint: string;
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { mint } = await params;
  try {
    const { data: token } = await getToken(mint);
    const name = token.symbol ?? token.name ?? `${mint.slice(0, 4)}…${mint.slice(-4)}`;
    return {
      title: `${name} — Solana Analytics`,
      description: `Live price, chart, and trade activity for ${name} on Solana.`,
    };
  } catch {
    return { title: "Token — Solana Analytics" };
  }
}

export default async function TokenPage({ params }: { params: Promise<Params> }) {
  const { mint } = await params;
  const queryClient = new QueryClient();

  await queryClient.prefetchQuery({
    queryKey: queryKeys.tokens.overview(mint),
    queryFn: () => getToken(mint),
    staleTime: STALE_TIME.tokenOverview,
  });

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
      <HydrationBoundary state={dehydrate(queryClient)}>
        <TokenPageClient mint={mint} />
      </HydrationBoundary>
    </div>
  );
}
