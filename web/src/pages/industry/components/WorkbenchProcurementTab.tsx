/** 缺料采购 Tab：挂买单/拖卖单分组清单、缺料数量与买/卖单切换、缺蓝图提示。 */

import React from "react";
import { fmtIsk, fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import type { DecisionTreeResponse, LeafMaterial } from "../types";
import { OrderTypeBadge } from "./OrderTypeBadge";

export interface WorkbenchProcurementTabProps {
  data: DecisionTreeResponse | null;
  showBuyGroup: boolean;
  showSellGroup: boolean;
  onToggleBuyGroup: () => void;
  onToggleSellGroup: () => void;
  onCopyLeafList: (items: LeafMaterial[], label: string) => void;
  onToggleOrderType: (
    e: React.MouseEvent,
    typeId: number,
    curType: "buy" | "sell",
    isOverride: boolean
  ) => void;
}

export const WorkbenchProcurementTab: React.FC<WorkbenchProcurementTabProps> = ({
  data,
  showBuyGroup,
  showSellGroup,
  onToggleBuyGroup,
  onToggleSellGroup,
  onCopyLeafList,
  onToggleOrderType,
}) => {
  return (
    <div className="p-2 space-y-2.5">
      {data && (
        <>
          {/* 挂买单 */}
          <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
            <div className="px-2 py-1.5 bg-[var(--bg-dark)] flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={onToggleBuyGroup}
                className="text-[11px] font-medium text-sky-400 flex items-center gap-1"
              >
                <span>{showBuyGroup ? "▾" : "▸"}</span>
                <span>挂买单（大宗原料）</span>
                <span className="text-[var(--text-secondary)] font-normal">
                  {data.leaf_materials.buy_orders.length} 项 · {fmtIsk(data.leaf_materials.buy_total)}
                </span>
              </button>
              <RhineButton size="compact" onClick={() => void onCopyLeafList(data.leaf_materials.buy_orders, "买单清单")}>
                复制买单
              </RhineButton>
            </div>
            {showBuyGroup && (
              <div className="divide-y divide-[var(--border)]/60">
                {data.leaf_materials.buy_orders.length === 0 ? (
                  <div className="px-2 py-3 text-[11px] text-[var(--text-secondary)] text-center">无买单材料</div>
                ) : (
                  data.leaf_materials.buy_orders.map((m) => (
                    <div key={m.type_id} className="px-2 py-1 flex items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-1.5 min-w-0 flex-1">
                        <ItemIcon typeId={m.type_id} size={16} />
                        <span className="truncate" title={m.name}>{m.name}</span>
                        {m.auto_promoted_sell && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                            title={`${m.liquidity_reason || "卖单主导"}，已自动改按卖单计价`}
                          >
                            卖单主导
                          </span>
                        )}
                        {m.sell_short && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                            title={`市场卖单挂量仅 ${fmtNum(m.sell_volume || 0)}`}
                          >
                            盘口不足
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                        <span className={m.to_buy > 0 ? "text-[var(--text-primary)]" : "text-[var(--accent-green)]"}>
                          {m.to_buy > 0 ? fmtNum(Math.ceil(m.to_buy)) : "已足"}
                        </span>
                        <OrderTypeBadge
                          orderType={m.order_type}
                          isOverride={m.is_override}
                          onClick={(e) => void onToggleOrderType(e, m.type_id, m.order_type, m.is_override)}
                        />
                        <span className="w-[62px] text-right text-[var(--text-secondary)]">{fmtIsk(m.total)}</span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* 拖卖单 */}
          <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
            <div className="px-2 py-1.5 bg-[var(--bg-dark)] flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={onToggleSellGroup}
                className="text-[11px] font-medium text-amber-400 flex items-center gap-1"
              >
                <span>{showSellGroup ? "▾" : "▸"}</span>
                <span>拖卖单（非标/组件）</span>
                <span className="text-[var(--text-secondary)] font-normal">
                  {data.leaf_materials.sell_orders.length} 项 · {fmtIsk(data.leaf_materials.sell_total)}
                </span>
              </button>
              <RhineButton size="compact" onClick={() => void onCopyLeafList(data.leaf_materials.sell_orders, "卖单 Multibuy")}>
                复制卖单
              </RhineButton>
            </div>
            {showSellGroup && (
              <div className="divide-y divide-[var(--border)]/60">
                {data.leaf_materials.sell_orders.length === 0 ? (
                  <div className="px-2 py-3 text-[11px] text-[var(--text-secondary)] text-center">无卖单材料</div>
                ) : (
                  data.leaf_materials.sell_orders.map((m) => (
                    <div key={m.type_id} className="px-2 py-1 flex items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-1.5 min-w-0 flex-1">
                        <ItemIcon typeId={m.type_id} size={16} />
                        <span className="truncate" title={m.name}>{m.name}</span>
                        {m.auto_promoted_sell && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                            title={`${m.liquidity_reason || "卖单主导"}，已自动改按卖单计价`}
                          >
                            卖单主导
                          </span>
                        )}
                        {m.sell_short && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                            title={`市场卖单挂量仅 ${fmtNum(m.sell_volume || 0)}`}
                          >
                            盘口不足
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                        <span className={m.to_buy > 0 ? "text-[var(--text-primary)]" : "text-[var(--accent-green)]"}>
                          {m.to_buy > 0 ? fmtNum(Math.ceil(m.to_buy)) : "已足"}
                        </span>
                        <OrderTypeBadge
                          orderType={m.order_type}
                          isOverride={m.is_override}
                          onClick={(e) => void onToggleOrderType(e, m.type_id, m.order_type, m.is_override)}
                        />
                        <span className="w-[62px] text-right text-[var(--text-secondary)]">{fmtIsk(m.total)}</span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* 缺蓝图提示 */}
          {data.missing_blueprints.length > 0 && (
            <div className="p-2 border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 rounded-[2px] text-[11px]">
              <div className="font-medium text-[var(--accent-yellow)] mb-1">
                缺少蓝图（{data.missing_blueprints.length} 项自制组件）
              </div>
              <div className="space-y-0.5 text-[var(--text-secondary)]">
                {data.missing_blueprints.map((bp) => (
                  <div key={bp.type_id} className="flex justify-between">
                    <span className="truncate">{bp.name}</span>
                    <span className="tabular-nums shrink-0">需 {fmtNum(bp.runs_needed)} 流程</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
