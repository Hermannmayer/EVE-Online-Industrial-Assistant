/** 详情页左下区域，展示精炼参数与精炼产物、价格和收益。 */

import React, { useMemo } from "react";
import { RhineCard } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { fmtExact } from "../format";
import type { RefineResp } from "../types";
import { createRefineCols } from "./columns";

export interface RefinePanelProps {
  refineChar: string;
  refineQty: number;
  refineFacility: boolean;
  refineEffInput: string;
  refineData: RefineResp | null;
  onRefineCharChange: (value: string) => void;
  onRefineQtyChange: (raw: string) => void;
  onRefineFacilityChange: (value: string) => void;
  onRefineEffInputChange: (value: string) => void;
}

export const RefinePanel: React.FC<RefinePanelProps> = ({
  refineChar,
  refineQty,
  refineFacility,
  refineEffInput,
  refineData,
  onRefineCharChange,
  onRefineQtyChange,
  onRefineFacilityChange,
  onRefineEffInputChange,
}) => {
  const refineCols = useMemo(() => createRefineCols(refineData), [refineData]);

  return (
    <RhineCard title="精炼产物、价格" className="h-full mr-1 mt-1">
      <div className="flex flex-col h-full p-2 gap-1.5 text-[11px] min-h-0">
        <div className="grid grid-cols-[auto_1fr_auto_68px] gap-1.5 items-center shrink-0">
          <span className="text-[var(--text-secondary)]">人物</span>
          <select
            value={refineChar}
            onChange={(e) => onRefineCharChange(e.target.value)}
            className="min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
          >
            {(refineData?.char_names ?? []).length === 0 ? (
              <option value="">默认</option>
            ) : (
              (refineData?.char_names ?? []).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))
            )}
          </select>
          <span className="text-[var(--text-secondary)]">数量</span>
          <input
            type="number"
            min={1}
            max={1000000}
            value={refineQty}
            onChange={(e) => onRefineQtyChange(e.target.value)}
            className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] tabular-nums"
          />
        </div>

        <div className="grid grid-cols-[auto_1fr_auto_54px] gap-1.5 items-center shrink-0">
          <span className="text-[var(--text-secondary)]">站点</span>
          <select
            value={refineFacility ? "player" : "npc"}
            onChange={(e) => onRefineFacilityChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
          >
            <option value="npc">NPC 空间站</option>
            <option value="player">玩家设施</option>
          </select>
          <span className="text-[var(--text-secondary)]">产率%</span>
          <input
            type="text"
            placeholder="自动"
            value={refineEffInput}
            onChange={(e) => onRefineEffInputChange(e.target.value)}
            className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] tabular-nums"
          />
        </div>

        <div className="flex-1 min-h-0">
          <RhineDataTable
            data={refineData?.outputs ?? []}
            columns={refineCols}
            rowHeight={26}
            emptyText="该物品不可精炼"
          />
        </div>

        <div className="text-[11px] text-[var(--text-secondary)] truncate shrink-0">
          {refineData?.ore_note || (refineData?.refinable ? `产率 ${refineData.yield_pct.toFixed(2)}%` : "")}
        </div>

        <div className="border-t border-[var(--border)] pt-1 grid grid-cols-2 gap-x-2 gap-y-0.5 text-[11px] tabular-nums shrink-0">
          <span className="text-[var(--text-secondary)]">
            产出 <b className="text-[var(--text-primary)]">{fmtExact(refineData?.total_output_value)}</b>
          </span>
          <span className="text-[var(--text-secondary)] text-right">
            投入 <b className="text-[var(--text-primary)]">{fmtExact(refineData?.input_value)}</b>
          </span>
          <span className="text-[var(--text-secondary)]">
            利润{" "}
            <b
              className={
                (refineData?.total_profit ?? 0) >= 0
                  ? "text-[var(--accent-green)]"
                  : "text-[var(--accent-red)]"
              }
            >
              {fmtExact(refineData?.total_profit)}
            </b>
          </span>
          <span className="text-[var(--text-secondary)] text-right">
            利润率{" "}
            <b
              className={
                (refineData?.margin_pct ?? 0) >= 0
                  ? "text-[var(--accent-green)]"
                  : "text-[var(--accent-red)]"
              }
            >
              {refineData?.refinable ? `${refineData.margin_pct.toFixed(1)}%` : "—"}
            </b>
          </span>
        </div>
      </div>
    </RhineCard>
  );
};
