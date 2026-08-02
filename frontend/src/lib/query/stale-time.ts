// Mirrors the backend's *_TTL_SECONDS (see backend/.env.example) so the client
// doesn't refetch faster than the server-side cache could possibly change.
const SECOND = 1000;

export const STALE_TIME = {
  trending: 60 * SECOND, // TRENDING_TTL_SECONDS=300, refreshed by the scheduler every 5m
  tokenOverview: 30 * SECOND, // TOKEN_TTL_SECONDS=60
  candles: 5 * 60 * SECOND, // a closed candle series never changes; never refetch on focus
  tokenTrades: 20 * SECOND,
  walletSummary: 60 * SECOND, // HOLDINGS_TTL_SECONDS=120
  walletHoldings: 60 * SECOND,
  walletTrades: 20 * SECOND, // TRADES_TTL_SECONDS=120, but this is an activity feed
  walletStats: 60 * SECOND,
  statsOverview: 60 * SECOND,
  providers: 5 * SECOND, // live status panel
} as const;
