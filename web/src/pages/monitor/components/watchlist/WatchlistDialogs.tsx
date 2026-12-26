/** 关注列表面板的阈值设置与删除确认对话框。 */

import React from "react";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineDialog } from "../../../../components/ui/RhineDialog";
import type { ThresholdDialogState, WatchItem } from "../../types/watchlist";

export interface WatchlistDialogsProps {
  thresholdDlg: ThresholdDialogState;
  deleteTarget: WatchItem | null;
  deleting: boolean;
  onThresholdOpenChange: (open: boolean) => void;
  onThresholdValueChange: (value: string) => void;
  onThresholdCancel: () => void;
  onSubmitThreshold: () => Promise<void>;
  onDeleteOpenChange: (open: boolean) => void;
  onDeleteCancel: () => void;
  onConfirmDelete: () => Promise<void>;
}

export const WatchlistDialogs: React.FC<WatchlistDialogsProps> = ({
  thresholdDlg,
  deleteTarget,
  deleting,
  onThresholdOpenChange,
  onThresholdValueChange,
  onThresholdCancel,
  onSubmitThreshold,
  onDeleteOpenChange,
  onDeleteCancel,
  onConfirmDelete,
}) => (
  <>
    <RhineDialog
      open={thresholdDlg.open}
      onOpenChange={onThresholdOpenChange}
      title={thresholdDlg.kind === "buy" ? "设置买价阈值" : "设置卖价阈值"}
      subtitle={thresholdDlg.item?.name}
      width={380}
      error={thresholdDlg.error}
      footer={
        <>
          <RhineButton onClick={onThresholdCancel}>
            取消
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={thresholdDlg.saving}
            onClick={() => void onSubmitThreshold()}
          >
            {thresholdDlg.saving ? "保存中..." : "确定"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-2" style={{ fontSize: "var(--fs-base)" }}>
        <p className="text-[var(--text-secondary)]">
          {thresholdDlg.kind === "buy"
            ? "当买价 ≤ 此值时触发进料预警（填 0 或留空则清除阈值）。"
            : "当卖价 ≥ 此值时触发止盈预警（填 0 或留空则清除阈值）。"}
        </p>
        <input
          type="number"
          min={0}
          step="any"
          value={thresholdDlg.value}
          onChange={(e) => onThresholdValueChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void onSubmitThreshold();
          }}
          placeholder="例如：1250000"
          className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2.5 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)] tabular-nums"
        />
      </div>
    </RhineDialog>

    <RhineDialog
      open={deleteTarget !== null}
      onOpenChange={onDeleteOpenChange}
      title="确认删除关注"
      width={360}
      defaultReject
      footer={
        <>
          <RhineButton data-rhine-cancel="" onClick={onDeleteCancel}>
            取消
          </RhineButton>
          <RhineButton variant="danger" disabled={deleting} onClick={() => void onConfirmDelete()}>
            {deleting ? "删除中..." : "删除"}
          </RhineButton>
        </>
      }
    >
      <p className="text-[var(--text-primary)]" style={{ fontSize: "var(--fs-base)" }}>
        确定要从关注列表移除「{deleteTarget?.name}」吗？
      </p>
    </RhineDialog>
  </>
);
