/** 工业策略配置弹窗：定价口径、挂买单净差价门槛、一键最优与排线策略、价格快照保存。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import type { StrategyDraft } from "../types";

export interface StrategySettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  strategySaving: boolean;
  strategyDraft: StrategyDraft;
  setStrategyDraft: React.Dispatch<React.SetStateAction<StrategyDraft>>;
  hubs: string[];
  priceTypes: { value: string; label: string }[];
  buyBrokerIsManual: boolean;
  buyBrokerSource: string;
  buyBrokerPct: number;
  onSavePrices: () => void;
  onSave: () => void;
}

export const StrategySettingsDialog: React.FC<StrategySettingsDialogProps> = ({
  open,
  onOpenChange,
  strategySaving,
  strategyDraft,
  setStrategyDraft,
  hubs,
  priceTypes,
  buyBrokerIsManual,
  buyBrokerSource,
  buyBrokerPct,
  onSavePrices,
  onSave,
}) => {
  const { t } = useTranslation();
  const priceTypeLabel = (pt: { value: string; label: string }) => {
    if (pt.value === "sell") return t("industry.priceType.sell");
    if (pt.value === "buy") return t("industry.priceType.buy");
    return pt.label;
  };
  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("industry.strategy.title")}
      subtitle={t("industry.strategy.subtitle")}
      width={520}
      footer={
        <div className="flex items-center justify-between w-full">
          <RhineButton size="compact" onClick={onSavePrices}>
            {t("industry.strategy.savePrices")}
          </RhineButton>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)}>{t("industry.common.cancel")}</RhineButton>
            <RhineButton
              variant="primary"
              disabled={strategySaving}
              onClick={onSave}
            >
              {strategySaving ? t("industry.common.saving") : t("industry.common.saveAndApply")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-4 text-[12px]">
        <div className="space-y-2">
          <div className="text-[11px] font-semibold text-[var(--text-secondary)]">{t("industry.strategy.pricingBasis")}</div>
          <div className="flex items-center gap-2">
            <span className="w-10 text-[var(--text-secondary)]">{t("industry.strategy.materials")}</span>
            <select
              value={strategyDraft.mat_hub}
              onChange={(e) => setStrategyDraft((d) => ({ ...d, mat_hub: e.target.value }))}
              className="h-7 flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
            >
              {hubs.map((h) => (
                <option key={h} value={h}>{h}</option>
              ))}
            </select>
            <select
              value={strategyDraft.mat_price_type}
              onChange={(e) => setStrategyDraft((d) => ({ ...d, mat_price_type: e.target.value as "sell" | "buy" | "tiered" }))}
              className="h-7 w-28 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
            >
              <option value="tiered">{t("industry.price.modeTiered")}</option>
              {priceTypes.map((pt) => (
                <option key={pt.value} value={pt.value}>{priceTypeLabel(pt)}</option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              min="0.01"
              max="100"
              value={strategyDraft.mat_mult}
              onChange={(e) => setStrategyDraft((d) => ({ ...d, mat_mult: e.target.value }))}
              className="w-16 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              title={t("industry.strategy.materialMultiplierTip")}
            />
          </div>
          <div className="flex items-center gap-2">
            <span className="w-10 text-[var(--text-secondary)]">{t("industry.strategy.product")}</span>
            <select
              value={strategyDraft.prod_hub}
              onChange={(e) => setStrategyDraft((d) => ({ ...d, prod_hub: e.target.value }))}
              className="h-7 flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
            >
              {hubs.map((h) => (
                <option key={h} value={h}>{h}</option>
              ))}
            </select>
            <select
              value={strategyDraft.prod_price_type}
              onChange={(e) => setStrategyDraft((d) => ({ ...d, prod_price_type: e.target.value as "sell" | "buy" }))}
              className="h-7 w-28 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
            >
              {priceTypes.map((pt) => (
                <option key={pt.value} value={pt.value}>{priceTypeLabel(pt)}</option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              min="0.01"
              max="100"
              value={strategyDraft.prod_mult}
              onChange={(e) => setStrategyDraft((d) => ({ ...d, prod_mult: e.target.value }))}
              className="w-16 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              title={t("industry.strategy.productMultiplierTip")}
            />
          </div>
        </div>

        <div className="space-y-2 pt-3 border-t border-[var(--border)]/60">
          <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
            {t("industry.strategy.buyThresholdHeader")}
          </div>
          <div className="grid grid-cols-3 gap-2">
            <label className="space-y-1">
              <div className="flex items-center justify-between gap-1">
                <span className="text-[11px] text-[var(--text-secondary)]">
                  {t("industry.strategy.buyBrokerPct")}
                  {!buyBrokerIsManual && buyBrokerSource ? (
                    <span className="ml-1 text-[10px] text-[var(--accent-green)]">
                      {t("industry.strategy.brokerAuto", { source: buyBrokerSource })}
                    </span>
                  ) : null}
                </span>
                {strategyDraft.buy_order_broker_pct.trim() !== "" && (
                  <button
                    type="button"
                    onClick={() => setStrategyDraft((d) => ({ ...d, buy_order_broker_pct: "" }))}
                    className="text-[10px] text-[var(--primary)] hover:underline cursor-pointer"
                  >
                    {t("industry.strategy.resetBroker")}
                  </button>
                )}
              </div>
              <input
                type="number"
                step="0.05"
                min="0"
                max="10"
                placeholder={t("industry.strategy.brokerPlaceholder", { pct: buyBrokerPct })}
                value={strategyDraft.buy_order_broker_pct}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, buy_order_broker_pct: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.strategy.minNetSavePct")}</span>
              <input
                type="number"
                step="0.5"
                min="0"
                max="50"
                value={strategyDraft.min_buy_net_save_pct}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, min_buy_net_save_pct: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.strategy.minNetSaveAmount")}</span>
              <input
                type="number"
                step="0.5"
                min="0"
                value={strategyDraft.min_buy_net_save_m}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, min_buy_net_save_m: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              />
            </label>
          </div>
        </div>

        <div className="space-y-2 pt-3 border-t border-[var(--border)]/60">
          <div className="text-[11px] font-semibold text-[var(--text-secondary)]">{t("industry.strategy.optimalHeader")}</div>
          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.strategy.minMakeSavePct")}</span>
              <input
                type="number"
                step="0.5"
                min="0"
                max="50"
                value={strategyDraft.min_make_save_pct}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, min_make_save_pct: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.strategy.minMakeSaveAmount")}</span>
              <input
                type="number"
                step="0.5"
                min="0"
                value={strategyDraft.min_make_save_m}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, min_make_save_m: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.strategy.targetChildDuration")}</span>
              <select
                value={strategyDraft.target_child_hours}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, target_child_hours: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
              >
                <option value="0">{t("industry.strategy.noAutoParallel")}</option>
                <option value="12">{t("industry.strategy.leHours", { hours: 12 })}</option>
                <option value="24">{t("industry.strategy.leDays", { days: 1 })}</option>
                <option value="48">{t("industry.strategy.leDays", { days: 2 })}</option>
                <option value="72">{t("industry.strategy.leDays", { days: 3 })}</option>
                <option value="168">{t("industry.strategy.leDays", { days: 7 })}</option>
                <option value="336">{t("industry.strategy.leDays", { days: 14 })}</option>
                <option value="720">{t("industry.strategy.leDays", { days: 30 })}</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.strategy.bpReuse")}</span>
              <select
                value={strategyDraft.bp_reuse_strategy}
                onChange={(e) =>
                  setStrategyDraft((d) => ({
                    ...d,
                    bp_reuse_strategy: e.target.value as "slot_saver" | "speed" | "clear_scraps",
                  }))
                }
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
              >
                <option value="slot_saver">{t("industry.strategy.bpReuseOption.slotSaver")}</option>
                <option value="speed">{t("industry.strategy.bpReuseOption.speed")}</option>
                <option value="clear_scraps">{t("industry.strategy.bpReuseOption.clearScraps")}</option>
              </select>
            </label>
          </div>
        </div>
      </div>
    </RhineDialog>
  );
};
