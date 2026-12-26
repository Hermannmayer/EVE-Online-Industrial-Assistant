/** 关注列表面板右侧的标的头部信息、备注编辑与操作按钮。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineInput } from "../../../../components/ui/RhineControls";
import { fmtIsk } from "../../../../lib/api";
import type { WatchDetailPayload, WatchItem } from "../../types/watchlist";
import { fmtPct, pctClass } from "./watchlistFormat";

export interface WatchlistDetailHeaderProps {
  activeItem: WatchItem;
  detail: WatchDetailPayload | null;
  noteDraft: string;
  savingNote: boolean;
  onNoteDraftChange: (value: string) => void;
  onSaveNote: () => Promise<void>;
  onOpenThreshold: (item: WatchItem, kind: "buy" | "sell") => void;
  onCopyMultibuy: (item: { name: string }, qty?: number) => Promise<void>;
  onOpenItemDetail?: (typeId: number, name: string, regionId?: number) => void;
  onAskWithRefLines: () => void;
}

export const WatchlistDetailHeader: React.FC<WatchlistDetailHeaderProps> = ({
  activeItem,
  detail,
  noteDraft,
  savingNote,
  onNoteDraftChange,
  onSaveNote,
  onOpenThreshold,
  onCopyMultibuy,
  onOpenItemDetail,
  onAskWithRefLines,
}) => {
  const { t } = useTranslation();
  return (
  <div className="bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[2px] px-3 py-2 flex flex-wrap items-center gap-2 shrink-0">
    <img
      src={activeItem.icon_url || `/api/icons/${activeItem.type_id}.png`}
      alt=""
      className="w-7 h-7 rounded-[2px] bg-[var(--bg-dark)] object-contain shrink-0"
      onError={(e) => {
        (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
      }}
    />
    <div className="min-w-0">
      <div className="flex items-center gap-2">
        <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-md)" }}>
          {activeItem.name}
        </span>
        <RhineBadge tone="neutral">{activeItem.region}</RhineBadge>
        <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
          Type {activeItem.type_id}
        </span>
      </div>
      <div className="flex items-center gap-3 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
        <span>{t("monitor.common.sell")} {fmtIsk(detail?.latest_sell_price ?? activeItem.last_sell_price, 2)}</span>
        <span>{t("monitor.common.buy")} {fmtIsk(detail?.latest_buy_price ?? activeItem.last_buy_price, 2)}</span>
        <span className={`font-semibold ${pctClass(activeItem.added_chg_pct)}`}>
          {t("monitor.watchlist.vsAdded")} {fmtPct(activeItem.added_chg_pct)}
        </span>
      </div>
    </div>

    <div className="flex-1" />

    <div className="flex items-center gap-1.5">
      <RhineInput
        label={t("monitor.watchlist.note")}
        value={noteDraft}
        onChange={(e) => onNoteDraftChange(e.target.value)}
        onBlur={() => void onSaveNote()}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.currentTarget.blur();
          }
        }}
        placeholder={t("monitor.watchlist.notePlaceholder")}
        className="w-40"
        disabled={savingNote}
      />
      <RhineButton size="compact" onClick={() => onOpenThreshold(activeItem, "buy")}>
        {t("monitor.watchlist.setFeedLine")}
      </RhineButton>
      <RhineButton size="compact" onClick={() => onOpenThreshold(activeItem, "sell")}>
        {t("monitor.watchlist.setSellLine")}
      </RhineButton>
      <RhineButton size="compact" onClick={() => void onCopyMultibuy(activeItem, 1)}>
        {t("monitor.common.copyMultibuy")}
      </RhineButton>
      {onOpenItemDetail && (
        <RhineButton
          size="compact"
          onClick={() => onOpenItemDetail(activeItem.type_id, activeItem.name, activeItem.region_id)}
        >
          {t("monitor.watchlist.detailDrawer")}
        </RhineButton>
      )}
      <RhineButton size="compact" variant="primary" onClick={onAskWithRefLines}>
        {t("monitor.watchlist.askAiWithLines")}
      </RhineButton>
    </div>
  </div>
  );
};
