/** 多物品横向对比弹窗的结果表。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge } from "../../ui/RhineControls";
import { formatCompareCell } from "./compareModel";
import type { CompareResponse, CompareResultRow } from "./compareModel";

export const CompareResultTable: React.FC<{
  result: CompareResponse | null;
  itemCount: number;
  bestId: number | null;
  onOpenRowMenu: (menu: { x: number; y: number; row: CompareResultRow }) => void;
}> = ({ result, itemCount, bestId, onOpenRowMenu }) => {
  const { t } = useTranslation();
  return (
  <>
        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {!result ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)] p-8">
              {itemCount === 0
                ? t("dialogs.advanced.compareResultTable.emptyNoItems")
                : t("dialogs.advanced.compareResultTable.emptyHint")}
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)]" style={{ fontSize: "var(--fs-sm)" }}>
                <tr>
                  {result.columns.map((col) => (
                    <th
                      key={col.key}
                      className={`px-2.5 py-2 text-[var(--text-secondary)] font-semibold whitespace-nowrap ${
                        col.key === "name" ? "text-left min-w-[180px]" : "text-right"
                      }`}
                    >
                      {col.title}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row, idx) => {
                  const isBest = bestId !== null && row.type_id === bestId && !row.status;
                  return (
                    <tr
                      key={row.type_id}
                      onContextMenu={(ev) => {
                        ev.preventDefault();
                        onOpenRowMenu({ x: ev.clientX, y: ev.clientY, row });
                      }}
                      className={`border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)] ${
                        isBest
                          ? "bg-[var(--accent-green)]/12"
                          : idx % 2 === 1
                          ? "bg-[var(--row-stripe-bg)]"
                          : ""
                      }`}
                    >
                      {result.columns.map((col) => {
                        const rawVal = row[col.key];
                        if (col.key === "name") {
                          return (
                            <td key={col.key} className="px-2.5 py-1.5">
                              <div className="flex items-center gap-2 min-w-0">
                                <img
                                  src={row.icon_url || `/api/icons/${row.type_id}.png`}
                                  alt=""
                                  className="w-5 h-5 shrink-0 object-contain"
                                  onError={(e) => {
                                    (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                                  }}
                                />
                                <span className="truncate text-[var(--text-bright)] font-medium">{row.name}</span>
                                {isBest && (
                                  <RhineBadge tone="green">
                                    {t("dialogs.advanced.compareResultTable.bestBadge")}
                                  </RhineBadge>
                                )}
                              </div>
                            </td>
                          );
                        }
                        const isProfitCol = col.key === "profit" || col.key === "gross_profit" || col.key === "margin";
                        const numVal = typeof rawVal === "number" ? rawVal : null;
                        const colorCls = isProfitCol && numVal !== null
                          ? numVal > 0
                            ? "text-[var(--accent-green)]"
                            : numVal < 0
                            ? "text-[var(--accent-red)]"
                            : "text-[var(--text-primary)]"
                          : col.key === "status" && rawVal
                          ? "text-[var(--accent-yellow)]"
                          : "text-[var(--text-primary)]";
                        return (
                          <td
                            key={col.key}
                            className={`px-2.5 py-1.5 text-right font-mono tabular-nums whitespace-nowrap ${colorCls}`}
                          >
                            {formatCompareCell(col.key, rawVal, t)}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
  </>
  );
};
