/** 缺料采购 Tab：挂买单/拖卖单分组清单、缺料数量与买/卖单切换、缺蓝图提示。 */

import React from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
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
                <span>{t("industry.procurement.buyGroup")}</span>
                <span className="text-[var(--text-secondary)] font-normal">
                  {t("industry.procurement.groupSummary", {
                    count: data.leaf_materials.buy_orders.length,
                    total: fmtIsk(data.leaf_materials.buy_total),
                  })}
                </span>
              </button>
              <RhineButton size="compact" onClick={() => void onCopyLeafList(data.leaf_materials.buy_orders, t("industry.procurement.buyListLabel"))}>
                {t("industry.procurement.copyBuy")}
              </RhineButton>
            </div>
            {showBuyGroup && (
              <div className="divide-y divide-[var(--border)]/60">
                {data.leaf_materials.buy_orders.length === 0 ? (
                  <div className="px-2 py-3 text-[11px] text-[var(--text-secondary)] text-center">{t("industry.procurement.noBuy")}</div>
                ) : (
                  data.leaf_materials.buy_orders.map((m) => (
                    <div key={m.type_id} className="px-2 py-1 flex items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-1.5 min-w-0 flex-1">
                        <ItemIcon typeId={m.type_id} size={16} />
                        <span className="truncate" title={m.name}>{m.name}</span>
                        {m.auto_promoted_sell && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                            title={t("industry.procurement.autoPromotedTip", {
                              reason: m.liquidity_reason || t("industry.procurement.sellLed"),
                            })}
                          >
                            {t("industry.procurement.sellLedBadge")}
                          </span>
                        )}
                        {m.sell_short && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                            title={t("industry.procurement.sellVolumeTip", { volume: fmtNum(m.sell_volume || 0) })}
                          >
                            {t("industry.procurement.bookShort")}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                        <span className={m.to_buy > 0 ? "text-[var(--text-primary)]" : "text-[var(--accent-green)]"}>
                          {m.to_buy > 0 ? fmtNum(Math.ceil(m.to_buy)) : t("industry.procurement.sufficient")}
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
                <span>{t("industry.procurement.sellGroup")}</span>
                <span className="text-[var(--text-secondary)] font-normal">
                  {t("industry.procurement.groupSummary", {
                    count: data.leaf_materials.sell_orders.length,
                    total: fmtIsk(data.leaf_materials.sell_total),
                  })}
                </span>
              </button>
              <RhineButton size="compact" onClick={() => void onCopyLeafList(data.leaf_materials.sell_orders, t("industry.procurement.sellListLabel"))}>
                {t("industry.procurement.copySell")}
              </RhineButton>
            </div>
            {showSellGroup && (
              <div className="divide-y divide-[var(--border)]/60">
                {data.leaf_materials.sell_orders.length === 0 ? (
                  <div className="px-2 py-3 text-[11px] text-[var(--text-secondary)] text-center">{t("industry.procurement.noSell")}</div>
                ) : (
                  data.leaf_materials.sell_orders.map((m) => (
                    <div key={m.type_id} className="px-2 py-1 flex items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-1.5 min-w-0 flex-1">
                        <ItemIcon typeId={m.type_id} size={16} />
                        <span className="truncate" title={m.name}>{m.name}</span>
                        {m.auto_promoted_sell && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                            title={t("industry.procurement.autoPromotedTip", {
                              reason: m.liquidity_reason || t("industry.procurement.sellLed"),
                            })}
                          >
                            {t("industry.procurement.sellLedBadge")}
                          </span>
                        )}
                        {m.sell_short && (
                          <span
                            className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                            title={t("industry.procurement.sellVolumeTip", { volume: fmtNum(m.sell_volume || 0) })}
                          >
                            {t("industry.procurement.bookShort")}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                        <span className={m.to_buy > 0 ? "text-[var(--text-primary)]" : "text-[var(--accent-green)]"}>
                          {m.to_buy > 0 ? fmtNum(Math.ceil(m.to_buy)) : t("industry.procurement.sufficient")}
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
                {t("industry.procurement.missingBlueprints", { count: data.missing_blueprints.length })}
              </div>
              <div className="space-y-0.5 text-[var(--text-secondary)]">
                {data.missing_blueprints.map((bp) => (
                  <div key={bp.type_id} className="flex justify-between">
                    <span className="truncate" title={bp.name}>{bp.name}</span>
                    <span className="tabular-nums shrink-0">{t("industry.procurement.needsRuns", { count: fmtNum(bp.runs_needed) })}</span>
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
