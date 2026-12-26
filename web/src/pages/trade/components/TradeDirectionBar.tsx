/** 市场贸易套利页顶部工具栏：航线选择、方向切换、AI 配载与开始计算。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton } from "../../../components/ui/RhineControls";
import { HUB_LABEL_KEYS, SIDE_OPTIONS } from "../constants";
import type { TradeSide } from "../types";

interface TradeDirectionBarProps {
  srcRegion: string;
  dstRegion: string;
  fromSide: TradeSide;
  toSide: TradeSide;
  loading: boolean;
  onSrcRegionChange: (value: string) => void;
  onDstRegionChange: (value: string) => void;
  onFromSideChange: (value: TradeSide) => void;
  onToSideChange: (value: TradeSide) => void;
  onSwap: () => void;
  onAiBuild: () => void;
  onRunRank: () => void;
}

export const TradeDirectionBar: React.FC<TradeDirectionBarProps> = ({
  srcRegion,
  dstRegion,
  fromSide,
  toSide,
  loading,
  onSrcRegionChange,
  onDstRegionChange,
  onFromSideChange,
  onToSideChange,
  onSwap,
  onAiBuild,
  onRunRank,
}) => {
  const { t } = useTranslation();
  const hubLabel = (name: string, fallback: string) => {
    const key = HUB_LABEL_KEYS[name];
    return key ? t(key) : fallback;
  };

  return (
    <div className="flex items-center justify-between gap-2 px-2 py-2 shrink-0 flex-wrap">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-[12px] text-[var(--text-primary)]">{t("trade.direction.from")}</span>
        <select
          aria-label={t("trade.direction.originHubAria")}
          value={srcRegion}
          onChange={(e) => {
            onSrcRegionChange(e.target.value);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] min-w-[116px]"
        >
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>
              {hubLabel(h.name, h.label)}
            </option>
          ))}
        </select>
        <select
          aria-label={t("trade.direction.originSideAria")}
          value={fromSide}
          onChange={(e) => {
            onFromSideChange(e.target.value as TradeSide);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[76px]"
        >
          {SIDE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {t(o.labelKey)}
            </option>
          ))}
        </select>
        <span className="text-[12px] text-[var(--text-primary)]">{t("trade.direction.to")}</span>
        <select
          aria-label={t("trade.direction.destinationHubAria")}
          value={dstRegion}
          onChange={(e) => {
            onDstRegionChange(e.target.value);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] min-w-[116px]"
        >
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>
              {hubLabel(h.name, h.label)}
            </option>
          ))}
        </select>
        <select
          aria-label={t("trade.direction.destinationSideAria")}
          value={toSide}
          onChange={(e) => {
            onToSideChange(e.target.value as TradeSide);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[76px]"
        >
          {SIDE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {t(o.labelKey)}
            </option>
          ))}
        </select>
        <RhineButton size="compact" onClick={onSwap} title={t("trade.direction.swapTitle")}>
          {t("trade.direction.swap")}
        </RhineButton>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <RhineButton icon="star" onClick={onAiBuild}>
          {t("trade.direction.aiBuild")}
        </RhineButton>
        <RhineButton variant="primary" disabled={loading} onClick={onRunRank}>
          {loading ? t("trade.direction.calculating") : t("trade.direction.calculate")}
        </RhineButton>
      </div>
    </div>
  );
};
