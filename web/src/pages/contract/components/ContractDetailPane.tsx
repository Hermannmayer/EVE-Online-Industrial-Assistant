/**
 * 合同物品明细区块：标题栏、批量关注按钮与 13 列明细表。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { copyToClipboard, formatBlueprintGameName } from "../../../lib/desktop";
import { RhineButton } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";

export interface ContractDetailPaneProps {
  selectedContract: Record<string, unknown> | null;
  checkedDetailIds: Set<number>;
  detailItems: Record<string, unknown>[];
  detailLoading: boolean;
  detailColumns: ColumnDef<Record<string, unknown>, unknown>[];
  batchAddWatchlist: (typeIds: number[], contractId?: number) => Promise<void>;
}

export const ContractDetailPane: React.FC<ContractDetailPaneProps> = ({
  selectedContract,
  checkedDetailIds,
  detailItems,
  detailLoading,
  detailColumns,
  batchAddWatchlist,
}) => {
  const { t } = useTranslation();

  return (
    <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)] flex flex-col min-h-0">
      <div className="flex items-center justify-between gap-2 px-2.5 h-[28px] border-b border-[var(--border)] bg-[var(--bg-surface-light)]/55 shrink-0">
        <span className="text-[11px] font-semibold text-[var(--text-secondary)] truncate">
          {selectedContract
            ? t("contract.detail.titleSelected", { id: String(selectedContract.contract_id) })
            : t("contract.detail.titleUnselected")}
        </span>
        <div className="flex items-center gap-1.5 shrink-0">
          {checkedDetailIds.size > 0 && (
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => void batchAddWatchlist(Array.from(checkedDetailIds))}
            >
              {t("contract.detail.watchChecked", { count: checkedDetailIds.size })}
            </RhineButton>
          )}
          {detailItems.length > 0 && (
            <RhineButton
              size="compact"
              onClick={() => void batchAddWatchlist(detailItems.map((d) => Number(d.type_id ?? 0)))}
            >
              {t("contract.detail.watchWhole", { count: detailItems.length })}
            </RhineButton>
          )}
        </div>
      </div>
      <div className="flex-1 min-h-0">
        <RhineDataTable
          data={detailItems}
          columns={detailColumns}
          persistKey="contract_items_detail_v3"
          rowHeight={26}
          emptyText={
            selectedContract
              ? detailLoading
                ? t("contract.detail.loading")
                : t("contract.detail.empty")
              : t("contract.detail.selectPrompt")
          }
          getContextMenu={(row) => {
            const tid = Number(row.type_id ?? 0);
            const batchIds = checkedDetailIds.size > 0 ? Array.from(checkedDetailIds) : tid ? [tid] : [];
            return [
              { label: t("contract.detail.copyItemName"), onClick: () => void copyToClipboard(formatBlueprintGameName(String(row.zh_name || row.name || tid))) },
              { label: t("contract.detail.copyTypeId"), onClick: () => void copyToClipboard(String(tid)) },
              { separator: true, label: "" },
              {
                label: checkedDetailIds.size > 0
                  ? t("contract.detail.batchAddToWatchlist", { count: checkedDetailIds.size })
                  : t("contract.detail.addToWatchlist"),
                onClick: () => void batchAddWatchlist(batchIds),
              },
            ];
          }}
        />
      </div>
    </div>
  );
};
