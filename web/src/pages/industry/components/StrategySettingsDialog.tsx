/** 工业策略配置弹窗：定价口径、挂买单净差价门槛、一键最优与排线策略、价格快照保存。 */

import React from "react";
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
  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="工业策略配置"
      subtitle="持久化到 settings.json，采购小助手、BOM 决策与「一键全部最优」共用"
      width={520}
      footer={
        <div className="flex items-center justify-between w-full">
          <RhineButton size="compact" onClick={onSavePrices}>
            保存价格快照
          </RhineButton>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
            <RhineButton
              variant="primary"
              disabled={strategySaving}
              onClick={onSave}
            >
              {strategySaving ? "保存中..." : "保存并应用"}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-4 text-[12px]">
        <div className="space-y-2">
          <div className="text-[11px] font-semibold text-[var(--text-secondary)]">定价口径</div>
          <div className="flex items-center gap-2">
            <span className="w-10 text-[var(--text-secondary)]">材料</span>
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
              <option value="tiered">智能分级</option>
              {priceTypes.map((pt) => (
                <option key={pt.value} value={pt.value}>{pt.label}</option>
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
              title="材料价格系数"
            />
          </div>
          <div className="flex items-center gap-2">
            <span className="w-10 text-[var(--text-secondary)]">成品</span>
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
                <option key={pt.value} value={pt.value}>{pt.label}</option>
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
              title="成品价格系数"
            />
          </div>
        </div>

        <div className="space-y-2 pt-3 border-t border-[var(--border)]/60">
          <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
            挂买单净差价门槛（智能分级下生效，未达标自动归入拖卖单）
          </div>
          <div className="grid grid-cols-3 gap-2">
            <label className="space-y-1">
              <div className="flex items-center justify-between gap-1">
                <span className="text-[11px] text-[var(--text-secondary)]">
                  买单中介费 (%)
                  {!buyBrokerIsManual && buyBrokerSource ? (
                    <span className="ml-1 text-[10px] text-[var(--accent-green)]">自动·{buyBrokerSource}</span>
                  ) : null}
                </span>
                {strategyDraft.buy_order_broker_pct.trim() !== "" && (
                  <button
                    type="button"
                    onClick={() => setStrategyDraft((d) => ({ ...d, buy_order_broker_pct: "" }))}
                    className="text-[10px] text-[var(--primary)] hover:underline cursor-pointer"
                  >
                    恢复读角色
                  </button>
                )}
              </div>
              <input
                type="number"
                step="0.05"
                min="0"
                max="10"
                placeholder={`自动 ${buyBrokerPct}%`}
                value={strategyDraft.buy_order_broker_pct}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, buy_order_broker_pct: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">最低净省钱率 (%)</span>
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
              <span className="text-[11px] text-[var(--text-secondary)]">最低净省钱额 (M)</span>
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
          <div className="text-[11px] font-semibold text-[var(--text-secondary)]">一键最优与排线策略</div>
          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">自制最低省钱比例 (%)</span>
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
              <span className="text-[11px] text-[var(--text-secondary)]">自制最低省钱额 (M)</span>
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
              <span className="text-[11px] text-[var(--text-secondary)]">子项目标工期上限</span>
              <select
                value={strategyDraft.target_child_hours}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, target_child_hours: e.target.value }))}
                className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
              >
                <option value="0">不自动拆并行</option>
                <option value="12">≤ 12 小时</option>
                <option value="24">≤ 1 天</option>
                <option value="48">≤ 2 天</option>
                <option value="72">≤ 3 天</option>
                <option value="168">≤ 7 天</option>
                <option value="336">≤ 14 天</option>
                <option value="720">≤ 30 天</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">蓝图复用策略</span>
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
                <option value="slot_saver">省槽位优先</option>
                <option value="speed">工期优先</option>
                <option value="clear_scraps">清仓零碎</option>
              </select>
            </label>
          </div>
        </div>
      </div>
    </RhineDialog>
  );
};
