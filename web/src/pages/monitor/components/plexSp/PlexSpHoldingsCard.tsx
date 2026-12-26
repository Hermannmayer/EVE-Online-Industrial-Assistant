/** PLEX、技能提取器与注入器的持仓成本卡片。 */

import React from "react";
import type { KeyboardEvent } from "react";
import { fmtIsk } from "../../../../lib/api";
import { RhineButton, RhineCard, RhineInput } from "../../../../components/ui/RhineControls";
import type { HoldingRow, HoldingsDraft } from "../../types/plexSp";
import { fmtSignedIsk, fmtSignedPct, valueToneClass } from "./plexSpFormat";

interface PlexSpHoldingsCardProps {
  holdingsRows: HoldingRow[];
  totalPnl: number | null | undefined;
  draft: HoldingsDraft;
  updateDraftField: (field: keyof HoldingsDraft, value: string) => void;
  handleHoldingKeyDown: (e: KeyboardEvent<HTMLInputElement>) => void;
  savingHoldings: boolean;
  commitHoldings: () => Promise<void>;
  syncFromAssets: () => Promise<void>;
}

export const PlexSpHoldingsCard: React.FC<PlexSpHoldingsCardProps> = ({
  holdingsRows,
  totalPnl,
  draft,
  updateDraftField,
  handleHoldingKeyDown,
  savingHoldings,
  commitHoldings,
  syncFromAssets,
}) => {
  return (
    <RhineCard
      title="我的持仓成本 vs 市场现价"
      className="shrink-0"
      extra={
        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            合计扣税浮盈/亏：
            <strong className={`ml-1 tabular-nums ${valueToneClass(totalPnl)}`}>
              {fmtSignedIsk(totalPnl, 0)}
            </strong>
          </span>
          <RhineButton size="compact" disabled={savingHoldings} onClick={() => void commitHoldings()}>
            保存持仓
          </RhineButton>
          <RhineButton size="compact" variant="primary" disabled={savingHoldings} onClick={() => void syncFromAssets()}>
            从机库同步持仓
          </RhineButton>
        </div>
      }
    >
      <div className="p-2 grid grid-cols-1 lg:grid-cols-3 gap-2">
        {(
          [
            { key: "plex", title: "PLEX", qtyField: "plexQty", costField: "plexCost", row: holdingsRows[0] },
            { key: "ext", title: "技能提取器", qtyField: "extQty", costField: "extCost", row: holdingsRows[1] },
            { key: "inj", title: "大型技能注入器", qtyField: "injQty", costField: "injCost", row: holdingsRows[2] },
          ] as const
        ).map((item) => {
          const r = item.row;
          return (
            <div
              key={item.key}
              className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] p-2 flex flex-col gap-1.5 min-w-0"
            >
              <div className="flex items-center justify-between gap-2" style={{ fontSize: "var(--fs-sm)" }}>
                <span className="text-[var(--text-bright)] font-semibold truncate">{item.title}</span>
                <span className={`tabular-nums font-semibold shrink-0 ${valueToneClass(r?.pnl_total)}`}>
                  {fmtSignedIsk(r?.pnl_total, 0)} ({fmtSignedPct(r?.pnl_pct, 1)})
                </span>
              </div>
              <div className="flex items-center gap-2 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                <span>现价：{fmtIsk(r?.market_price, 0)}</span>
                <span>单件浮盈：{fmtSignedIsk(r?.pnl_unit, 0)}</span>
              </div>
              <div className="flex items-center gap-2">
                <RhineInput
                  label="量"
                  type="number"
                  min={0}
                  value={draft[item.qtyField]}
                  onChange={(e) => updateDraftField(item.qtyField, e.target.value)}
                  onBlur={() => void commitHoldings()}
                  onKeyDown={handleHoldingKeyDown}
                  className="w-20 py-0.5 tabular-nums"
                />
                <RhineInput
                  label="均价"
                  type="number"
                  min={0}
                  placeholder="ISK"
                  value={draft[item.costField]}
                  onChange={(e) => updateDraftField(item.costField, e.target.value)}
                  onBlur={() => void commitHoldings()}
                  onKeyDown={handleHoldingKeyDown}
                  className="flex-1 min-w-0 w-full py-0.5 tabular-nums"
                />
              </div>
            </div>
          );
        })}
      </div>
    </RhineCard>
  );
};
