/** 市场贸易套利页顶部工具栏：航线选择、方向切换、AI 配载与开始计算。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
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
        <RhineSelect
          size="compact"
          ariaLabel={t("trade.direction.originHubAria")}
          value={srcRegion}
          onChange={onSrcRegionChange}
          options={TRADE_HUBS.map((h) => ({ value: h.name, label: hubLabel(h.name, h.label) }))}
          className="min-w-[116px]"
        />
        <RhineSelect
          size="compact"
          ariaLabel={t("trade.direction.originSideAria")}
          value={fromSide}
          onChange={(val) => onFromSideChange(val as TradeSide)}
          options={SIDE_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
          className="w-[82px]"
        />
        <span className="text-[12px] text-[var(--text-primary)]">{t("trade.direction.to")}</span>
        <RhineSelect
          size="compact"
          ariaLabel={t("trade.direction.destinationHubAria")}
          value={dstRegion}
          onChange={onDstRegionChange}
          options={TRADE_HUBS.map((h) => ({ value: h.name, label: hubLabel(h.name, h.label) }))}
          className="min-w-[116px]"
        />
        <RhineSelect
          size="compact"
          ariaLabel={t("trade.direction.destinationSideAria")}
          value={toSide}
          onChange={(val) => onToSideChange(val as TradeSide)}
          options={SIDE_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
          className="w-[82px]"
        />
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
