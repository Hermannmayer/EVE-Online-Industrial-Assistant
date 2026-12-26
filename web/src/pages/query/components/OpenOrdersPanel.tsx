/** 看板右栏，展示 ESI 同步、钱包操作、挂单状态与买卖挂单表。 */

import React from "react";
import { RhineButton, RhineCard } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import type { DashboardResp } from "../types";
import { openOrderCols } from "./columns";

export interface OpenOrdersPanelProps {
  dashboard: DashboardResp | null;
  isSyncBusy: boolean;
  esiSyncBusy: boolean;
  orderStatusMsg: string;
  walletInput: string;
  onWalletInputChange: (value: string) => void;
  onWalletBlur: () => void;
  onRecordWallet: () => void;
  onToggleCorpWallet: (checked: boolean) => void;
  onSyncEsi: () => void;
  onRefreshPrices: () => void;
  onReadOrders: () => void;
  onPasteWalletJournal: () => void;
  onDiagnoseOrders: () => void;
}

export const OpenOrdersPanel: React.FC<OpenOrdersPanelProps> = ({
  dashboard,
  isSyncBusy,
  esiSyncBusy,
  orderStatusMsg,
  walletInput,
  onWalletInputChange,
  onWalletBlur,
  onRecordWallet,
  onToggleCorpWallet,
  onSyncEsi,
  onRefreshPrices,
  onReadOrders,
  onPasteWalletJournal,
  onDiagnoseOrders,
}) => {
  const sellOrders = dashboard?.sell_orders ?? [];
  const buyOrders = dashboard?.buy_orders ?? [];

  return (
    <RhineCard title="挂单列表" className="h-full ml-1">
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        <div className="flex flex-wrap gap-1 shrink-0">
          <RhineButton
            size="compact"
            variant="primary"
            disabled={esiSyncBusy}
            title={
              dashboard?.open_order_summary?.esi_orders_synced_at
                ? `上次 ESI 同步：${dashboard.open_order_summary.esi_orders_synced_at}`
                : "从 ESI 同步角色挂单与钱包余额"
            }
            onClick={() => void onSyncEsi()}
          >
            {esiSyncBusy ? "同步中…" : "从 ESI 同步"}
          </RhineButton>
          <RhineButton
            size="compact"
            disabled={isSyncBusy}
            onClick={() => void onRefreshPrices()}
          >
            {isSyncBusy ? "刷新中…" : "刷新行情"}
          </RhineButton>
          <RhineButton size="compact" onClick={onReadOrders}>
            读取订单
          </RhineButton>
          <RhineButton size="compact" onClick={() => void onPasteWalletJournal()}>
            剪贴板余额
          </RhineButton>
          <RhineButton size="compact" icon="star" onClick={onDiagnoseOrders}>
            AI 诊断挂单
          </RhineButton>
        </div>

        {(orderStatusMsg || dashboard?.open_order_summary?.esi_orders_synced_at) && (
          <div className="text-[10px] text-[var(--text-secondary)] truncate shrink-0">
            {orderStatusMsg || `ESI 同步：${dashboard?.open_order_summary?.esi_orders_synced_at}`}
          </div>
        )}

        <div className="flex items-center gap-1.5 shrink-0">
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0">钱包</span>
          <input
            type="text"
            value={walletInput}
            onChange={(e) => onWalletInputChange(e.target.value)}
            onBlur={onWalletBlur}
            onKeyDown={(e) => {
              if (e.key === "Enter") void onRecordWallet();
            }}
            placeholder="当前钱包 ISK"
            className="flex-1 min-w-0 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] tabular-nums outline-none focus:border-[var(--primary)]"
          />
          <RhineButton size="compact" onClick={() => void onRecordWallet()}>
            记录
          </RhineButton>
        </div>

        <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] shrink-0 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={Boolean(dashboard?.corp_wallet_setting)}
            onChange={(e) => void onToggleCorpWallet(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>钱包余额含军团钱包</span>
        </label>

        <div className="flex-1 min-h-0 flex flex-col gap-1">
          <div className="text-[11px] text-[var(--accent-red)] font-medium shrink-0">
            卖单 · {sellOrders.length} 笔
          </div>
          <div className="flex-1 min-h-[80px]">
            <RhineDataTable
              data={sellOrders}
              columns={openOrderCols}
              persistKey="open_orders_sell_v2"
              rowHeight={25}
              getRowId={(r) => String(r.order_id)}
              emptyText="暂无卖单记录"
            />
          </div>

          <div className="text-[11px] text-[var(--accent-green)] font-medium shrink-0">
            买单 · {buyOrders.length} 笔
          </div>
          <div className="flex-1 min-h-[80px]">
            <RhineDataTable
              data={buyOrders}
              columns={openOrderCols}
              persistKey="open_orders_buy_v2"
              rowHeight={25}
              getRowId={(r) => String(r.order_id)}
              emptyText="暂无买单记录"
            />
          </div>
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
