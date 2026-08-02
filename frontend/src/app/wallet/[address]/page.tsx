import type { Metadata } from "next";
import { QueryClient, dehydrate, HydrationBoundary } from "@tanstack/react-query";
import { getWallet } from "@/lib/api/endpoints";
import { queryKeys } from "@/lib/query/keys";
import { STALE_TIME } from "@/lib/query/stale-time";
import { WalletPageClient } from "@/components/wallet/wallet-page-client";
import { truncateAddress } from "@/lib/format";

export const dynamic = "force-dynamic";

interface Params {
  address: string;
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { address } = await params;
  const short = truncateAddress(address, 4);
  return {
    title: `Wallet ${short} — Solana Analytics`,
    description: `Portfolio holdings and trading activity for ${short} on Solana.`,
  };
}

export default async function WalletPage({ params }: { params: Promise<Params> }) {
  const { address } = await params;
  const queryClient = new QueryClient();

  await queryClient.prefetchQuery({
    queryKey: queryKeys.wallets.summary(address),
    queryFn: () => getWallet(address),
    staleTime: STALE_TIME.walletSummary,
  });

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
      <HydrationBoundary state={dehydrate(queryClient)}>
        <WalletPageClient address={address} />
      </HydrationBoundary>
    </div>
  );
}
