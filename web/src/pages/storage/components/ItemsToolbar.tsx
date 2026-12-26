/**
 * 机库管理工具栏：库存导入入口、规划缺口入口与售卖总估值汇总条。
 */

import React from "react";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { fmtNum } from "../../../lib/api";
import {
  PRICE_UNRELIABLE_TIP,
  type ImportMode,
  type InventoryTotals,
} from "../types";

export interface ItemsToolbarProps {
  itemsLoading: boolean;
  itemTotals: InventoryTotals;
  onOpenImport: (mode: ImportMode) => void;
  onOpenWalletImport: () => void;
  onOpenCoverage: () => void;
}

export const ItemsToolbar: React.FC<ItemsToolbarProps> = ({
  itemsLoading,
  itemTotals,
  onOpenImport,
  onOpenWalletImport,
  onOpenCoverage,
}) => {
  return (
    <>
      <div className="shrink-0 flex items-center gap-2 flex-wrap">
        <RhineButton variant="primary" onClick={() => onOpenImport("full")}>
          库存修正
        </RhineButton>
        <RhineButton
          onClick={() => onOpenImport("incremental")}
          title="读取剪贴板（游戏内复制物品 Ctrl+C），按增量累加的方式加入当前机库（只增不减）"
        >
          增量粘贴
        </RhineButton>
        <RhineButton
          onClick={onOpenWalletImport}
          title="在游戏「钱包 → 交易记录」里 Ctrl+A/C 复制后点这里：把负 ISK 的买入行按单价（成本）入到指定机库"
        >
          从钱包交易记录粘贴
        </RhineButton>
        <RhineButton onClick={onOpenCoverage}>
          查看规划缺失材料
        </RhineButton>
        <div className="flex-1" />
        <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-secondary)] tabular-nums">
          {itemsLoading ? "加载中..." : `共 ${itemTotals.item_count} 项`}
        </span>
      </div>

      {/* 售卖总估值汇总条 */}
      <div className="shrink-0 flex items-center justify-between gap-3 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
        <div className="flex items-center gap-3 flex-wrap">
          <span
            style={{ fontSize: "var(--fs-md)" }}
            className="font-bold text-[var(--primary)] tabular-nums"
          >
            按卖单价格: {fmtNum(itemTotals.sell_total_value, 0)} ISK
          </span>
          {itemTotals.unreliable_count > 0 && (
            <RhineBadge tone="yellow" className="tabular-nums">
              <span title={PRICE_UNRELIABLE_TIP}>
                ⚠ {itemTotals.unreliable_count} 项市价不可信，{fmtNum(itemTotals.unreliable_value, 0)} ISK 未计入
              </span>
            </RhineBadge>
          )}
        </div>
        <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-secondary)] tabular-nums">
          账面总成本：<b className="text-[var(--text-bright)]">{fmtNum(itemTotals.book_total_cost, 0)} ISK</b>
        </span>
      </div>
    </>
  );
};
