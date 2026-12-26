/** 关注列表面板右侧的标的头部信息、备注编辑与操作按钮。 */

import React from "react";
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
}) => (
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
        <span>卖 {fmtIsk(detail?.latest_sell_price ?? activeItem.last_sell_price, 2)}</span>
        <span>买 {fmtIsk(detail?.latest_buy_price ?? activeItem.last_buy_price, 2)}</span>
        <span className={`font-semibold ${pctClass(activeItem.added_chg_pct)}`}>
          较加入 {fmtPct(activeItem.added_chg_pct)}
        </span>
      </div>
    </div>

    <div className="flex-1" />

    <div className="flex items-center gap-1.5">
      <RhineInput
        label="备注"
        value={noteDraft}
        onChange={(e) => onNoteDraftChange(e.target.value)}
        onBlur={() => void onSaveNote()}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.currentTarget.blur();
          }
        }}
        placeholder="回车/失焦保存"
        className="w-40"
        disabled={savingNote}
      />
      <RhineButton size="compact" onClick={() => onOpenThreshold(activeItem, "buy")}>
        设进料线
      </RhineButton>
      <RhineButton size="compact" onClick={() => onOpenThreshold(activeItem, "sell")}>
        设出货线
      </RhineButton>
      <RhineButton size="compact" onClick={() => void onCopyMultibuy(activeItem, 1)}>
        复制 Multibuy
      </RhineButton>
      {onOpenItemDetail && (
        <RhineButton
          size="compact"
          onClick={() => onOpenItemDetail(activeItem.type_id, activeItem.name, activeItem.region_id)}
        >
          详情抽屉
        </RhineButton>
      )}
      <RhineButton size="compact" variant="primary" onClick={onAskWithRefLines}>
        带划线问 AI
      </RhineButton>
    </div>
  </div>
);
