import { HeadlineStats } from "@/components/overview/headline-stats";
import { TrendingTable } from "@/components/trending/trending-table";
import { AddressSearch } from "@/components/search/address-search";
import { RecentlyViewed } from "@/components/nav/recently-viewed";

export default function Home() {
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 sm:px-6 sm:py-8">
      <section className="flex flex-col gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Solana market &amp; wallet analytics
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground sm:text-base">
            Live token and wallet data across Birdeye, DexScreener, and Helius, with a transparent
            fallback chain — every number here says exactly where it came from.
          </p>
        </div>
        <AddressSearch className="max-w-2xl" />
        <RecentlyViewed />
      </section>

      <section aria-label="Market overview">
        <HeadlineStats />
      </section>

      <section aria-label="Trending tokens">
        <TrendingTable limit={20} />
      </section>
    </div>
  );
}
