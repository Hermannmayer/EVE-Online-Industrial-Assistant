/** 详情页右上区域，展示实时卖单与买单并支持刷新与复制最优价。 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineCard } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { fmtExact } from "../format";
import type { LiveOrdersResp } from "../types";
import { liveOrderCols } from "./columns";

export interface LiveOrdersPanelProps {
  liveOrders: LiveOrdersResp | null;
  liveOrdersBusy: boolean;
  onRefresh: () => void;
  onCopyBestSell: () => void;
  onCopyBestBuy: () => void;
}

export const LiveOrdersPanel: React.FC<LiveOrdersPanelProps> = ({
  liveOrders,
  liveOrdersBusy,
  onRefresh,
  onCopyBestSell,
  onCopyBestBuy,
}) => {
  const { t } = useTranslation();
  const columns = useMemo(() => liveOrderCols(t), [t]);

  return (
    <RhineCard title={t("query.liveOrders.title")} className="h-full ml-1 mb-1">
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
          <span
            className={`text-[11px] flex-1 min-w-[100px] truncate ${
              liveOrders && !liveOrders.ok ? "text-[var(--accent-yellow)]" : "text-[var(--text-secondary)]"
            }`}
            title={liveOrders?.status || ""}
          >
            {liveOrdersBusy
              ? t("query.liveOrders.fetching")
              : liveOrders?.status || t("query.liveOrders.ready")}
          </span>
          <RhineButton
            size="compact"
            disabled={liveOrdersBusy}
            onClick={onRefresh}
            title={t("query.common.refresh")}
          >
            {t("query.common.refresh")}
          </RhineButton>
          <RhineButton
            size="compact"
            disabled={!liveOrders || liveOrders.sell_orders.length === 0}
            onClick={onCopyBestSell}
            title={t("query.liveOrders.sellPrice", {
              price: liveOrders?.best_sell ? fmtExact(liveOrders.best_sell) : "—",
            })}
          >
            {t("query.liveOrders.sellPrice", {
              price: liveOrders?.best_sell ? fmtExact(liveOrders.best_sell) : "—",
            })}
          </RhineButton>
          <RhineButton
            size="compact"
            disabled={!liveOrders || liveOrders.buy_orders.length === 0}
            onClick={onCopyBestBuy}
            title={t("query.liveOrders.buyPrice", {
              price: liveOrders?.best_buy ? fmtExact(liveOrders.best_buy) : "—",
            })}
          >
            {t("query.liveOrders.buyPrice", {
              price: liveOrders?.best_buy ? fmtExact(liveOrders.best_buy) : "—",
            })}
          </RhineButton>
        </div>

        <div className="grid grid-cols-2 gap-2 text-[11px] shrink-0">
          <span className="text-[var(--accent-red)] font-medium">
            {t("query.liveOrders.sellCount", { count: liveOrders?.sell_orders.length ?? 0 })}
          </span>
          <span className="text-[var(--accent-green)] font-medium">
            {t("query.liveOrders.buyCount", { count: liveOrders?.buy_orders.length ?? 0 })}
          </span>
        </div>

        <div className="flex-1 min-h-0 grid grid-cols-2 gap-2">
          <RhineDataTable
            data={liveOrders?.sell_orders ?? []}
            columns={columns}
            rowHeight={25}
            getRowId={(r) => String(r.order_id || r.rank)}
            emptyText={
              liveOrders && !liveOrders.ok
                ? t("query.liveOrders.offlineSell")
                : t("query.liveOrders.emptySell")
            }
          />
          <RhineDataTable
            data={liveOrders?.buy_orders ?? []}
            columns={columns}
            rowHeight={25}
            getRowId={(r) => String(r.order_id || r.rank)}
            emptyText={
              liveOrders && !liveOrders.ok
                ? t("query.liveOrders.offlineBuy")
                : t("query.liveOrders.emptyBuy")
            }
          />
        </div>
      </div>
    </RhineCard>
  );
};
