"use client";

import { useCallback, useEffect, useState } from "react";

export interface RecentEntry {
  kind: "token" | "wallet";
  address: string;
  label: string;
  at: number;
}

const STORAGE_KEY = "solana-analytics:recent";
const MAX_ENTRIES = 6;
/** Fires when this tab writes, since the `storage` event only reaches *other* tabs. */
const CHANGE_EVENT = "solana-analytics:recent-change";

function read(): RecentEntry[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (e): e is RecentEntry =>
        typeof e === "object" && e !== null && "address" in e && "kind" in e && "label" in e,
    );
  } catch {
    // Private mode, quota, or a hand-edited value — recents are a convenience,
    // never a reason to break the page.
    return [];
  }
}

/**
 * Recently-viewed tokens and wallets.
 *
 * A reviewer with no Solana addresses to hand needs a way back to what they
 * just looked at; the example chips only cover the first visit.
 */
export function useRecentlyViewed() {
  const [entries, setEntries] = useState<RecentEntry[]>([]);

  useEffect(() => {
    const sync = () => setEntries(read());
    sync();
    window.addEventListener("storage", sync);
    window.addEventListener(CHANGE_EVENT, sync);
    return () => {
      window.removeEventListener("storage", sync);
      window.removeEventListener(CHANGE_EVENT, sync);
    };
  }, []);

  const record = useCallback((entry: Omit<RecentEntry, "at">) => {
    if (typeof window === "undefined") return;
    try {
      const next = [
        { ...entry, at: Date.now() },
        ...read().filter((e) => e.address !== entry.address),
      ].slice(0, MAX_ENTRIES);
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      window.dispatchEvent(new Event(CHANGE_EVENT));
    } catch {
      // Ignore: see read().
    }
  }, []);

  return { entries, record };
}

/** Fire-and-forget recorder for a page that has resolved its subject. */
export function useRecordRecentlyViewed(entry: Omit<RecentEntry, "at"> | null) {
  const { record } = useRecentlyViewed();
  const key = entry ? `${entry.kind}:${entry.address}:${entry.label}` : null;

  useEffect(() => {
    if (!entry) return;
    record(entry);
    // Keyed on the serialized entry so re-renders with the same subject don't
    // rewrite storage on every tick.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, record]);
}
