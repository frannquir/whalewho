import { TokenIdentity } from "@/components/data/token-identity";
import { FreshnessBadge } from "@/components/data/freshness-badge";
import { UpdatedAgo } from "@/components/data/updated-ago";
import { truncateAddress } from "@/lib/format";
import type { Envelope, TokenOverview } from "@/lib/api/types";

export function TokenHeader({ envelope }: { envelope: Envelope<TokenOverview> }) {
  const token = envelope.data;
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="flex items-center gap-3">
        <TokenIdentity logoUri={token.logo_uri} symbol={token.symbol} name={token.name} size={40} />
        <span className="hidden font-mono text-xs text-muted-foreground sm:inline">
          {truncateAddress(token.mint, 6)}
        </span>
      </div>
      <div className="flex items-center gap-2">
        <FreshnessBadge meta={envelope.meta} />
        <UpdatedAgo fetchedAt={envelope.meta.fetched_at} />
      </div>
    </div>
  );
}
