/**
 * 蓝图导入完成后的核账变动表弹窗。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton } from "../../ui/RhineControls";
import type { BlueprintImportChangeItem } from "./types";

export const BlueprintImportChangeDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  changes: BlueprintImportChangeItem[];
  statusText?: string;
}> = ({ open, onOpenChange, changes, statusText = "" }) => {
  const { t } = useTranslation();
  const headerText = useMemo(() => {
    if (!changes.length) return t("dialogs.storage.blueprintImportChange.noChanges");
    const inc = changes.filter((c) => c.qty_delta > 0 && c.action !== "new").length;
    const dec = changes.filter((c) => c.qty_delta < 0 && c.action !== "delete").length;
    const added = changes.filter((c) => c.action === "new").length;
    const removed = changes.filter((c) => c.action === "delete").length;
    const parts = [t("dialogs.storage.blueprintImportChange.total", { value: changes.length })];
    if (added) parts.push(t("dialogs.storage.blueprintImportChange.added", { value: added }));
    if (removed) parts.push(t("dialogs.storage.blueprintImportChange.removed", { value: removed }));
    if (inc) parts.push(t("dialogs.storage.blueprintImportChange.increased", { value: inc }));
    if (dec) parts.push(t("dialogs.storage.blueprintImportChange.decreased", { value: dec }));
    return parts.join(t("dialogs.storage.blueprintImportChange.separator"));
  }, [changes, t]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.storage.blueprintImportChange.title")}
      subtitle="BLUEPRINT RECONCILIATION"
      width={720}
      height={460}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          {t("dialogs.storage.blueprintImportChange.close")}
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
                  {t("dialogs.storage.blueprintImportChange.columnBlueprint")}
                </th>
                <th className="px-2.5 py-1.5 text-left font-medium w-44">
                  {t("dialogs.storage.blueprintImportChange.columnAttribute")}
                </th>
                <th className="px-2.5 py-1.5 text-right font-medium w-40">
                  {t("dialogs.storage.blueprintImportChange.columnQuantity")}
                </th>
              </tr>
            </thead>
            <tbody>
              {changes.length === 0 ? (
                <tr>
                  <td colSpan={3} className="p-8 text-center text-[var(--text-secondary)]">
                    {t("dialogs.storage.blueprintImportChange.empty")}
                  </td>
                </tr>
              ) : (
                changes.map((ch, idx) => {
                  const attr =
                    ch.attr ||
                    `${ch.is_bpo === false ? "BPC" : "BPO"} · ME${ch.me_level ?? 0} / TE${ch.te_level ?? 0}`;
                  const deltaCls =
                    ch.action === "new" || ch.qty_delta > 0
                      ? "text-[var(--accent-green)]"
                      : ch.action === "delete" || ch.qty_delta < 0
                      ? "text-[var(--accent-red)]"
                      : "text-[var(--text-primary)]";
                  return (
                    <tr
                      key={`${ch.name}-${attr}-${idx}`}
                      className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                    >
                      <td className="px-2.5 py-1.5 truncate max-w-[260px]" title={ch.name}>
                        {ch.name}
                      </td>
                      <td className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate">{attr}</td>
                      <td className={`px-2.5 py-1.5 text-right tabular-nums ${deltaCls}`}>
                        {fmtNum(ch.qty_before)} → {fmtNum(ch.qty_after)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        {statusText && (
          <div
            className="text-[var(--text-secondary)] truncate px-1"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {statusText}
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
