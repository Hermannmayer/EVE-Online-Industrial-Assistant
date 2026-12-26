/** 市场脉搏板块全量行情表的列定义工厂。 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtIsk } from "../../../../lib/api";
import { RhineButton } from "../../../../components/ui/RhineControls";
import type { CatalogRow } from "../../types/pulse";
import { fmtPct, pctTone } from "./pulseFormat";

/** 构建板块目录表的列定义，roleFilter 决定是否包含制造毛利列。 */
export function buildCatalogColumns({
  roleFilter,
  loadKlineForItem,
  onSelectItem,
}: {
  roleFilter: "product" | "material";
  loadKlineForItem: (typeId: number, name: string) => Promise<void>;
  onSelectItem: (typeId: number, name: string) => void;
}): ColumnDef<CatalogRow, unknown>[] {
  const cols: ColumnDef<CatalogRow, unknown>[] = [
    {
      accessorKey: "name",
      header: "名称",
      size: 130,
      meta: { stretch: true },
      cell: ({ row }) => (
        <span className="truncate font-medium text-[var(--text-primary)]">{row.original.name}</span>
      ),
    },
    {
      accessorKey: "price",
      header: "现价",
      size: 74,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtIsk(getValue() as number | null),
    },
    {
      accessorKey: "chg_1d",
      header: "日%",
      size: 62,
      meta: { numeric: true },
      cell: ({ getValue }) => {
        const v = getValue() as number | null;
        return <span className={pctTone(v)}>{fmtPct(v, 1)}</span>;
      },
    },
    {
      accessorKey: "chg_7d",
      header: "7日%",
      size: 64,
      meta: { numeric: true },
      cell: ({ getValue }) => {
        const v = getValue() as number | null;
        return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v, 1)}</span>;
      },
    },
  ];

  if (roleFilter === "product") {
    cols.push({
      accessorKey: "margin_pct",
      header: "制造毛利",
      size: 72,
      meta: { numeric: true },
      cell: ({ getValue }) => {
        const v = getValue() as number | null;
        return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v, 1)}</span>;
      },
    });
  }

  cols.push(
    {
      accessorKey: "daily_isk",
      header: "成交额",
      size: 72,
      meta: { numeric: true },
      cell: ({ getValue }) => (
        <span className="text-[var(--text-secondary)]">{fmtIsk(getValue() as number | null)}</span>
      ),
    },
    {
      id: "actions",
      header: "操作",
      size: 102,
      enableSorting: false,
      cell: ({ row }) => {
        const r = row.original;
        return (
          <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
            <RhineButton
              size="compact"
              onClick={() => void loadKlineForItem(r.type_id, r.name)}
              title="切换到单品 K 线"
            >
              K线
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => onSelectItem(r.type_id, r.name)}
              title="打开详情抽屉"
            >
              详情
            </RhineButton>
          </div>
        );
      },
    }
  );
  return cols;
}
