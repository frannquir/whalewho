"use client";

import { useState } from "react";
import { Check, Copy, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FreshnessBadge } from "@/components/data/freshness-badge";
import { UpdatedAgo } from "@/components/data/updated-ago";
import { StatTile } from "@/components/data/stat-tile";
import { formatAmount, formatUsd, truncateAddress } from "@/lib/format";
import type { Envelope, WalletSummary } from "@/lib/api/types";

export function WalletHeader({ envelope }: { envelope: Envelope<WalletSummary> }) {
  const wallet = envelope.data;
  const [copied, setCopied] = useState(false);

  async function copyAddress() {
    await navigator.clipboard.writeText(wallet.address);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <h1 className="font-mono text-lg font-semibold tracking-tight">
            {truncateAddress(wallet.address, 6)}
          </h1>
          <Button variant="ghost" size="icon" className="size-7" onClick={copyAddress} aria-label="Copy address">
            {copied ? <Check className="size-3.5 text-[var(--status-good)]" /> : <Copy className="size-3.5" />}
          </Button>
          <a
            href={`https://solscan.io/account/${wallet.address}`}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
          >
            Solscan <ExternalLink className="size-3" aria-hidden="true" />
          </a>
        </div>
        <div className="flex items-center gap-2">
          <FreshnessBadge meta={envelope.meta} />
          <UpdatedAgo fetchedAt={envelope.meta.fetched_at} />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <StatTile label="Total value" value={formatUsd(wallet.total_value_usd, { compact: true })} />
        <StatTile label="SOL balance" value={`${formatAmount(wallet.sol_balance)} SOL`} />
        <StatTile label="Positions" value={wallet.holdings_count.toLocaleString()} />
      </div>
    </div>
  );
}
