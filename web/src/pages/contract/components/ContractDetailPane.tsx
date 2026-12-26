/**
 * 合同物品明细区块：标题栏、批量关注按钮与 13 列明细表。
 */

import React from "react";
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
  return (
    <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)] flex flex-col min-h-0">
      <div className="flex items-center justify-between gap-2 px-2.5 h-[28px] border-b border-[var(--border)] bg-[var(--bg-surface-light)]/55 shrink-0">
        <span className="text-[11px] font-semibold text-[var(--text-secondary)] truncate">
          {selectedContract
            ? `合同物品 · #${String(selectedContract.contract_id)}（单价按合同星域计价，缺价回落 Jita）`
            : "合同物品（选中上方合同查看；单价按该星域市价，缺价回落 Jita）"}
        </span>
        <div className="flex items-center gap-1.5 shrink-0">
          {checkedDetailIds.size > 0 && (
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => void batchAddWatchlist(Array.from(checkedDetailIds))}
            >
              关注已勾 ({checkedDetailIds.size})
            </RhineButton>
          )}
          {detailItems.length > 0 && (
            <RhineButton
              size="compact"
              onClick={() => void batchAddWatchlist(detailItems.map((d) => Number(d.type_id ?? 0)))}
            >
              整单关注 ({detailItems.length})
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
                ? "正在读取物品明细..."
                : "该合同暂无缓存物品明细"
              : "请选择一份合同以查看物品明细"
          }
          getContextMenu={(row) => {
            const tid = Number(row.type_id ?? 0);
            const batchIds = checkedDetailIds.size > 0 ? Array.from(checkedDetailIds) : tid ? [tid] : [];
            return [
              { label: "复制物品名", onClick: () => void copyToClipboard(formatBlueprintGameName(String(row.zh_name || row.name || tid))) },
              { label: "复制 Type ID", onClick: () => void copyToClipboard(String(tid)) },
              { separator: true, label: "" },
              {
                label: checkedDetailIds.size > 0 ? `批量加入关注列表 (${checkedDetailIds.size} 项)` : "加入关注列表",
                onClick: () => void batchAddWatchlist(batchIds),
              },
            ];
          }}
        />
      </div>
    </div>
  );
};
