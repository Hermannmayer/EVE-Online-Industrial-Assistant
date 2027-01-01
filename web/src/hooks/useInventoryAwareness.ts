/** 选品页持仓、挂单与在产数量感知 Hook（复用全局 appQueryClient 的 30 秒缓存，免依赖 Provider）。 */

import { useCallback, useEffect, useState } from "react";
import { apiGet } from "../lib/api";
import { fetchCached, STALE_TIME } from "../lib/queryClient";

export interface InventoryAwarenessEntry {
  on_hand_qty: number;
  active_sell_qty: number;
  active_buy_qty: number;
  in_production_qty: number;
}

interface AwarenessResp {
  items?: Record<string, InventoryAwarenessEntry>;
}

const EMPTY_ENTRY: InventoryAwarenessEntry = {
  on_hand_qty: 0,
  active_sell_qty: 0,
  active_buy_qty: 0,
  in_production_qty: 0,
};

export function useInventoryAwareness() {
  const [items, setItems] = useState<Record<string, InventoryAwarenessEntry>>({});
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    void fetchCached<AwarenessResp>(
      ["inventory", "awareness"],
      () => apiGet<AwarenessResp>("/api/inventory/awareness"),
      STALE_TIME.PLANS
    )
      .then((res) => {
        if (active && res?.items && typeof res.items === "object") {
          setItems(res.items);
        }
      })
      .catch(() => {
        if (active) setItems({});
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const getAwareness = useCallback(
    (typeId?: number | null): InventoryAwarenessEntry => {
      if (!typeId || typeId <= 0) return EMPTY_ENTRY;
      return items[String(typeId)] ?? EMPTY_ENTRY;
    },
    [items]
  );

  const hasExposure = useCallback(
    (typeId?: number | null): boolean => {
      const e = getAwareness(typeId);
      return (
        e.on_hand_qty > 0 ||
        e.active_sell_qty > 0 ||
        e.active_buy_qty > 0 ||
        e.in_production_qty > 0
      );
    },
    [getAwareness]
  );

  return {
    awarenessMap: items,
    getAwareness,
    hasExposure,
    isLoading,
  };
}
