/**
 * 合同主表区：运输 Tab 单表，其余 Tab 为可拖 SplitView（上半区主表 + 下半区物品明细）。
 */

import React, { type Dispatch, type SetStateAction } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { copyToClipboard } from "../../../lib/desktop";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { RhineSplitView } from "../../../components/ui/RhineControls";
import type { ToastItem } from "../../../stores/useShellStore";
import { ContractDetailPane } from "./ContractDetailPane";
import type { ContractTabKey } from "../types";

export interface ContractMainPaneProps {
  tab: ContractTabKey;
  items: Record<string, unknown>[];
  mainColumns: ColumnDef<Record<string, unknown>, unknown>[];
  detailColumns: ColumnDef<Record<string, unknown>, unknown>[];
  selectedIndex: number | null;
  selectedContract: Record<string, unknown> | null;
  detailItems: Record<string, unknown>[];
  detailLoading: boolean;
  checkedDetailIds: Set<number>;
  setSelectedIndex: Dispatch<SetStateAction<number | null>>;
  setSelectedContract: Dispatch<SetStateAction<Record<string, unknown> | null>>;
  loadDetail: (row: Record<string, unknown>, idx: number) => Promise<void>;
  batchAddWatchlist: (typeIds: number[], contractId?: number) => Promise<void>;
  addContractWholeToWatchlist: (row: Record<string, unknown>) => Promise<void>;
  copySelectedIssuer: (row: Record<string, unknown>) => void;
  handleAskAiContract: (row: Record<string, unknown>) => void;
  pushToast: (title: string, message: string, level?: ToastItem["level"]) => void;
}

export const ContractMainPane: React.FC<ContractMainPaneProps> = ({
  tab,
  items,
  mainColumns,
  detailColumns,
  selectedIndex,
  selectedContract,
  detailItems,
  detailLoading,
  checkedDetailIds,
  setSelectedIndex,
  setSelectedContract,
  loadDetail,
  batchAddWatchlist,
  addContractWholeToWatchlist,
  copySelectedIssuer,
  handleAskAiContract,
  pushToast,
}) => {
  return (
    <div className="flex-1 min-h-0 px-3 pb-2">
      {tab === "courier" ? (
        <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)]">
          <RhineDataTable
            data={items}
            columns={mainColumns}
            persistKey="contract_courier_v3"
            rowHeight={26}
            selectedIndex={selectedIndex}
            getRowId={(r) => String(r.contract_id ?? "")}
            emptyText="本地尚无匹配的运输合同缓存"
            onRowClick={(row, idx) => {
              setSelectedIndex(idx);
              setSelectedContract(row);
            }}
            onRowDoubleClick={(row) => copySelectedIssuer(row)}
            getContextMenu={(row) => [
              { label: "复制发布者", onClick: () => copySelectedIssuer(row) },
              { label: "复制合同 ID", onClick: () => void copyToClipboard(String(row.contract_id ?? "")) },
              { separator: true, label: "" },
              { label: "AI 防骗与利润审计", onClick: () => handleAskAiContract(row) },
            ]}
          />
        </div>
      ) : (
        <RhineSplitView
          direction="vertical"
          initialRatio={0.6}
          persistKey={`contract_tab_split_${tab}`}
          first={
            <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)]">
              <RhineDataTable
                data={items}
                columns={mainColumns}
                persistKey={`contract_${tab}_v3`}
                rowHeight={26}
                selectedIndex={selectedIndex}
                getRowId={(r) => String(r.contract_id ?? "")}
                emptyText="本地尚无匹配条件的合同缓存"
                onRowClick={(row, idx) => void loadDetail(row, idx)}
                onRowDoubleClick={(row) => copySelectedIssuer(row)}
                getContextMenu={(row) => [
                  { label: "查看物品明细", onClick: () => void loadDetail(row, items.indexOf(row)) },
                  { label: "复制发布者", onClick: () => copySelectedIssuer(row) },
                  { label: "复制合同 ID", onClick: () => void copyToClipboard(String(row.contract_id ?? "")) },
                  {
                    label: "复制物品列表",
                    onClick: () => {
                      if (!detailItems.length || Number(selectedContract?.contract_id ?? 0) !== Number(row.contract_id ?? 0)) {
                        pushToast("提示", "请先点击合同加载物品明细", "info");
                        return;
                      }
                      const txt = detailItems
                        .map((d) => `${d.zh_name || d.en_name || d.type_id}\tx${d.quantity ?? 1}${d.unit_price ? `\t${Number(d.unit_price).toLocaleString("zh-CN")}` : ""}`)
                        .join("\n");
                      void copyToClipboard(txt);
                      pushToast("已复制物品列表", `共 ${detailItems.length} 项`, "success");
                    },
                  },
                  { separator: true, label: "" },
                  { label: "整单物品加入关注列表", onClick: () => void addContractWholeToWatchlist(row) },
                  { label: "AI 防骗与利润审计", onClick: () => handleAskAiContract(row) },
                ]}
              />
            </div>
          }
          second={
            <ContractDetailPane
              selectedContract={selectedContract}
              checkedDetailIds={checkedDetailIds}
              detailItems={detailItems}
              detailLoading={detailLoading}
              detailColumns={detailColumns}
              batchAddWatchlist={batchAddWatchlist}
            />
          }
        />
      )}
    </div>
  );
};
