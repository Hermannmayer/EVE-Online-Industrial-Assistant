/** 市场贸易套利页顶部工具栏：航线选择、方向切换、AI 配载与开始计算。 */

import React from "react";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton } from "../../../components/ui/RhineControls";
import { SIDE_OPTIONS } from "../constants";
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
  return (
    <div className="flex items-center justify-between gap-2 px-2 py-2 shrink-0 flex-wrap">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-[12px] text-[var(--text-primary)]">从</span>
        <select
          aria-label="起点贸易中心"
          value={srcRegion}
          onChange={(e) => {
            onSrcRegionChange(e.target.value);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] min-w-[116px]"
        >
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>
              {h.label}
            </option>
          ))}
        </select>
        <select
          aria-label="起点买卖方向"
          value={fromSide}
          onChange={(e) => {
            onFromSideChange(e.target.value as TradeSide);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[76px]"
        >
          {SIDE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <span className="text-[12px] text-[var(--text-primary)]">到</span>
        <select
          aria-label="终点贸易中心"
          value={dstRegion}
          onChange={(e) => {
            onDstRegionChange(e.target.value);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] min-w-[116px]"
        >
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>
              {h.label}
            </option>
          ))}
        </select>
        <select
          aria-label="终点买卖方向"
          value={toSide}
          onChange={(e) => {
            onToSideChange(e.target.value as TradeSide);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[76px]"
        >
          {SIDE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <RhineButton size="compact" onClick={onSwap} title="同时交换星域与买卖方向">
          ⇄ 切换方向
        </RhineButton>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <RhineButton icon="star" onClick={onAiBuild}>
          AI 智能配载选品
        </RhineButton>
        <RhineButton variant="primary" disabled={loading} onClick={onRunRank}>
          {loading ? "计算中…" : "开始计算"}
        </RhineButton>
      </div>
    </div>
  );
};
