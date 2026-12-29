/** 市场脉搏单品详情抽屉的上游 BOM 传导链表格。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../../lib/api";
import { RhineCard } from "../../../../components/ui/RhineControls";
import type { ItemDetailPayload } from "../../types/pulse";
import { fmtPct, pctTone } from "./pulseFormat";

export const PulseTransmissionTable: React.FC<{
  data: ItemDetailPayload | null;
  loading: boolean;
  onSelectItem?: (typeId: number, name: string) => void;
}> = ({ data, loading, onSelectItem }) => {
  const { t } = useTranslation();
  return (
  <RhineCard title={t("monitor.pulse.transmissionTitle")}>
    <div className="overflow-x-auto">
      <table className="w-full border-collapse tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
        <thead>
          <tr className="border-b border-[var(--border)] bg-[var(--bg-surface-light)]/60 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
            <th className="text-left px-2.5 py-1.5 font-medium">{t("monitor.pulse.transmissionLevel")}</th>
            <th className="text-right px-2 py-1.5 font-medium">{t("monitor.pulse.quantity")}</th>
            <th className="text-right px-2 py-1.5 font-medium">{t("monitor.pulse.costShare")}</th>
            <th className="text-right px-2 py-1.5 font-medium">{t("monitor.common.chg30d")}</th>
            <th className="text-right px-2 py-1.5 font-medium">{t("monitor.pulse.chg90d")}</th>
            <th className="text-right px-2 py-1.5 font-medium">{t("monitor.pulse.chg180d")}</th>
            <th className="text-right px-2.5 py-1.5 font-medium">{t("monitor.common.basis")}</th>
          </tr>
        </thead>
        <tbody>
          {(data?.transmission_chain || []).map((row, idx) => {
            const indentPx = Math.max(0, (row.level || 1) - 1) * 12;
            const dev = row.item_deviation;
            const lagging = dev !== null && dev !== undefined ? Math.abs(dev) >= 3 : false;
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
                    {lagging && (
                      <span className="text-[var(--accent-yellow)]" title={t("monitor.pulse.deviationHint")}>
                        ⚠
                      </span>
                    )}
                    {row.level > 1 && <span className="text-[var(--text-secondary)]">└</span>}
                    <span className={lagging ? "text-[var(--accent-yellow)] font-semibold" : "text-[var(--text-primary)]"}>
                      {row.name}
                    </span>
                  </span>
                </td>
                <td className="px-2 py-1.5 text-right">
                  {row.qty !== null ? fmtNum(row.qty, 2) : "—"}
                  {row.parent_output_qty && row.parent_output_qty > 1 && (
                    <span className="text-[var(--text-secondary)] ml-0.5" style={{ fontSize: "var(--fs-xs)" }}>
                      /{row.parent_output_qty}
                    </span>
                  )}
                </td>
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
                {loading ? t("monitor.pulse.loadingTransmission") : t("monitor.pulse.noTransmissionChain")}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  </RhineCard>
  );
};
