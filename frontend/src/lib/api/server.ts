import { cache } from "react";
import { getToken, getWallet } from "@/lib/api/endpoints";

/**
 * Server-only, request-deduplicated wrappers.
 *
 * `generateMetadata` and the page body both need the same record. Without
 * `cache()` that is two identical round trips per request; with it, the second
 * caller gets the first one's promise.
 */
export const getTokenCached = cache(getToken);
export const getWalletCached = cache(getWallet);
