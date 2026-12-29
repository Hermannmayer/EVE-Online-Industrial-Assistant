/**
 * 公开跑快递推荐链卡片条组件：展示智能派单生成的往返链/顺路链方案并支持一键采用。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { RhineBadge } from "../../../components/ui/RhineControls";
import type { CourierChain } from "./courierTypesAndPrefs";

export interface CourierChainStripProps {
  chains: CourierChain[];
  activeChainId: string | null;
  onSelectChain: (chain: CourierChain) => void;
}

export const CourierChainStrip: React.FC<CourierChainStripProps> = ({
  chains,
  activeChainId,
  onSelectChain,
}) => {
  const { t } = useTranslation();

  if (chains.length === 0) return null;

  return (
    <div className="flex items-stretch gap-2 overflow-x-auto pb-0.5 shrink-0">
      {chains.map((chain) => {
        const isActive = activeChainId === chain.chain_id;
        const shortcutSaved = chain.shortcut_saved_jumps ?? 0;
        return (
          <button
            key={chain.chain_id}
            type="button"
            onClick={() => onSelectChain(chain)}
            className={`min-w-[240px] max-w-[300px] text-left p-2 rounded-[2px] border cursor-pointer transition-colors shrink-0 ${
              isActive
                ? "border-[var(--primary)] bg-[var(--primary)]/12 ring-1 ring-[var(--primary)]/40"
                : "border-[var(--border)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)]"
            }`}
          >
            <div className="flex items-center justify-between gap-1 mb-1">
              <div className="flex items-center gap-1 flex-wrap">
                <RhineBadge tone={chain.chain_type === "roundtrip" ? "green" : "cyan"}>
                  {chain.chain_type === "roundtrip"
                    ? t("contract.courierx.roundtripChain")
                    : t("contract.courierx.onewayChain")}
                </RhineBadge>
                {chain.strategy_label && <RhineBadge tone="primary">{chain.strategy_label}</RhineBadge>}
                <span className="text-[11px] font-semibold">
                  {t("contract.courierx.contractCount", { count: chain.contract_ids.length })}
                </span>
              </div>
              {isActive ? (
                <RhineBadge tone="green">{t("contract.courierx.adopted")}</RhineBadge>
              ) : shortcutSaved > 0 ? (
                <RhineBadge tone="green">
                  {t("contract.courierx.savedJumps", { count: shortcutSaved })}
                </RhineBadge>
              ) : null}
            </div>
            <div className="flex items-center justify-between text-[11px] tabular-nums">
              <span className="text-[var(--accent-green)] font-semibold">
                {fmtNum(chain.total_reward / 1_000_000, 2)}M
              </span>
              <span className="text-[var(--text-secondary)]">
                {t("contract.courierx.jumpsCount", { count: chain.total_jumps })}
              </span>
              <span className="text-[var(--accent-cyan)] font-semibold">
                {t("contract.courierx.iskPerJumpVal", { val: fmtNum(chain.isk_per_jump, 0) })}
              </span>
            </div>
            {chain.route_label && (
              <div className="mt-0.5 text-[10px] font-medium text-[var(--text-primary)] truncate">
                {chain.route_label}
              </div>
            )}
            <div className="mt-0.5 flex items-center gap-1 flex-wrap">
              {typeof chain.volume_utilization === "number" && (
                <RhineBadge tone={chain.volume_utilization >= 0.7 ? "green" : "cyan"}>
                  {t("contract.courierx.cargoUtil", {
                    pct: Math.round(chain.volume_utilization * 100),
                  })}
                </RhineBadge>
              )}
              {chain.collateral_bottleneck && (
                <RhineBadge tone="yellow">{t("contract.courierx.collateralLimited")}</RhineBadge>
              )}
            </div>
            {chain.summary && (
              <div className="mt-1 text-[10px] text-[var(--text-secondary)] leading-snug line-clamp-2">
                {chain.summary}
              </div>
            )}
            {!isActive && (
              <div className="mt-1 text-[10px] text-[var(--primary)] font-medium">
                {t("contract.courierx.clickToAdopt")}
              </div>
            )}
            {chain.lowsec_systems && chain.lowsec_systems.length > 0 && (
              <div className="mt-1 text-[10px] text-[var(--accent-yellow)] truncate">
                {t("contract.courierx.containsLowsec", { count: chain.lowsec_systems.length })}
              </div>
            )}
          </button>
        );
      })}
    </div>
  );
};
