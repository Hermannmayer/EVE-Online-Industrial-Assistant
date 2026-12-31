/**
 * 合同主表区：上下可拖 SplitView（主表 + 下方套利估值/风险拆解与物品明细）。
 */

import React, { type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { copyToClipboard } from "../../../lib/desktop";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { RhineSplitView } from "../../../components/ui/RhineControls";
import type { ToastItem } from "../../../stores/useShellStore";
import { ContractDetailPane } from "./ContractDetailPane";

export interface ContractMainPaneProps {
  tab: "item_exchange" | "auction";
  items: Record<string, unknown>[];
  mainColumns: ColumnDef<Record<string, unknown>, unknown>[];
  detailColumns: ColumnDef<Record<string, unknown>, unknown>[];
  selectedIndex: number | null;
  selectedContract: Record<string, unknown> | null;
  detailItems: Record<string, unknown>[];
  detailSummary: Record<string, unknown> | null;
  detailLoading: boolean;
  verifyingBids: boolean;
  openingInGame: boolean;
  checkedDetailIds: Set<number>;
  setSelectedIndex: Dispatch<SetStateAction<number | null>>;
  setSelectedContract: Dispatch<SetStateAction<Record<string, unknown> | null>>;
  loadDetail: (row: Record<string, unknown>, idx: number) => Promise<void>;
  batchAddWatchlist: (typeIds: number[], contractId?: number) => Promise<void>;
  addContractWholeToWatchlist: (row: Record<string, unknown>) => Promise<void>;
  copySelectedIssuer: (row: Record<string, unknown>) => void;
  handleAskAiContract: (row: Record<string, unknown>) => void;
  verifyAuctionBids: (contractId: number) => Promise<void>;
  openContractInGame: (contractId: number, fallbackIssuer?: string) => Promise<void>;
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
  detailSummary,
  detailLoading,
  verifyingBids,
  openingInGame,
  checkedDetailIds,
  loadDetail,
  batchAddWatchlist,
  addContractWholeToWatchlist,
  copySelectedIssuer,
  handleAskAiContract,
  verifyAuctionBids,
  openContractInGame,
  pushToast,
}) => {
  const { t } = useTranslation();

  return (
    <div className="flex-1 min-h-0 px-3 pb-2">
      <RhineSplitView
        direction="vertical"
        initialRatio={0.58}
        persistKey={`contract_tab_split_${tab}_v4`}
        first={
          <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)]">
            <RhineDataTable
              data={items}
              columns={mainColumns}
              persistKey={`contract_${tab}_v4`}
              rowHeight={30}
              selectedIndex={selectedIndex}
              getRowId={(r) => String(r.contract_id ?? "")}
              emptyText={t("contract.main.empty")}
              onRowClick={(row, idx) => void loadDetail(row, idx)}
              onRowDoubleClick={(row) => copySelectedIssuer(row)}
              getContextMenu={(row) => [
                {
                  label: t("contract.main.openInGame"),
                  onClick: () => void openContractInGame(Number(row.contract_id ?? 0), String(row.issuer_name ?? "")),
                },
                { label: t("contract.main.viewItems"), onClick: () => void loadDetail(row, items.indexOf(row)) },
                ...(tab === "auction"
                  ? [{ label: t("contract.main.verifyBids"), onClick: () => void verifyAuctionBids(Number(row.contract_id ?? 0)) }]
                  : []),
                { label: t("contract.main.copyIssuer"), onClick: () => copySelectedIssuer(row) },
                { label: t("contract.main.copyContractId"), onClick: () => void copyToClipboard(String(row.contract_id ?? "")) },
                {
                  label: t("contract.main.copyItemList"),
                  onClick: () => {
                    if (!detailItems.length || Number(selectedContract?.contract_id ?? 0) !== Number(row.contract_id ?? 0)) {
                      pushToast(t("contract.toast.notice"), t("contract.toast.selectForItems"), "info");
                      return;
                    }
                    const txt = detailItems
                      .map((d) => `${d.zh_name || d.en_name || d.type_id}\tx${d.quantity ?? 1}${d.unit_price ? `\t${Number(d.unit_price).toLocaleString("zh-CN")}` : ""}`)
                      .join("\n");
                    void copyToClipboard(txt);
                    pushToast(t("contract.toast.itemListCopied"), t("contract.toast.itemListCopiedMessage", { count: detailItems.length }), "success");
                  },
                },
                { separator: true, label: "" },
                { label: t("contract.main.addWholeToWatchlist"), onClick: () => void addContractWholeToWatchlist(row) },
                { label: t("contract.main.aiAudit"), onClick: () => handleAskAiContract(row) },
              ]}
            />
          </div>
        }
        second={
          <ContractDetailPane
            tab={tab}
            selectedContract={selectedContract}
            detailSummary={detailSummary}
            checkedDetailIds={checkedDetailIds}
            detailItems={detailItems}
            detailLoading={detailLoading}
            verifyingBids={verifyingBids}
            openingInGame={openingInGame}
            detailColumns={detailColumns}
            batchAddWatchlist={batchAddWatchlist}
            copySelectedIssuer={copySelectedIssuer}
            handleAskAiContract={handleAskAiContract}
            verifyAuctionBids={verifyAuctionBids}
            openContractInGame={openContractInGame}
          />
        }
      />
    </div>
  );
};
