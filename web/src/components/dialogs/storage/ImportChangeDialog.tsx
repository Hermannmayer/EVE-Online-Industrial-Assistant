/**
 * 物品导入完成后的核账变动表弹窗。
 */

import React, { useMemo } from "react";
import { fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton } from "../../ui/RhineControls";
import type { ImportChangeItem } from "./types";

export const ImportChangeDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  changes: ImportChangeItem[];
  addedCount?: number;
  movedCount?: number;
  title?: string;
}> = ({ open, onOpenChange, changes, addedCount = 0, movedCount = 0, title = "库存导入变动汇总" }) => {
  const headerText = useMemo(() => {
    if (!changes.length) {
      return `成功导入 ${addedCount} 条，数量/成本均无变化`;
    }
    const inc = changes.filter((c) => c.qty_delta > 0).length;
    const dec = changes.filter((c) => c.qty_delta < 0).length;
    const parts = [`共 ${changes.length} 项变化`];
    if (inc) parts.push(`增加 ${inc}`);
    if (dec) parts.push(`减少 ${dec}`);
    if (addedCount) parts.push(`成功导入 ${addedCount} 条`);
    if (movedCount) parts.push(`跨机库移动 ${movedCount} 条`);
    return parts.join("，");
  }, [changes, addedCount, movedCount]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle="RECONCILIATION SUMMARY"
      width={720}
      height={460}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          关闭
        </RhineButton>
      }
    >
      <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
        <div
          className="text-[var(--text-secondary)] px-1"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {headerText}
        </div>
        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
              <tr>
                <th className="px-2.5 py-1.5 text-left font-medium">名称</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-44">数量 前 → 后</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-48">成本 前 → 后</th>
              </tr>
            </thead>
            <tbody>
              {changes.length === 0 ? (
                <tr>
                  <td colSpan={3} className="p-8 text-center text-[var(--text-secondary)]">
                    无数量或成本变动记录
                  </td>
                </tr>
              ) : (
                changes.map((ch, idx) => {
                  const deltaCls =
                    ch.qty_delta > 0
                      ? "text-[var(--accent-green)]"
                      : ch.qty_delta < 0
                      ? "text-[var(--accent-red)]"
                      : "text-[var(--text-primary)]";
                  return (
                    <tr
                      key={`${ch.name}-${idx}`}
                      className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                    >
                      <td className="px-2.5 py-1.5 truncate max-w-[260px]" title={ch.name}>
                        {ch.name}
                      </td>
                      <td className={`px-2.5 py-1.5 text-right tabular-nums ${deltaCls}`}>
                        {fmtNum(ch.qty_before)} → {fmtNum(ch.qty_after)}
                      </td>
                      <td className="px-2.5 py-1.5 text-right tabular-nums text-[var(--text-secondary)]">
                        {fmtNum(ch.cost_before, 2)} → {fmtNum(ch.cost_after, 2)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </RhineDialog>
  );
};
