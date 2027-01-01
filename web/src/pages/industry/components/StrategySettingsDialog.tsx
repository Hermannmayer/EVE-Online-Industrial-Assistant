/** 工业策略配置弹窗：定价口径、挂买单净差价门槛、一键最优与排线策略、价格快照保存。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { MarketSourceSelect } from "../../../components/commerce/MarketSourceSelect";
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
            <MarketSourceSelect
              value={strategyDraft.mat_hub}
              onChange={(val) => setStrategyDraft((d) => ({ ...d, mat_hub: val }))}
              valueMode="hub_or_source_id"
              className="flex-1 min-w-[150px]"
            />
            <RhineSelect
              value={strategyDraft.mat_price_type}
              onChange={(val) => setStrategyDraft((d) => ({ ...d, mat_price_type: val as "sell" | "buy" | "tiered" }))}
              options={[
                { value: "tiered", label: t("industry.price.modeTiered") },
                ...priceTypes.map((pt) => ({ value: pt.value, label: priceTypeLabel(pt) })),
              ]}
              className="w-28"
            />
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
            <MarketSourceSelect
              value={strategyDraft.prod_hub}
              onChange={(val) => setStrategyDraft((d) => ({ ...d, prod_hub: val }))}
              valueMode="hub_or_source_id"
              className="flex-1 min-w-[150px]"
            />
            <RhineSelect
              value={strategyDraft.prod_price_type}
              onChange={(val) => setStrategyDraft((d) => ({ ...d, prod_price_type: val as "sell" | "buy" }))}
              options={priceTypes.map((pt) => ({ value: pt.value, label: priceTypeLabel(pt) }))}
              className="w-28"
            />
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
              <RhineSelect
                value={strategyDraft.target_child_hours}
                onChange={(val) => setStrategyDraft((d) => ({ ...d, target_child_hours: val }))}
                options={[
                  { value: "0", label: t("industry.strategy.noAutoParallel") },
                  { value: "12", label: t("industry.strategy.leHours", { hours: 12 }) },
                  { value: "24", label: t("industry.strategy.leDays", { days: 1 }) },
                  { value: "48", label: t("industry.strategy.leDays", { days: 2 }) },
                  { value: "72", label: t("industry.strategy.leDays", { days: 3 }) },
                  { value: "168", label: t("industry.strategy.leDays", { days: 7 }) },
                  { value: "336", label: t("industry.strategy.leDays", { days: 14 }) },
                  { value: "720", label: t("industry.strategy.leDays", { days: 30 }) },
                ]}
                className="w-full"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.strategy.bpReuse")}</span>
              <RhineSelect
                value={strategyDraft.bp_reuse_strategy}
                onChange={(val) =>
                  setStrategyDraft((d) => ({
                    ...d,
                    bp_reuse_strategy: val as "slot_saver" | "speed" | "clear_scraps",
                  }))
                }
                options={[
                  { value: "slot_saver", label: t("industry.strategy.bpReuseOption.slotSaver") },
                  { value: "speed", label: t("industry.strategy.bpReuseOption.speed") },
                  { value: "clear_scraps", label: t("industry.strategy.bpReuseOption.clearScraps") },
                ]}
                className="w-full"
              />
            </label>
          </div>
        </div>
      </div>
    </RhineDialog>
  );
};
