/**
 * 机库管理工具栏：库存导入入口、规划缺口入口与售卖总估值汇总条。
 */

import React from "react";
import { Trans, useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { fmtNum } from "../../../lib/api";
import type { ImportMode, InventoryTotals } from "../types";

export interface ItemsToolbarProps {
  itemsLoading: boolean;
  itemTotals: InventoryTotals;
  onOpenImport: (mode: ImportMode) => void;
  onOpenWalletImport: () => void;
  onOpenEsiImport: () => void;
  onOpenCoverage: () => void;
}

export const ItemsToolbar: React.FC<ItemsToolbarProps> = ({
  itemsLoading,
  itemTotals,
  onOpenImport,
  onOpenWalletImport,
  onOpenEsiImport,
  onOpenCoverage,
}) => {
  const { t } = useTranslation();

  return (
    <>
      <div className="shrink-0 flex items-center gap-2 flex-wrap">
        <RhineButton variant="primary" onClick={() => onOpenImport("full")}>
          {t("storage.itemsToolbar.import")}
        </RhineButton>
        <RhineButton
          onClick={() => onOpenImport("incremental")}
          title={t("storage.itemsToolbar.incrementalTip")}
        >
          {t("storage.itemsToolbar.incremental")}
        </RhineButton>
        <RhineButton
          onClick={onOpenWalletImport}
          title={t("storage.itemsToolbar.walletTip")}
        >
          {t("storage.itemsToolbar.wallet")}
        </RhineButton>
        <RhineButton onClick={onOpenEsiImport} title={t("storage.itemsToolbar.esiSyncTip")}>
          {t("storage.itemsToolbar.esiSync")}
        </RhineButton>
        <RhineButton onClick={onOpenCoverage}>
          {t("storage.itemsToolbar.coverage")}
        </RhineButton>
        <div className="flex-1" />
        <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-secondary)] tabular-nums">
          {itemsLoading
            ? t("storage.itemsToolbar.loading")
            : t("storage.itemsToolbar.count", { count: itemTotals.item_count })}
        </span>
      </div>

      {/* 售卖总估值汇总条 */}
      <div className="shrink-0 flex items-center justify-between gap-3 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
        <div className="flex items-center gap-3 flex-wrap">
          <span
            style={{ fontSize: "var(--fs-md)" }}
            className="font-bold text-[var(--primary)] tabular-nums"
          >
            {t("storage.itemsToolbar.sellValue", {
              value: fmtNum(itemTotals.sell_total_value, 0),
            })}
          </span>
          {itemTotals.unreliable_count > 0 && (
            <RhineBadge tone="yellow" className="tabular-nums">
              <span title={t("storage.price.unreliableTip")}>
                {t("storage.itemsToolbar.unreliable", {
                  count: itemTotals.unreliable_count,
                  value: fmtNum(itemTotals.unreliable_value, 0),
                })}
              </span>
            </RhineBadge>
          )}
        </div>
        <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-secondary)] tabular-nums">
          <Trans
            i18nKey="storage.itemsToolbar.bookCost"
            values={{ value: fmtNum(itemTotals.book_total_cost, 0) }}
            components={{ bold: <b className="text-[var(--text-bright)]" /> }}
          />
        </span>
      </div>
    </>
  );
};
