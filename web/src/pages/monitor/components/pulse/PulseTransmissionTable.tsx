/** 市场脉搏单品详情抽屉的上游 BOM 传导链表格。 */

import React from "react";
import { fmtNum } from "../../../../lib/api";
import { RhineCard } from "../../../../components/ui/RhineControls";
import type { ItemDetailPayload } from "../../types/pulse";
import { fmtPct, pctTone } from "./pulseFormat";

export const PulseTransmissionTable: React.FC<{
  data: ItemDetailPayload | null;
  loading: boolean;
  onSelectItem?: (typeId: number, name: string) => void;
}> = ({ data, loading, onSelectItem }) => (
  <RhineCard title="上游 BOM 传导链（7 列）">
    <div className="overflow-x-auto">
      <table className="w-full border-collapse tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
        <thead>
          <tr className="border-b border-[var(--border)] bg-[var(--bg-surface-light)]/60 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
            <th className="text-left px-2.5 py-1.5 font-medium">传导层级（上游材料）</th>
            <th className="text-right px-2 py-1.5 font-medium">用量</th>
            <th className="text-right px-2 py-1.5 font-medium">成本占比</th>
            <th className="text-right px-2 py-1.5 font-medium">30日</th>
            <th className="text-right px-2 py-1.5 font-medium">90日</th>
            <th className="text-right px-2 py-1.5 font-medium">180日</th>
            <th className="text-right px-2.5 py-1.5 font-medium">口径</th>
          </tr>
        </thead>
        <tbody>
          {(data?.transmission_chain || []).map((row, idx) => {
            const indentPx = Math.max(0, (row.level || 1) - 1) * 12;
            const lagging = row.not_caught_up !== null && row.not_caught_up !== undefined && Math.abs(row.not_caught_up) >= 5;
            return (
              <tr
                key={`${row.typeId}-${row.level}-${idx}`}
                onClick={() => onSelectItem?.(row.typeId, row.name)}
                className={`border-b border-[var(--border)]/30 hover:bg-[var(--row-hover-bg)] ${
                  onSelectItem ? "cursor-pointer" : ""
                } ${
                  lagging
                    ? "bg-[var(--accent-yellow)]/15"
                    : idx % 2 === 1
                    ? "bg-[var(--row-stripe-bg)]"
                    : ""
                }`}
              >
                <td className="px-2.5 py-1.5">
                  <span style={{ paddingLeft: `${indentPx}px` }} className="inline-flex items-center gap-1">
                    {lagging && <span className="text-[var(--accent-yellow)]">⚠</span>}
                    {row.level > 1 && <span className="text-[var(--text-secondary)]">└</span>}
                    <span className={lagging ? "text-[var(--accent-yellow)] font-semibold" : "text-[var(--text-primary)]"}>
                      {row.name}
                    </span>
                  </span>
                </td>
                <td className="px-2 py-1.5 text-right">{row.qty !== null ? fmtNum(row.qty, 2) : "—"}</td>
                <td className="px-2 py-1.5 text-right">
                  {row.cost_share !== null ? `${(row.cost_share * 100).toFixed(1)}%` : "—"}
                </td>
                <td className={`px-2 py-1.5 text-right ${pctTone(row.chg30)}`}>{fmtPct(row.chg30, 1)}</td>
                <td className={`px-2 py-1.5 text-right ${pctTone(row.chg90)}`}>{fmtPct(row.chg90, 1)}</td>
                <td className={`px-2 py-1.5 text-right ${pctTone(row.chg180)}`}>{fmtPct(row.chg180, 1)}</td>
                <td className="px-2.5 py-1.5 text-right text-[var(--text-secondary)]">{row.source || "—"}</td>
              </tr>
            );
          })}
          {(!data || data.transmission_chain.length === 0) && (
            <tr>
              <td colSpan={7} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                {loading ? "展开上游传导链中..." : "（没有可展开的制造链）"}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  </RhineCard>
);
