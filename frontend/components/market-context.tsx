"use client";

import { createContext, useContext, useEffect, useMemo, useRef } from "react";

import { useLocalState, useMe } from "@/lib/hooks";
import type { Market } from "@/lib/types";

interface MarketCtx {
  market: Market;
  setMarket: (m: Market) => void;
  currency: "INR" | "USD";
  exchanges: string[];
  timezone: string;
}

const MARKET_META: Record<Market, { currency: "INR" | "USD"; exchanges: string[]; timezone: string }> = {
  IN: { currency: "INR", exchanges: ["NSE", "BSE"], timezone: "Asia/Kolkata" },
  US: { currency: "USD", exchanges: ["NYSE", "NASDAQ"], timezone: "America/New_York" },
};

const Ctx = createContext<MarketCtx | null>(null);

export function MarketProvider({ children }: { children: React.ReactNode }) {
  const me = useMe();
  const [market, setMarket] = useLocalState<Market | null>("qe.market", null);
  const seeded = useRef(false);
  useEffect(() => {
    if (!seeded.current && market === null && me.data) {
      seeded.current = true;
      setMarket(me.data.default_market);
    }
  }, [market, me.data, setMarket]);
  const value = useMemo<MarketCtx>(() => {
    const m: Market = market ?? me.data?.default_market ?? "US";
    return { market: m, setMarket, ...MARKET_META[m] };
  }, [market, me.data, setMarket]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useMarket(): MarketCtx {
  const v = useContext(Ctx);
  if (!v) throw new Error("useMarket must be used inside MarketProvider");
  return v;
}

export { MARKET_META };
