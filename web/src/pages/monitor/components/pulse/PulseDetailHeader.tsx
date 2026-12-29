/** 市场脉搏单品详情抽屉的头部信息与操作栏。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../../lib/api";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineIcon } from "../../../../components/ui/RhineIcon";
import type { ItemDetailPayload } from "../../types/pulse";

export const PulseDetailHeader: React.FC<{
  typeId: number;
  displayName: string;
  data: ItemDetailPayload | null;
  fullscreen: boolean;
  canGoBack?: boolean;
  onGoBack?: () => void;
  onCopyMultibuy: () => Promise<void>;
  onAskAi: () => void;
  onToggleFullscreen: () => void;
  onClose: () => void;
}> = ({
  typeId,
  displayName,
  data,
  fullscreen,
  canGoBack,
  onGoBack,
  onCopyMultibuy,
  onAskAi,
  onToggleFullscreen,
  onClose,
}) => {
  const { t } = useTranslation();
  return (
  <div className="shrink-0 flex items-center gap-2 px-3 py-2 bg-[var(--bg-surface)] border-b border-[var(--border)]">
    {canGoBack && onGoBack && (
      <RhineButton size="compact" onClick={onGoBack}>
        ←
      </RhineButton>
    )}
    <img
      src={data?.icon_url || `/api/icons/${typeId}.png`}
      alt=""
      className="w-7 h-7 rounded-[2px] bg-[var(--bg-dark)] object-contain shrink-0"
      onError={(e) => {
        (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
      }}
    />
    <div className="flex-1 min-w-0">
      <div className="flex items-center gap-2 min-w-0">
        <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-md)" }}>
          {displayName}
        </span>
        <span className="text-[var(--text-secondary)] shrink-0 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
          #{typeId}
        </span>
      </div>
      <div className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
        {t("monitor.pulse.bestSellBuy", {
          sell: fmtIsk(data?.latest_sell_price, 2),
          buy: fmtIsk(data?.latest_buy_price, 2),
        })}
        {data?.source ? ` · ${data.source}` : ""}
      </div>
    </div>

    <div className="flex items-center gap-1 shrink-0">
      <RhineButton size="compact" onClick={() => void onCopyMultibuy()}>
        {t("monitor.common.copyMultibuy")}
      </RhineButton>
      <RhineButton size="compact" variant="primary" onClick={onAskAi}>
        {t("monitor.common.askAi")}
      </RhineButton>
      <RhineButton size="compact" onClick={onToggleFullscreen}>
        {fullscreen ? t("monitor.pulse.restore") : t("monitor.pulse.fullscreen")}
      </RhineButton>
      <button
        type="button"
        onClick={onClose}
        className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-red)] hover:bg-[var(--bg-hover)] rounded-[2px] cursor-pointer"
        aria-label={t("monitor.common.close")}
      >
        <RhineIcon name="x" size={14} />
      </button>
    </div>
  </div>
  );
};
