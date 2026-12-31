/**
 * 市场贸易统一入口容器页：高对比度顶部主分页（蹲站做市 / 跨区跑商）+ 交易购物车角标入口。
 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../lib/api";
import { fetchCached, STALE_TIME } from "../../lib/queryClient";
import { openToolWindow } from "../../lib/desktop";
import { safeStorageGet, safeStorageSet } from "../../lib/safeStorage";
import { RhineButton, RhineTabs } from "../../components/ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { StationTradingPage } from "../stationTrading/StationTradingPage";
import { TradePage } from "./TradePage";

type TradeSubTab = "station" | "hauling";

const SUBTAB_STORAGE_KEY = "eve_market_trade_subtab";

export interface MarketTradeHubPageProps {
  active?: boolean;
}

export const MarketTradeHubPage: React.FC<MarketTradeHubPageProps> = ({ active = true }) => {
  const { t } = useTranslation();
  const cartTick = useShellStore((s) => s.eventVersion.trade_cart_changed || 0);
  const [subTab, setSubTab] = useState<TradeSubTab>(() => {
    const saved = safeStorageGet(SUBTAB_STORAGE_KEY);
    return saved === "station" ? "station" : "hauling";
  });
  const [mountedTabs, setMountedTabs] = useState<Set<TradeSubTab>>(() => new Set([subTab]));
  const [cartPendingCount, setCartPendingCount] = useState(0);

  const loadCartBadge = useCallback(async (forceFresh = false) => {
    try {
      const res = await fetchCached(
        ["commerce", "trade-cart"],
        () => apiGet<{ items?: Array<{ checked?: boolean; purchased?: boolean }> }>("/api/commerce/trade/cart"),
        STALE_TIME.PLANS,
        forceFresh
      );
      const pending = (res.items || []).filter((it) => !(it.checked || it.purchased)).length;
      setCartPendingCount(pending);
    } catch {
      // ignore badge fetch error
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    void loadCartBadge(cartTick > 0);
  }, [active, cartTick, loadCartBadge]);

  const switchTab = (next: TradeSubTab) => {
    setSubTab(next);
    safeStorageSet(SUBTAB_STORAGE_KEY, next);
    setMountedTabs((prev) => {
      if (prev.has(next)) return prev;
      const copy = new Set(prev);
      copy.add(next);
      return copy;
    });
  };

  const openCartWindow = () => {
    void openToolWindow("trade-cart", "/window/trade-cart", t("trade.hubPage.cartTitle"), 920, 620, true);
  };

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      {/* 通栏等宽主分页栏 + 右侧购物车入口 */}
      <div className="shrink-0 flex items-stretch border-b border-[var(--border)] bg-[var(--bg-surface)]">
        <div className="flex-1 min-w-0">
          <RhineTabs
            variant="page"
            value={subTab}
            onChange={switchTab}
            items={[
              {
                key: "station",
                icon: "coins",
                label: t("trade.hubPage.tabStation"),
                subtitle: t("trade.hubPage.tabStationSub"),
                title: t("trade.hubPage.tabStationSub"),
              },
              {
                key: "hauling",
                icon: "chart-line",
                label: t("trade.hubPage.tabHauling"),
                subtitle: t("trade.hubPage.tabHaulingSub"),
                title: t("trade.hubPage.tabHaulingSub"),
              },
            ]}
          />
        </div>
        <div className="shrink-0 flex items-center px-3 border-l border-[var(--border)]/60">
          <RhineButton size="compact" variant="soft" icon="package" onClick={openCartWindow}>
            {cartPendingCount > 0
              ? t("trade.hubPage.cartButtonCount", { count: cartPendingCount })
              : t("trade.hubPage.cartButton")}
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
