/**
 * ProcurementWindow 的弹窗：修改数量、钱包交易记录导入、增量入库与批量下线结算。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineInput } from "../../../../components/ui/RhineControls";
import { RhineDialog } from "../../../../components/ui/RhineDialog";
import { CompletePlansDialog } from "../../../../components/dialogs/IndustryDialogs";
import type { IndustryPlanRow } from "../../../../components/dialogs/IndustryDialogs";
import { ImportReviewDialog } from "../../../../components/dialogs/StorageDialogs";
import { fmtIsk } from "../../../../lib/api";
import { readFromClipboard } from "../../../../lib/desktop";
import type { HangarOption, ProcurementRow, PushToast, WalletImportResult } from "../types";
import { procDisplayName } from "./helpers";

export interface ProcurementDialogsProps {
  editQtyRow: ProcurementRow | null;
  setEditQtyRow: React.Dispatch<React.SetStateAction<ProcurementRow | null>>;
  editQtyVal: string;
  setEditQtyVal: React.Dispatch<React.SetStateAction<string>>;
  onCommitQty: () => void;
  walletOpen: boolean;
  setWalletOpen: React.Dispatch<React.SetStateAction<boolean>>;
  walletText: string;
  setWalletText: React.Dispatch<React.SetStateAction<string>>;
  walletImporting: boolean;
  walletResult: WalletImportResult | null;
  submitWalletImport: () => Promise<void>;
  hangars: HangarOption[];
  targetHangarId: number;
  incImportOpen: boolean;
  setIncImportOpen: React.Dispatch<React.SetStateAction<boolean>>;
  defaultMatHangarId?: number | null;
  completePlans: IndustryPlanRow[];
  setCompletePlans: React.Dispatch<React.SetStateAction<IndustryPlanRow[]>>;
  pushToast: PushToast;
  loadData: (resetLocal?: boolean) => void;
}

export const ProcurementDialogs: React.FC<ProcurementDialogsProps> = ({
  editQtyRow,
  setEditQtyRow,
  editQtyVal,
  setEditQtyVal,
  onCommitQty,
  walletOpen,
  setWalletOpen,
  walletText,
  setWalletText,
  walletImporting,
  walletResult,
  submitWalletImport,
  hangars,
  targetHangarId,
  incImportOpen,
  setIncImportOpen,
  defaultMatHangarId,
  completePlans,
  setCompletePlans,
  pushToast,
  loadData,
}) => {
  const { t } = useTranslation();
  return (
    <>
      {/* 修改数量弹窗 */}
      <RhineDialog
        open={Boolean(editQtyRow)}
        onOpenChange={(o) => !o && setEditQtyRow(null)}
        title={t("windows.procurement.quantity.title", {
          name: editQtyRow ? procDisplayName(editQtyRow) : "",
        })}
        width={360}
      >
        <div className="space-y-3">
          <RhineInput
            label={t("windows.procurement.quantity.label")}
            type="number"
            min={0}
            value={editQtyVal}
            onChange={(e) => setEditQtyVal(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && editQtyRow?.type_id !== undefined) onCommitQty();
            }}
          />
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setEditQtyRow(null)}>
              {t("windows.common.cancel")}
            </RhineButton>
            <RhineButton size="compact" variant="primary" onClick={onCommitQty}>
              {t("windows.common.confirm")}
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      {/* 钱包交易记录粘贴导入弹窗 */}
      <RhineDialog
        open={walletOpen}
        onOpenChange={setWalletOpen}
        title={t("windows.procurement.wallet.title")}
        subtitle="POST /api/industry/procurement/import-wallet"
        width={620}
      >
        <div className="space-y-3 text-[12px]">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="text-[var(--text-secondary)]">
              {t("windows.procurement.wallet.targetHangar")}
              <b className="text-[var(--text-bright)]">
                {hangars.find((h) => h.id === targetHangarId)?.name ||
                  t("windows.procurement.wallet.defaultHangar")}
              </b>
            </span>
            <RhineButton
              size="compact"
              onClick={() =>
                void readFromClipboard().then((clip) => {
                  if (clip) setWalletText(clip);
                  else
                    pushToast(
                      t("windows.procurement.wallet.clipboardEmptyTitle"),
                      t("windows.procurement.wallet.clipboardEmptyMessage"),
                      "info"
                    );
                })
              }
            >
              {t("windows.procurement.wallet.readClipboard")}
            </RhineButton>
          </div>
          <textarea
            value={walletText}
            onChange={(e) => setWalletText(e.target.value)}
            rows={7}
            placeholder={t("windows.procurement.wallet.placeholder")}
            className="w-full p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] font-mono text-[11px] outline-none focus:border-[var(--primary)]"
          />
          {walletResult && (
            <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1 text-[11px]">
              <div className="flex flex-wrap gap-3">
                <RhineBadge tone="green">
                  {t("windows.procurement.wallet.addedBadge", { count: walletResult.added })}
                </RhineBadge>
                <RhineBadge tone={walletResult.unmatched_count > 0 ? "yellow" : "neutral"}>
                  {t("windows.procurement.wallet.unmatchedBadge", { count: walletResult.unmatched_count })}
                </RhineBadge>
                <RhineBadge tone="neutral">
                  {t("windows.procurement.wallet.skippedSellBadge", { count: walletResult.sales_skipped })}
                </RhineBadge>
                <RhineBadge tone="neutral">
                  {t("windows.procurement.wallet.unparsedBadge", { count: walletResult.unparsed_lines })}
                </RhineBadge>
                <span className="text-[var(--text-primary)]">
                  {t("windows.procurement.wallet.totalCost")}{" "}
                  <b>{fmtIsk(walletResult.total_cost, 2)}</b> ISK
                </span>
              </div>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setWalletOpen(false)}>
              {t("windows.shell.close")}
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={walletImporting} onClick={() => void submitWalletImport()}>
              {walletImporting
                ? t("windows.procurement.wallet.importing")
                : t("windows.procurement.wallet.parseAndAdd")}
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      {/* 增量添加到仓库（复用剪贴板预览审阅弹窗） */}
      <ImportReviewDialog
        open={incImportOpen}
        onOpenChange={setIncImportOpen}
        hangars={hangars}
        defaultHangarId={targetHangarId || defaultMatHangarId || null}
        initialMode="incremental"
        autoReadClipboard
        onApplied={() => loadData(true)}
      />

      {/* 批量下线结算弹窗 */}
      <CompletePlansDialog
        open={completePlans.length > 0}
        plans={completePlans}
        onOpenChange={(o) => !o && setCompletePlans([])}
        onCompleted={(msg) => {
          pushToast(t("windows.procurement.wallet.bulkComplete"), msg, "success");
          loadData(true);
        }}
        onError={(title, detail) => pushToast(title, detail, "error")}
      />
    </>
  );
};
