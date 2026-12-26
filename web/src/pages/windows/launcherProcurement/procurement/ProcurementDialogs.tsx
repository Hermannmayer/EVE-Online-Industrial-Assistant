/**
 * ProcurementWindow 的弹窗：修改数量、钱包交易记录导入、增量入库与批量下线结算。
 */

import React from "react";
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
  return (
    <>
      {/* 修改数量弹窗 */}
      <RhineDialog
        open={Boolean(editQtyRow)}
        onOpenChange={(o) => !o && setEditQtyRow(null)}
        title={`修改数量 · ${editQtyRow ? procDisplayName(editQtyRow) : ""}`}
        width={360}
      >
        <div className="space-y-3">
          <RhineInput
            label="目标采购数量"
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
              取消
            </RhineButton>
            <RhineButton size="compact" variant="primary" onClick={onCommitQty}>
              确认
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      {/* 钱包交易记录粘贴导入弹窗 */}
      <RhineDialog
        open={walletOpen}
        onOpenChange={setWalletOpen}
        title="从钱包交易记录粘贴导入"
        subtitle="POST /api/industry/procurement/import-wallet"
        width={620}
      >
        <div className="space-y-3 text-[12px]">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="text-[var(--text-secondary)]">
              目标原料机库：
              <b className="text-[var(--text-bright)]">
                {hangars.find((h) => h.id === targetHangarId)?.name || "默认材料机库"}
              </b>
            </span>
            <RhineButton
              size="compact"
              onClick={() =>
                void readFromClipboard().then((t) => {
                  if (t) setWalletText(t);
                  else pushToast("剪贴板为空", "未读取到文本", "info");
                })
              }
            >
              读取剪贴板
            </RhineButton>
          </div>
          <textarea
            value={walletText}
            onChange={(e) => setWalletText(e.target.value)}
            rows={7}
            placeholder="在游戏「钱包 → 交易记录」中 Ctrl+A / Ctrl+C 复制后粘贴至此..."
            className="w-full p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] font-mono text-[11px] outline-none focus:border-[var(--primary)]"
          />
          {walletResult && (
            <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1 text-[11px]">
              <div className="flex flex-wrap gap-3">
                <RhineBadge tone="green">入库 {walletResult.added} 种</RhineBadge>
                <RhineBadge tone={walletResult.unmatched_count > 0 ? "yellow" : "neutral"}>
                  未匹配 {walletResult.unmatched_count}
                </RhineBadge>
                <RhineBadge tone="neutral">跳过卖出 {walletResult.sales_skipped}</RhineBadge>
                <RhineBadge tone="neutral">未解析行 {walletResult.unparsed_lines}</RhineBadge>
                <span className="text-[var(--text-primary)]">
                  总成本 <b>{fmtIsk(walletResult.total_cost, 2)}</b> ISK
                </span>
              </div>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setWalletOpen(false)}>
              关闭
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={walletImporting} onClick={() => void submitWalletImport()}>
              {walletImporting ? "导入中..." : "解析并入库"}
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
          pushToast("批量下线完成", msg, "success");
          loadData(true);
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </>
  );
};
