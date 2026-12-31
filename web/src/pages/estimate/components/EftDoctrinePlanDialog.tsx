/**
 * 战备配船单（EFT Doctrine Fit）批量加入工业生产计划弹窗：
 * 自动按 has_blueprint 区分可制造项（预填 qty × fitMultiplier）与直买项（一键复制 Multibuy）。
 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import type { EstimateRow } from "../types";

export interface EftDoctrinePlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  fitName?: string;
  fitMultiplier: number;
  rows: EstimateRow[];
  onConfirm: (items: Array<{ row: EstimateRow; qty: number }>) => Promise<void>;
}

export const EftDoctrinePlanDialog: React.FC<EftDoctrinePlanDialogProps> = ({
  open,
  onOpenChange,
  fitName,
  fitMultiplier,
  rows,
  onConfirm,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const mult = Math.max(1, Math.round(fitMultiplier || 1));

  const buildable = useMemo(
    () => rows.filter((r) => r.matched && r.type_id && r.has_blueprint),
    [rows]
  );
  const directBuy = useMemo(
    () => rows.filter((r) => r.matched && r.type_id && !r.has_blueprint),
    [rows]
  );

  const [checkedMap, setCheckedMap] = useState<Record<number, boolean>>({});
  const [qtyMap, setQtyMap] = useState<Record<number, number>>({});
  const [submitting, setSubmitting] = useState(false);

  const isChecked = (r: EstimateRow) => checkedMap[r.row_index] ?? true;
  const getQty = (r: EstimateRow) => qtyMap[r.row_index] ?? Math.max(1, Math.round(r.qty * mult));

  const selectedItems = buildable
    .filter((r) => isChecked(r))
    .map((r) => ({ row: r, qty: Math.max(1, getQty(r)) }));

  const handleCopyDirectBuy = async () => {
    const lines = directBuy.map((r) => `${r.en_name || r.name}\t${Math.max(1, Math.round(r.qty * mult))}`);
    if (lines.length === 0) return;
    await copyToClipboard(lines.join("\n"));
    pushToast(
      t("estimate.doctrine.copiedDirectTitle"),
      t("estimate.doctrine.copiedDirectMsg", { count: lines.length }),
      "success"
    );
  };

  const handleSubmit = async () => {
    if (selectedItems.length === 0) return;
    setSubmitting(true);
    try {
      await onConfirm(selectedItems);
      onOpenChange(false);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("estimate.doctrine.dialogTitle")}
      subtitle={
        fitName
          ? t("estimate.doctrine.dialogSubtitleWithFit", { fit: fitName, mult })
          : t("estimate.doctrine.dialogSubtitle", { mult })
      }
      width={680}
      height="min(80vh, 640px)"
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <div className="text-[11px] text-[var(--text-secondary)]">
            {t("estimate.doctrine.summary", { buildable: selectedItems.length, direct: directBuy.length })}
          </div>
          <div className="flex items-center gap-2">
            <RhineButton disabled={submitting} onClick={() => onOpenChange(false)}>
              {t("estimate.dialogs.common.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={submitting || selectedItems.length === 0}
              onClick={() => void handleSubmit()}
            >
              {submitting ? t("estimate.doctrine.submitting") : t("estimate.doctrine.confirmAdd", { count: selectedItems.length })}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-4 text-[12px]">
        <section className="space-y-1.5">
          <div className="flex items-center gap-2 font-semibold text-[var(--text-bright)]">
            <span>{t("estimate.doctrine.buildableSection")}</span>
            <RhineBadge tone="green">{buildable.length}</RhineBadge>
          </div>
          {buildable.length === 0 ? (
            <div className="text-[11px] text-[var(--text-secondary)] py-3 border border-[var(--border)] rounded-[2px] text-center">
              {t("estimate.doctrine.noBuildable")}
            </div>
          ) : (
            <div className="border border-[var(--border)] rounded-[2px] divide-y divide-[var(--border)] max-h-[240px] overflow-y-auto">
              {buildable.map((r) => (
                <div key={r.row_index} className="flex items-center justify-between gap-2 px-2.5 py-1.5">
                  <label className="flex items-center gap-2 min-w-0 cursor-pointer flex-1">
                    <input
                      type="checkbox"
                      checked={isChecked(r)}
                      onChange={(e) => setCheckedMap((prev) => ({ ...prev, [r.row_index]: e.target.checked }))}
                    />
                    <span className="truncate text-[var(--text-primary)]">{r.name}</span>
                  </label>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <span className="text-[11px] text-[var(--text-secondary)]">×</span>
                    <input
                      type="number"
                      min={1}
                      max={999999}
                      value={getQty(r)}
                      onChange={(e) =>
                        setQtyMap((prev) => ({
                          ...prev,
                          [r.row_index]: Math.max(1, Number(e.target.value) || 1),
                        }))
                      }
                      className="w-[76px] h-[24px] px-1.5 text-right tabular-nums bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="space-y-1.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-[var(--text-bright)]">
              <span>{t("estimate.doctrine.directBuySection")}</span>
              <RhineBadge tone="yellow">{directBuy.length}</RhineBadge>
            </div>
            {directBuy.length > 0 && (
              <RhineButton size="compact" onClick={() => void handleCopyDirectBuy()}>
                {t("estimate.doctrine.copyDirectMultibuy")}
              </RhineButton>
            )}
          </div>
          {directBuy.length === 0 ? (
            <div className="text-[11px] text-[var(--text-secondary)] py-2">{t("estimate.doctrine.noDirectBuy")}</div>
          ) : (
            <div className="border border-[var(--border)] rounded-[2px] divide-y divide-[var(--border)] max-h-[160px] overflow-y-auto">
              {directBuy.map((r) => (
                <div key={r.row_index} className="flex items-center justify-between px-2.5 py-1 text-[11px]">
                  <span className="truncate">{r.name}</span>
                  <span className="tabular-nums text-[var(--text-secondary)]">× {Math.max(1, Math.round(r.qty * mult))}</span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </RhineDialog>
  );
};
