/**
 * 市场贸易统一入口容器页：高对比度顶部主分页（蹲站做市 / 跨区跑商）+ 交易购物车角标入口。
 */

import React, { useCallback, useEffect, useState } from "react";
import { apiGet } from "../../lib/api";
import { openToolWindow } from "../../lib/desktop";
import { RhineButton } from "../../components/ui/RhineControls";
import { RhineIcon } from "../../components/ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";
import { StationTradingPage } from "../stationTrading/StationTradingPage";
import { TradePage } from "./TradePage";

type TradeSubTab = "station" | "hauling";

const SUBTAB_STORAGE_KEY = "eve_market_trade_subtab";

export interface MarketTradeHubPageProps {
  active?: boolean;
}

export const MarketTradeHubPage: React.FC<MarketTradeHubPageProps> = ({ active = true }) => {
  const cartTick = useShellStore((s) => s.eventVersion.trade_cart_changed || 0);
  const [subTab, setSubTab] = useState<TradeSubTab>(() => {
    const saved = window.localStorage.getItem(SUBTAB_STORAGE_KEY);
    return saved === "station" ? "station" : "hauling";
  });
  const [mountedTabs, setMountedTabs] = useState<Set<TradeSubTab>>(() => new Set([subTab]));
  const [cartPendingCount, setCartPendingCount] = useState(0);

  const loadCartBadge = useCallback(async () => {
    try {
      const res = await apiGet<{ items?: Array<{ checked?: boolean; purchased?: boolean }> }>(
        "/api/commerce/trade/cart"
      );
      const pending = (res.items || []).filter((it) => !(it.checked || it.purchased)).length;
      setCartPendingCount(pending);
    } catch {
      // ignore badge fetch error
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    void loadCartBadge();
  }, [active, cartTick, loadCartBadge]);

  const switchTab = (next: TradeSubTab) => {
    setSubTab(next);
    window.localStorage.setItem(SUBTAB_STORAGE_KEY, next);
    setMountedTabs((prev) => {
      if (prev.has(next)) return prev;
      const copy = new Set(prev);
      copy.add(next);
      return copy;
    });
  };

  const openCartWindow = () => {
    void openToolWindow("trade-cart", "/window/trade-cart", "交易购物车", 920, 620, true);
  };

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      {/* 高对比度顶部主分页栏 */}
      <div className="shrink-0 flex items-center justify-between gap-3 px-3 py-2 border-b-2 border-[var(--border)] bg-[var(--bg-surface)]">
        <div className="inline-flex items-center gap-1 p-1 rounded-[3px] bg-[var(--bg-dark)]/45 border border-[var(--border)]">
          {(
            [
              ["station", "coins", "蹲站做市", "同站买低卖高 · 收卖诊断"],
              ["hauling", "chart-line", "跨区跑商", "Hub 套利 · 防操纵 · 拼船"],
            ] as const
          ).map(([key, icon, label, desc]) => {
            const isActive = subTab === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => switchTab(key)}
                title={desc}
                className={`px-4 py-1.5 rounded-[2px] transition-all cursor-pointer flex items-center gap-2 ${
                  isActive
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-bold shadow-sm"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-surface-light)]"
                }`}
              >
                <RhineIcon name={icon} size={15} />
                <span className="text-[13px] tracking-wide">{label}</span>
                <span
                  className={`hidden lg:inline text-[11px] font-normal ${
                    isActive ? "opacity-85" : "text-[var(--text-secondary)]"
                  }`}
                >
                  {desc}
                </span>
              </button>
            );
          })}
        </div>

        <div className="shrink-0 flex items-center gap-2">
          <RhineButton size="compact" variant="primary" icon="shopping-cart" onClick={openCartWindow}>
            交易购物车{cartPendingCount > 0 ? ` (${cartPendingCount})` : ""}
          </RhineButton>
        </div>
      </div>

      {/* Keep-Alive 子页签内容区 */}
      <div className="flex-1 min-h-0 relative overflow-hidden">
        {mountedTabs.has("station") && (
          <div className={subTab === "station" ? "w-full h-full" : "hidden"}>
            <StationTradingPage active={active && subTab === "station"} />
          </div>
        )}
        {mountedTabs.has("hauling") && (
          <div className={subTab === "hauling" ? "w-full h-full" : "hidden"}>
            <TradePage active={active && subTab === "hauling"} />
          </div>
        )}
      </div>
    </div>
  );
};
