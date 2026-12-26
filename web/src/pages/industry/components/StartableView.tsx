/** 可开工反查视图：机库/活动筛选、刷新、批量填充入口与可开工列表表格列。 */

import React, { useMemo } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton, RhineCard } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import type { HangarOption, StartableItem } from "../types";

export interface StartableViewProps {
  startableItems: StartableItem[];
  startableHangarId: number;
  hangars: HangarOption[];
  startableActivity: "manufacturing" | "reaction";
  onlyStartable: boolean;
  startableLoading: boolean;
  onHangarChange: (id: number) => void;
  onActivityChange: (value: "manufacturing" | "reaction") => void;
  onOnlyStartableChange: (value: boolean) => void;
  onReload: () => void;
  onOpenFill: () => void;
  onAskAi: () => void;
  onFillItem: (item: StartableItem) => void;
}

export const StartableView: React.FC<StartableViewProps> = ({
  startableItems,
  startableHangarId,
  hangars,
  startableActivity,
  onlyStartable,
  startableLoading,
  onHangarChange,
  onActivityChange,
  onOnlyStartableChange,
  onReload,
  onOpenFill,
  onAskAi,
  onFillItem,
}) => {
  const startableCols = useMemo<ColumnDef<StartableItem, unknown>[]>(
    () => [
      {
        header: "图标",
        id: "icon",
        size: 44,
        enableSorting: false,
        cell: (c) => (
          <ItemIcon typeId={c.row.original.product_type_id} size={24} />
        ),
      },
      { header: "产品", accessorKey: "name", size: 240, meta: { stretch: true } },
      {
        header: "ME/TE",
        id: "mete",
        size: 74,
        accessorFn: (r) => r.me_level * 100 + r.te_level,
        cell: (c) => `${c.row.original.me_level}/${c.row.original.te_level}`,
      },
      {
        header: "可跑",
        accessorKey: "runs",
        size: 76,
        meta: { align: "right", numeric: true },
        cell: (c) => (
          <span className={Number(c.getValue()) > 0 ? "text-[var(--accent-green)] font-medium" : "text-[var(--text-secondary)]"}>
            {fmtNum(Number(c.getValue()))}
          </span>
        ),
      },
      {
        header: "缺口",
        accessorKey: "missing_count",
        size: 70,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue());
          return <span className={v > 0 ? "text-[var(--accent-yellow)]" : "text-[var(--accent-green)]"}>{v}</span>;
        },
      },
      {
        header: "材料数",
        accessorKey: "material_count",
        size: 76,
        meta: { align: "right", numeric: true },
      },
      {
        header: "操作",
        id: "act",
        size: 86,
        enableSorting: false,
        cell: (c) => (
          <RhineButton
            size="compact"
            variant="primary"
            disabled={c.row.original.runs <= 0}
            onClick={() => onFillItem(c.row.original)}
          >
            排产
          </RhineButton>
        ),
      },
    ],
    [onFillItem]
  );

  return (
    <div className="flex flex-col flex-1 min-h-0">
      <div className="flex items-center gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-dark)] shrink-0 flex-wrap text-[12px]">
        <span className="text-[var(--text-secondary)]">材料机库</span>
        <select
          value={startableHangarId}
          onChange={(e) => onHangarChange(Number(e.target.value))}
          className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[11px]"
        >
          {hangars.length === 0 ? (
            <option value={0}>默认机库</option>
          ) : (
            hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))
          )}
        </select>
        <select
          value={startableActivity}
          onChange={(e) => onActivityChange(e.target.value as "manufacturing" | "reaction")}
          className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[11px]"
        >
          <option value="manufacturing">制造</option>
          <option value="reaction">反应</option>
        </select>
        <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] cursor-pointer">
          <input
            type="checkbox"
            checked={onlyStartable}
            onChange={(e) => onOnlyStartableChange(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          仅看立即可开工
        </label>
        <RhineButton size="compact" icon="arrows-clockwise" onClick={onReload} disabled={startableLoading}>
          {startableLoading ? "反查中..." : "刷新反查"}
        </RhineButton>
        <RhineButton size="compact" variant="primary" onClick={onOpenFill}>
          批量从库存填充 ({startableItems.filter((i) => i.runs > 0).length})
        </RhineButton>
        <RhineButton
          size="compact"
          icon="star"
          className="ml-auto"
          onClick={onAskAi}
        >
          AI 推荐组合
        </RhineButton>
      </div>
      <RhineCard className="flex-1 min-h-0 border-0 rounded-none">
        <RhineDataTable
          data={startableItems}
          columns={startableCols}
          persistKey="industry_startable_v2"
          getRowId={(r) => `${r.product_type_id}_${r.blueprint_type_id}`}
          showSearchBar
          searchPlaceholder="筛选可开工产品..."
          emptyText={startableLoading ? "正在反查库存可开工蓝图..." : "当前机库库存无可开工候选"}
        />
      </RhineCard>
    </div>
  );
};
