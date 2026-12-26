/** 估价页底部总计栏：体积/精炼/卖买均价汇总、复制合计、目标机库选择与入库入口。 */

import React from "react";
import { RhineButton } from "../../../components/ui/RhineControls";
import { fmtExact } from "../format";
import type { EstimateTotals, HangarOption } from "../types";

export interface EstimateTotalsBarProps {
  rowsCount: number;
  matchedCount: number;
  selectedCount: number;
  displayTotals: EstimateTotals;
  hangars: HangarOption[];
  targetHangarId: number;
  onTargetHangarChange: (hangarId: number) => void;
  onCopyTotal: (mode: "sell" | "buy") => void;
  onOpenHangarModal: () => void;
}

export function EstimateTotalsBar({
  rowsCount,
  matchedCount,
  selectedCount,
  displayTotals,
  hangars,
  targetHangarId,
  onTargetHangarChange,
  onCopyTotal,
  onOpenHangarModal,
}: EstimateTotalsBarProps) {
  return (
    <div className="shrink-0 px-3 py-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between gap-4 flex-wrap rhine-frame">
      <div className="flex flex-col gap-0.5 min-w-[140px]">
        <span className="text-[11px] text-[var(--text-secondary)]">
          体积（精炼前）
          {selectedCount > 0 && selectedCount < matchedCount ? ` · 已选 ${selectedCount}/${matchedCount}` : ""}
        </span>
        <span className="text-[18px] font-semibold text-[var(--text-primary)] tabular-nums leading-tight">
          {rowsCount > 0 ? `${fmtExact(displayTotals.volume)} m³` : "—"}
        </span>
        {displayTotals.refine > 0 && (
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            精炼合计：<b className="text-[var(--primary)]">{fmtExact(displayTotals.refine)}</b>
          </span>
        )}
      </div>

      <div className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5 items-baseline tabular-nums">
        <span className="text-[11px] text-[var(--text-secondary)]">卖价合计</span>
        <span className="text-[15px] font-semibold text-[var(--accent-green)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.sell) : "—"}
        </span>
        <span className="text-[11px] text-[var(--text-secondary)]">买价合计</span>
        <span className="text-[15px] font-semibold text-[var(--accent-red)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.buy) : "—"}
        </span>
        <span className="text-[11px] text-[var(--text-secondary)]">买卖均价</span>
        <span className="text-[15px] font-semibold text-[var(--text-primary)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.avg) : "—"}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 items-center">
        <RhineButton
          className="w-[128px]"
          disabled={rowsCount === 0}
          onClick={() => onCopyTotal("sell")}
        >
          卖价到剪贴板
        </RhineButton>
        <RhineButton
          className="w-[128px]"
          disabled={rowsCount === 0}
          onClick={() => onCopyTotal("buy")}
        >
          买价到剪贴板
        </RhineButton>

        <div className="w-[128px] flex items-center gap-1 min-w-0">
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0">机库</span>
          <select
            value={targetHangarId}
            onChange={(e) => onTargetHangarChange(Number(e.target.value))}
            className="flex-1 min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        </div>
        <RhineButton
          className="w-[128px]"
          variant="primary"
          disabled={selectedCount === 0}
          onClick={onOpenHangarModal}
        >
          添加到机库
        </RhineButton>
      </div>
    </div>
  );
}
