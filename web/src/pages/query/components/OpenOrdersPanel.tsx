/** 看板右栏，展示 ESI 同步、钱包操作、挂单状态与买卖挂单表。 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineCard, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { fmtExact } from "../format";
import type { DashboardResp, OpenOrderRow } from "../types";
import { openOrderCols } from "./columns";
import { InlineOrderbookDrawer } from "./InlineOrderbookDrawer";

export interface OpenOrdersPanelProps {
  dashboard: DashboardResp | null;
  esiSyncBusy: boolean;
  orderStatusMsg: string;
  walletInput: string;
  onWalletInputChange: (value: string) => void;
  onWalletBlur: () => void;
  onRecordWallet: () => void;
  onToggleCorpWallet: (checked: boolean) => void;
  onSyncEsi: () => void;
  onReadOrders: () => void;
  onPasteWalletJournal: () => void;
  onDiagnoseOrders: () => void;
  onSelectItem?: (typeId: number, name?: string) => void;
}

export const OpenOrdersPanel: React.FC<OpenOrdersPanelProps> = ({
  dashboard,
  esiSyncBusy,
  orderStatusMsg,
  walletInput,
  onWalletInputChange,
  onWalletBlur,
  onRecordWallet,
  onToggleCorpWallet,
  onSyncEsi,
  onReadOrders,
  onPasteWalletJournal,
  onDiagnoseOrders,
  onSelectItem,
}) => {
  const { t } = useTranslation();
  const columns = useMemo(() => openOrderCols(t), [t]);
  const [regionFilter, setRegionFilter] = useState("all");
  const [expandedOrderId, setExpandedOrderId] = useState<number | null>(null);

  const allSellOrders = useMemo(() => dashboard?.sell_orders ?? [], [dashboard?.sell_orders]);
  const allBuyOrders = useMemo(() => dashboard?.buy_orders ?? [], [dashboard?.buy_orders]);

  const regionOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const o of [...allSellOrders, ...allBuyOrders]) {
      const label = o.region_name || o.location_name || "Unknown";
      counts.set(label, (counts.get(label) || 0) + 1);
    }
    return [
      { value: "all", label: t("query.openOrders.allRegions", { count: allSellOrders.length + allBuyOrders.length }) },
      ...Array.from(counts.entries()).map(([name, cnt]) => ({
        value: name,
        label: `${name} (${cnt})`,
      })),
    ];
  }, [allSellOrders, allBuyOrders, t]);

  const sellOrders = useMemo(
    () =>
      regionFilter === "all"
        ? allSellOrders
        : allSellOrders.filter((o) => (o.region_name || o.location_name || "Unknown") === regionFilter),
    [allSellOrders, regionFilter]
  );
  const buyOrders = useMemo(
    () =>
      regionFilter === "all"
        ? allBuyOrders
        : allBuyOrders.filter((o) => (o.region_name || o.location_name || "Unknown") === regionFilter),
    [allBuyOrders, regionFilter]
  );

  const expandedOrder: OpenOrderRow | null = useMemo(() => {
    if (expandedOrderId === null) return null;
    return [...sellOrders, ...buyOrders].find((o) => o.order_id === expandedOrderId) ?? null;
  }, [expandedOrderId, sellOrders, buyOrders]);

  const orderStatusText =
    orderStatusMsg ||
    t("query.openOrders.syncAt", {
      time: dashboard?.open_order_summary?.esi_orders_synced_at,
    });

  const handleRowClick = (row: OpenOrderRow) => {
    setExpandedOrderId((prev) => (prev === row.order_id ? null : row.order_id));
  };

  return (
    <RhineCard title={t("query.openOrders.title")} className="h-full ml-1">
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        <div className="flex flex-wrap gap-1 shrink-0">
          <RhineButton
            size="compact"
            variant="primary"
            disabled={esiSyncBusy}
            title={
              dashboard?.open_order_summary?.esi_orders_synced_at
                ? t("query.openOrders.lastSync", {
                    time: dashboard.open_order_summary.esi_orders_synced_at,
                  })
                : t("query.openOrders.syncTooltip")
            }
            onClick={() => void onSyncEsi()}
          >
            {esiSyncBusy ? t("query.openOrders.syncing") : t("query.openOrders.sync")}
          </RhineButton>
          <RhineButton size="compact" onClick={onReadOrders} title={t("query.openOrders.readOrders")}>
            {t("query.openOrders.readOrders")}
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => void onPasteWalletJournal()}
            title={t("query.openOrders.clipboardWallet")}
          >
            {t("query.openOrders.clipboardWallet")}
          </RhineButton>
          <RhineButton
            size="compact"
            icon="star"
            onClick={onDiagnoseOrders}
            title={t("query.openOrders.diagnoseAi")}
          >
            {t("query.openOrders.diagnoseAi")}
          </RhineButton>
        </div>

        {(orderStatusMsg || dashboard?.open_order_summary?.esi_orders_synced_at) && (
          <div
            className="text-[10px] text-[var(--text-secondary)] truncate shrink-0"
            title={orderStatusText}
          >
            {orderStatusText}
          </div>
        )}

        <div className="flex items-center gap-1.5 shrink-0">
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0">
            {t("query.openOrders.wallet")}
          </span>
          <input
            type="text"
            value={walletInput}
            onChange={(e) => onWalletInputChange(e.target.value)}
            onBlur={onWalletBlur}
            onKeyDown={(e) => {
              if (e.key === "Enter") void onRecordWallet();
            }}
            placeholder={t("query.openOrders.walletPlaceholder")}
            title={walletInput || t("query.openOrders.walletPlaceholder")}
            className="flex-1 min-w-0 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] tabular-nums outline-none focus:border-[var(--primary)]"
          />
          <RhineButton
            size="compact"
            onClick={() => void onRecordWallet()}
            title={t("query.openOrders.record")}
          >
            {t("query.openOrders.record")}
          </RhineButton>
        </div>

        <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] shrink-0 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={Boolean(dashboard?.corp_wallet_setting)}
            onChange={(e) => void onToggleCorpWallet(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>{t("query.openOrders.includeCorpWallet")}</span>
        </label>

        {(dashboard?.wallet_personal_balance != null || dashboard?.wallet_corp_balance != null) && (
          <div className="text-[10px] text-[var(--text-secondary)] tabular-nums truncate shrink-0">
            {t("query.openOrders.walletBreakdown", {
              personal: fmtExact(Number(dashboard?.wallet_personal_balance ?? 0)),
              corp: fmtExact(Number(dashboard?.wallet_corp_balance ?? 0)),
            })}
          </div>
        )}

        <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
          <div className="text-[11px] text-[var(--accent-red)] font-medium">
            {t("query.openOrders.sellCount", { count: sellOrders.length })}
          </div>
          {regionOptions.length > 1 && (
            <RhineSelect
              size="xs"
              value={regionFilter}
              onChange={setRegionFilter}
              options={regionOptions}
              className="min-w-[120px] max-w-[180px]"
            />
          )}
        </div>
        <div className="flex-1 min-h-0 flex flex-col gap-1">
          <div className="flex-1 min-h-[80px]">
            <RhineDataTable
              data={sellOrders}
              columns={columns}
              persistKey="open_orders_sell_v2"
              rowHeight={25}
              getRowId={(r) => String(r.order_id)}
              onRowClick={(r) => handleRowClick(r)}
              emptyText={t("query.openOrders.emptySell")}
            />
          </div>

          {expandedOrder && !expandedOrder.is_buy && (
            <InlineOrderbookDrawer
              order={expandedOrder}
              onClose={() => setExpandedOrderId(null)}
              onOpenDetail={onSelectItem}
            />
          )}

          <div className="text-[11px] text-[var(--accent-green)] font-medium shrink-0">
            {t("query.openOrders.buyCount", { count: buyOrders.length })}
          </div>
          <div className="flex-1 min-h-[80px]">
            <RhineDataTable
              data={buyOrders}
              columns={columns}
              persistKey="open_orders_buy_v2"
              rowHeight={25}
              getRowId={(r) => String(r.order_id)}
              onRowClick={(r) => handleRowClick(r)}
              emptyText={t("query.openOrders.emptyBuy")}
            />
          </div>

          {expandedOrder && expandedOrder.is_buy && (
            <InlineOrderbookDrawer
              order={expandedOrder}
              onClose={() => setExpandedOrderId(null)}
              onOpenDetail={onSelectItem}
            />
          )}
        </div>

        <div
          className="text-[10px] text-[var(--text-secondary)] text-right truncate shrink-0"
          title={dashboard?.open_order_summary?.text || ""}
        >
          {dashboard?.open_order_summary?.text || ""}
        </div>
      </div>
    </RhineCard>
  );
};
