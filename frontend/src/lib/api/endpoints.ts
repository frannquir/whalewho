import { api, unwrap } from "@/lib/api/client";
import type {
  Envelope,
  Holding,
  Interval,
  ProvidersPanel,
  StatsOverview,
  TokenOverview,
  TokenSummary,
  Candle,
  TradePage,
  WalletStats,
  WalletSummary,
} from "@/lib/api/types";

export async function getTrending(
  params: { limit?: number } = {},
  signal?: AbortSignal,
): Promise<Envelope<TokenSummary[]>> {
  const result = await api.GET("/api/v1/tokens/trending", { params: { query: params }, signal });
  return unwrap(result);
}

export async function getToken(mint: string, signal?: AbortSignal): Promise<Envelope<TokenOverview>> {
  const result = await api.GET("/api/v1/tokens/{mint}", { params: { path: { mint } }, signal });
  return unwrap(result);
}

export async function getCandles(
  mint: string,
  params: { interval?: Interval; limit?: number } = {},
  signal?: AbortSignal,
): Promise<Envelope<Candle[]>> {
  const result = await api.GET("/api/v1/tokens/{mint}/candles", {
    params: { path: { mint }, query: params },
    signal,
  });
  return unwrap(result);
}

export async function getTokenTrades(
  mint: string,
  params: { limit?: number; cursor?: string | null } = {},
  signal?: AbortSignal,
): Promise<Envelope<TradePage>> {
  const result = await api.GET("/api/v1/tokens/{mint}/trades", {
    params: { path: { mint }, query: params },
    signal,
  });
  return unwrap(result);
}

export async function getWallet(address: string, signal?: AbortSignal): Promise<Envelope<WalletSummary>> {
  const result = await api.GET("/api/v1/wallets/{address}", { params: { path: { address } }, signal });
  return unwrap(result);
}

export async function getWalletHoldings(
  address: string,
  signal?: AbortSignal,
): Promise<Envelope<Holding[]>> {
  const result = await api.GET("/api/v1/wallets/{address}/holdings", {
    params: { path: { address } },
    signal,
  });
  return unwrap(result);
}

export async function getWalletTrades(
  address: string,
  params: { limit?: number; cursor?: string | null } = {},
  signal?: AbortSignal,
): Promise<Envelope<TradePage>> {
  const result = await api.GET("/api/v1/wallets/{address}/trades", {
    params: { path: { address }, query: params },
    signal,
  });
  return unwrap(result);
}

export async function getWalletStats(
  address: string,
  params: { days?: number } = {},
  signal?: AbortSignal,
): Promise<Envelope<WalletStats>> {
  const result = await api.GET("/api/v1/wallets/{address}/stats", {
    params: { path: { address }, query: params },
    signal,
  });
  return unwrap(result);
}

export async function getStatsOverview(signal?: AbortSignal): Promise<Envelope<StatsOverview>> {
  const result = await api.GET("/api/v1/stats/overview", { signal });
  return unwrap(result);
}

export async function getProviders(signal?: AbortSignal): Promise<ProvidersPanel> {
  const result = await api.GET("/api/v1/meta/providers", { signal });
  return unwrap(result);
}
