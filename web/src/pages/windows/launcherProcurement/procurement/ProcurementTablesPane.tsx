/**
 * ProcurementWindow 的采购主视图：缺蓝图表、买单/卖单表与库存已备足表。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineButton, RhineCard, RhineSplitView } from "../../../../components/ui/RhineControls";
import { ItemIcon } from "../../../../components/ui/RhineIcon";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import { useTableVirtualizer } from "../../../../components/table/useTableVirtualizer";
import type { TableContextItem } from "../../../../components/table/RhineDataTable";
import { copyToClipboard, formatBlueprintGameName } from "../../../../lib/desktop";
import { fmtNum } from "../../../../lib/api";
import type { MissingBlueprintRow, ProcurementRow } from "../types";
import { fmtExact } from "./helpers";

export interface ProcurementTablesPaneProps {
  procTab: "buy" | "sell" | "blueprints";
  buyOrderRows: ProcurementRow[];
  sellOrderRows: ProcurementRow[];
  missingBlueprints: MissingBlueprintRow[];
  buyOrderTotal: number;
  sellOrderTotal: number;
  buyOrderVol: number;
  sellOrderVol: number;
  inStock: ProcurementRow[];
  columns: ColumnDef<ProcurementRow, unknown>[];
  flashHint: (msg: string) => void;
  handleDoubleClickCell: (row: ProcurementRow, colId: string) => Promise<void>;
  clearItemOrderOverride: (row: ProcurementRow) => Promise<void>;
  toggleItemOrderType: (row: ProcurementRow) => Promise<void>;
  buildMenu: (row: ProcurementRow, editable: boolean) => TableContextItem<ProcurementRow>[];
}

export const ProcurementTablesPane: React.FC<ProcurementTablesPaneProps> = ({
  procTab,
  buyOrderRows,
  sellOrderRows,
  missingBlueprints,
  buyOrderTotal,
  sellOrderTotal,
  buyOrderVol,
  sellOrderVol,
  inStock,
  columns,
  flashHint,
  handleDoubleClickCell,
  clearItemOrderOverride,
  toggleItemOrderType,
  buildMenu,
}) => {
  const { t } = useTranslation();
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(missingBlueprints.length, { estimateSize: 34 });
  return (
    <div className="flex-1 min-h-0">
      <RhineSplitView
        direction="vertical"
        initialRatio={0.68}
        first={
          procTab === "blueprints" ? (
            <RhineCard
              title={t("windows.procurement.table.missingTitle", { count: missingBlueprints.length })}
              className="h-full"
              rhineFrame
            >
              {missingBlueprints.length === 0 ? (
                <div className="py-12 text-center text-[12px] text-[var(--text-secondary)]">
                  {t("windows.procurement.table.noMissing")}
                </div>
              ) : (
                <div ref={scrollRef} className="h-full overflow-auto">
                  <table className="w-full text-left border-collapse text-[12px]">
                    <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                      <tr>
                        <th className="px-2.5 py-1.5 font-medium">
                          {t("windows.procurement.table.blueprintName")}
                        </th>
                        <th className="px-2 py-1.5 font-medium text-right w-16">
                          {t("windows.procurement.table.runsNeeded")}
                        </th>
                        <th className="px-2 py-1.5 font-medium text-right w-16">
                          {t("windows.procurement.table.runsOwned")}
                        </th>
                        <th className="px-2 py-1.5 font-medium text-right w-16">
                          {t("windows.procurement.table.runsShort")}
                        </th>
                        <th className="px-2 py-1.5 font-medium text-center w-16">
                          {t("windows.common.column.action")}
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]/60">
                      {topPad > 0 && (
                        <tr aria-hidden="true">
                          <td colSpan={5} style={{ height: topPad, padding: 0, border: 0 }} />
                        </tr>
                      )}
                      {indices.map((i) => {
                        const bp = missingBlueprints[i];
                        const rawName = bp.blueprint_name || bp.name || bp.product_name || `#${bp.blueprint_type_id ?? i}`;
                        const gameName = formatBlueprintGameName(rawName);
                        return (
                          <tr
                            key={bp.blueprint_type_id ?? i}
                            onDoubleClick={() => {
                              void copyToClipboard(gameName);
                              flashHint(t("windows.procurement.toast.copiedBlueprint", { name: gameName }));
                            }}
                            title={t("windows.procurement.table.copyBlueprintHint")}
                            className="hover:bg-[var(--bg-hover)]/50 cursor-pointer"
                          >
                            <td className="px-2.5 py-1.5 max-w-0">
                              <div className="flex items-center gap-2 min-w-0">
                                <ItemIcon typeId={bp.blueprint_type_id ?? bp.type_id ?? 0} size={18} />
                                <span className="truncate text-[var(--text-bright)]">{gameName}</span>
                              </div>
                            </td>
                            <td className="px-2 py-1.5 text-right tabular-nums text-[var(--text-secondary)]">
                              {fmtNum(bp.need ?? 0)}
                            </td>
                            <td className="px-2 py-1.5 text-right tabular-nums text-[var(--text-secondary)]">
                              {fmtNum(bp.owned ?? 0)}
                            </td>
                            <td className="px-2 py-1.5 text-right tabular-nums text-[var(--accent-red)] font-semibold">
                              {fmtNum(bp.missing ?? 0)}
                            </td>
                            <td className="px-2 py-1.5 text-center">
                              <RhineButton
                                size="compact"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void copyToClipboard(gameName);
                                  flashHint(t("windows.procurement.toast.copiedBlueprint", { name: gameName }));
                                }}
                              >
                                {t("windows.common.copy")}
                              </RhineButton>
                            </td>
                          </tr>
                        );
                      })}
                      {bottomPad > 0 && (
                        <tr aria-hidden="true">
                          <td colSpan={5} style={{ height: bottomPad, padding: 0, border: 0 }} />
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </RhineCard>
          ) : (
            <RhineCard
              title={t("windows.procurement.table.orderCardTitle", {
                label:
                  procTab === "buy"
                    ? t("windows.procurement.table.buyCardTitle")
                    : t("windows.procurement.table.sellCardTitle"),
                count: (procTab === "buy" ? buyOrderRows : sellOrderRows).length,
                total: fmtExact(procTab === "buy" ? buyOrderTotal : sellOrderTotal, 2),
                volume: fmtNum(procTab === "buy" ? buyOrderVol : sellOrderVol, 1),
              })}
              className="h-full"
              rhineFrame
            >
              <RhineDataTable
                data={procTab === "buy" ? buyOrderRows : sellOrderRows}
                columns={columns}
                persistKey={procTab === "buy" ? "proc_buy_orders_v3" : "proc_sell_orders_v3"}
                emptyText={
                  procTab === "buy"
                    ? t("windows.procurement.table.emptyBuyOrders")
                    : t("windows.procurement.table.emptySellOrders")
                }
                getRowId={(r, i) => String(r.type_id ?? i)}
                onRowDoubleClick={(r, _i, colId) => void handleDoubleClickCell(r, colId)}
                getContextMenu={(r) => [
                  ...(r.is_override
                    ? [
                        {
                          label: t("windows.procurement.table.restoreSmartTiering"),
                          onClick: () => void clearItemOrderOverride(r),
                        },
                      ]
                    : []),
                  {
                    label:
                      r.order_type === "buy"
                        ? t("windows.procurement.table.switchToSell")
                        : t("windows.procurement.table.switchToBuy"),
                    onClick: () => void toggleItemOrderType(r),
                  },
                  ...buildMenu(r, true),
                ]}
              />
            </RhineCard>
          )
        }
        second={
          <RhineCard
            title={t("windows.procurement.table.inStockTitle", { count: inStock.length })}
            className="h-full"
          >
            <RhineDataTable
              data={inStock}
              columns={columns}
              persistKey="proc_in_stock_v2"
              emptyText={t("windows.procurement.table.emptyInStock")}
              getRowId={(r, i) => String(r.type_id ?? i)}
              onRowDoubleClick={(r, _i, colId) => void handleDoubleClickCell(r, colId)}
              getContextMenu={(r) => buildMenu(r, false)}
            />
          </RhineCard>
        }
      />
    </div>
  );
};
