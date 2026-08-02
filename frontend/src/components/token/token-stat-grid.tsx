import { ExternalLink } from "lucide-react";
import { PriceChange } from "@/components/data/price-change";
import { truncateAddress, formatUsd, formatCompact } from "@/lib/format";
import type { TokenOverview } from "@/lib/api/types";

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-border p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 truncate text-base font-semibold tabular-nums">{value}</p>
    </div>
  );
}

/** Core fields are always present; detail fields are provider-dependent and each omitted individually when null — never a bare "null" in the grid. */
export function TokenStatGrid({ token }: { token: TokenOverview }) {
  const details: { label: string; value: React.ReactNode }[] = [];

  if (token.fdv_usd !== null && token.fdv_usd !== undefined) {
    details.push({ label: "FDV", value: formatUsd(token.fdv_usd, { compact: true }) });
  }
  if (token.holders !== null && token.holders !== undefined) {
    details.push({ label: "Holders", value: formatCompact(token.holders) });
  }
  if (token.buys_24h !== null && token.buys_24h !== undefined) {
    details.push({ label: "Buys (24h)", value: token.buys_24h.toLocaleString() });
  }
  if (token.sells_24h !== null && token.sells_24h !== undefined) {
    details.push({ label: "Sells (24h)", value: token.sells_24h.toLocaleString() });
  }
  if (token.primary_dex) {
    details.push({ label: "Primary DEX", value: <span className="capitalize">{token.primary_dex}</span> });
  }
  if (token.pair_address) {
    details.push({ label: "Pair", value: truncateAddress(token.pair_address, 6) });
  }
  if (token.website) {
    details.push({
      label: "Website",
      value: (
        <a
          href={token.website}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-sm font-medium text-[var(--series-1)] hover:underline"
        >
          Site <ExternalLink className="size-3" aria-hidden="true" />
        </a>
      ),
    });
  }
  if (token.twitter) {
    details.push({
      label: "X / Twitter",
      value: (
        <a
          href={token.twitter}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-sm font-medium text-[var(--series-1)] hover:underline"
        >
          Profile <ExternalLink className="size-3" aria-hidden="true" />
        </a>
      ),
    });
  }

  return (
    <div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <Stat label="Price" value={formatUsd(token.price_usd)} />
        <Stat label="Market cap" value={formatUsd(token.market_cap_usd, { compact: true })} />
        <Stat label="24h volume" value={formatUsd(token.volume_24h_usd, { compact: true })} />
        <Stat label="Liquidity" value={formatUsd(token.liquidity_usd, { compact: true })} />
        <Stat label="24h change" value={<PriceChange value={token.price_change_24h} />} />
      </div>
      {details.length > 0 && (
        <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {details.map((d) => (
            <Stat key={d.label} label={d.label} value={d.value} />
          ))}
        </div>
      )}
    </div>
  );
}
