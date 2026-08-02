import type { components } from "@/lib/api/generated/schema";

/** Generic envelope, matching the backend's `{ data, meta }` shape for every endpoint. */
export interface Envelope<T> {
  data: T;
  meta: Meta;
}

export type Meta = components["schemas"]["Meta"];
export type Source = components["schemas"]["Source"];
export type Interval = components["schemas"]["Interval"];
export type CircuitState = components["schemas"]["CircuitState"];

export type TokenSummary = components["schemas"]["TokenSummary"];
export type TokenOverview = components["schemas"]["TokenOverview"];
export type Candle = components["schemas"]["Candle"];

export type Holding = components["schemas"]["Holding"];
export type WalletSummary = components["schemas"]["WalletSummary"];
export type WalletStats = components["schemas"]["WalletStats"];
export type DailyActivityBucket = components["schemas"]["DailyActivityBucket"];
export type MostTradedToken = components["schemas"]["MostTradedToken"];

export type Trade = components["schemas"]["Trade"];
export type TradePage = components["schemas"]["TradePage"];
export type PageInfo = components["schemas"]["PageInfo"];
export type TradeSide = Trade["side"];

export type StatsOverview = components["schemas"]["StatsOverview"];
export type ProvidersPanel = components["schemas"]["ProvidersPanel"];
export type ProviderStatus = components["schemas"]["ProviderStatus"];
export type ProviderCapability = components["schemas"]["ProviderCapability"];
export type HealthStatus = components["schemas"]["HealthStatus"];
export type ReadinessStatus = components["schemas"]["ReadinessStatus"];

export type ProblemDetail = components["schemas"]["ProblemDetail"];
