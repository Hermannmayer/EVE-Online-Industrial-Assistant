/**
 * 物品导入完成后的核账变动表弹窗。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton } from "../../ui/RhineControls";
import type { ImportChangeItem } from "./types";

export const ImportChangeDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  changes: ImportChangeItem[];
  addedCount?: number;
  movedCount?: number;
  title?: string;
}> = ({ open, onOpenChange, changes, addedCount = 0, movedCount = 0, title }) => {
  const { t } = useTranslation();
  const headerText = useMemo(() => {
    if (!changes.length) {
      return t("dialogs.storage.importChange.noChanges", { added: addedCount });
    }
    const inc = changes.filter((c) => c.qty_delta > 0).length;
    const dec = changes.filter((c) => c.qty_delta < 0).length;
    const parts = [t("dialogs.storage.importChange.total", { value: changes.length })];
    if (inc) parts.push(t("dialogs.storage.importChange.increased", { value: inc }));
    if (dec) parts.push(t("dialogs.storage.importChange.decreased", { value: dec }));
    if (addedCount) parts.push(t("dialogs.storage.importChange.imported", { value: addedCount }));
    if (movedCount) parts.push(t("dialogs.storage.importChange.moved", { value: movedCount }));
    return parts.join(t("dialogs.storage.importChange.separator"));
  }, [changes, addedCount, movedCount, t]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title ?? t("dialogs.storage.importChange.defaultTitle")}
      subtitle="RECONCILIATION SUMMARY"
      width={720}
      height={460}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          {t("dialogs.storage.importChange.close")}
        </RhineButton>
      }
    >
      <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
        <div
          className="text-[var(--text-secondary)] px-1"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {headerText}
        </div>
        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
              <tr>
                <th className="px-2.5 py-1.5 text-left font-medium">
                  {t("dialogs.storage.importChange.columnName")}
                </th>
                <th className="px-2.5 py-1.5 text-right font-medium w-44">
                  {t("dialogs.storage.importChange.columnQuantity")}
                </th>
                <th className="px-2.5 py-1.5 text-right font-medium w-48">
                  {t("dialogs.storage.importChange.columnCost")}
                </th>
              </tr>
            </thead>
            <tbody>
              {changes.length === 0 ? (
                <tr>
                  <td colSpan={3} className="p-8 text-center text-[var(--text-secondary)]">
                    {t("dialogs.storage.importChange.empty")}
                  </td>
                </tr>
              ) : (
                changes.map((ch, idx) => {
                  const deltaCls =
                    ch.qty_delta > 0
                      ? "text-[var(--accent-green)]"
                      : ch.qty_delta < 0
                      ? "text-[var(--accent-red)]"
                      : "text-[var(--text-primary)]";
                  return (
                    <tr
                      key={`${ch.name}-${idx}`}
                      className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                    >
                      <td className="px-2.5 py-1.5 truncate max-w-[260px]" title={ch.name}>
                        {ch.name}
                      </td>
                      <td className={`px-2.5 py-1.5 text-right tabular-nums ${deltaCls}`}>
                        {fmtNum(ch.qty_before)} → {fmtNum(ch.qty_after)}
                      </td>
                      <td className="px-2.5 py-1.5 text-right tabular-nums text-[var(--text-secondary)]">
                        {fmtNum(ch.cost_before, 2)} → {fmtNum(ch.cost_after, 2)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </RhineDialog>
  );
};
