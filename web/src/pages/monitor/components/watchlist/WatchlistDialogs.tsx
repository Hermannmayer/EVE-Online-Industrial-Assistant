/** 关注列表面板的阈值设置与删除确认对话框。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineDialog } from "../../../../components/ui/RhineDialog";
import { fmtIsk } from "../../../../lib/api";
import type { ThresholdDialogState, WatchItem } from "../../types/watchlist";

export interface WatchlistDialogsProps {
  thresholdDlg: ThresholdDialogState;
  deleteTarget: WatchItem | null;
  deleting: boolean;
  onThresholdOpenChange: (open: boolean) => void;
  onThresholdValueChange: (value: string) => void;
  onThresholdBuyModeChange?: (mode: "sell" | "buy") => void;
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
  onThresholdBuyModeChange,
  onThresholdCancel,
  onSubmitThreshold,
  onDeleteOpenChange,
  onDeleteCancel,
  onConfirmDelete,
}) => {
  const { t } = useTranslation();
  return (
  <>
    <RhineDialog
      open={thresholdDlg.open}
      onOpenChange={onThresholdOpenChange}
      title={
        thresholdDlg.kind === "buy"
          ? t("monitor.watchlist.threshold.setBuy")
          : t("monitor.watchlist.threshold.setSell")
      }
      subtitle={thresholdDlg.item?.name}
      width={380}
      error={thresholdDlg.error}
      footer={
        <>
          <RhineButton onClick={onThresholdCancel}>
            {t("monitor.watchlist.cancel")}
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={thresholdDlg.saving}
            onClick={() => void onSubmitThreshold()}
          >
            {thresholdDlg.saving ? t("monitor.common.saving") : t("monitor.watchlist.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-2" style={{ fontSize: "var(--fs-base)" }}>
        <p className="text-[var(--text-secondary)]">
          {thresholdDlg.kind === "buy"
            ? t("monitor.watchlist.threshold.buyHelp")
            : t("monitor.watchlist.threshold.sellHelp")}
        </p>
        {thresholdDlg.item && (
          <div className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] bg-[var(--bg-dark)] border border-[var(--border)]/60 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
            <span>{t("monitor.watchlist.threshold.refSell", { price: fmtIsk(thresholdDlg.item.last_sell_price, 2) })}</span>
            <span>{t("monitor.watchlist.threshold.refBuy", { price: fmtIsk(thresholdDlg.item.last_buy_price, 2) })}</span>
          </div>
        )}
        {thresholdDlg.kind === "buy" && onThresholdBuyModeChange && (
          <div className="flex items-center gap-1.5">
            <RhineButton
              size="compact"
              variant={thresholdDlg.buyTriggerMode === "sell" ? "primary" : "default"}
              onClick={() => onThresholdBuyModeChange("sell")}
            >
              {t("monitor.watchlist.threshold.modeSell")}
            </RhineButton>
            <RhineButton
              size="compact"
              variant={thresholdDlg.buyTriggerMode === "buy" ? "primary" : "default"}
              onClick={() => onThresholdBuyModeChange("buy")}
            >
              {t("monitor.watchlist.threshold.modeBuy")}
            </RhineButton>
          </div>
        )}
        <input
          type="number"
          min={0}
          step="any"
          value={thresholdDlg.value}
          onChange={(e) => onThresholdValueChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void onSubmitThreshold();
          }}
          placeholder={t("monitor.watchlist.threshold.placeholder")}
          className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2.5 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)] tabular-nums"
        />
      </div>
    </RhineDialog>

    <RhineDialog
      open={deleteTarget !== null}
      onOpenChange={onDeleteOpenChange}
      title={t("monitor.watchlist.deleteConfirmTitle")}
      width={360}
      defaultReject
      footer={
        <>
          <RhineButton data-rhine-cancel="" onClick={onDeleteCancel}>
            {t("monitor.watchlist.cancel")}
          </RhineButton>
          <RhineButton variant="danger" disabled={deleting} onClick={() => void onConfirmDelete()}>
            {deleting ? t("monitor.watchlist.deleting") : t("monitor.watchlist.delete")}
          </RhineButton>
        </>
      }
    >
      <p className="text-[var(--text-primary)]" style={{ fontSize: "var(--fs-base)" }}>
        {t("monitor.watchlist.deleteConfirmBody", { name: deleteTarget?.name ?? "" })}
      </p>
    </RhineDialog>
  </>
  );
};
