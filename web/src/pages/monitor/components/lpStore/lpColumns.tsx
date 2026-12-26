/** LP 商店兑换率表与 BPC 原料缺口表的列定义纯函数。 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";
import type { BpcMaterialRow, LpPriceBasis, LpRow, LpStorePaneProps } from "../../types/lpStore";
import { fmtSignedIsk, valueToneClass } from "./lpFormat";

export interface LpColumnsOptions {
  favoriteCorps: string[];
  onToggleFavCorp: (corpName: string) => void;
  priceBasis: LpPriceBasis;
  selectedOfferId?: number;
  onOpenBpcPanel: (row: LpRow) => void;
  onSelectItem?: LpStorePaneProps["onSelectItem"];
  onAskAi?: LpStorePaneProps["onAskAi"];
}

export function buildLpColumns({
  favoriteCorps,
  onToggleFavCorp,
  priceBasis,
  selectedOfferId,
  onOpenBpcPanel,
  onSelectItem,
  onAskAi,
}: LpColumnsOptions): ColumnDef<LpRow, unknown>[] {
  return [
    {
      id: "fav",
      header: "★",
      size: 38,
      enableSorting: false,
      meta: { align: "center" },
      cell: (c) => {
        const row = c.row.original;
        const isFav = favoriteCorps.includes(row.corp_name) || Boolean(row.is_favorite_corp);
        return (
          <button
            type="button"
            title={isFav ? `取消收藏 ${row.corp_name}` : `收藏军团 ${row.corp_name}`}
            onClick={(e) => {
              e.stopPropagation();
              onToggleFavCorp(row.corp_name);
            }}
            className={`cursor-pointer text-[14px] leading-none ${
              isFav ? "text-[var(--accent-yellow)]" : "text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
            }`}
          >
            {isFav ? "★" : "☆"}
          </button>
        );
      },
    },
    {
      id: "name",
      header: "兑换物品",
      accessorKey: "name",
      size: 220,
      meta: {
        stretch: true,
        tooltip: (row) => `${row.name}${row.offer_type === "bpc" ? " (BPC 蓝图造船)" : ""} · ${row.corp_name}`,
      },
      cell: (c) => {
        const row = c.row.original;
        const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
        return (
          <div className="flex items-center gap-1.5 min-w-0">
            {row.type_id > 0 && (
              <img
                src={row.icon_url || `/api/icons/${row.type_id}.png`}
                alt=""
                width={18}
                height={18}
                loading="lazy"
                className="shrink-0 w-[18px] h-[18px] rounded-[2px] bg-[var(--bg-dark)] object-contain"
                onError={(e) => {
                  (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                }}
              />
            )}
            {isBpc && (
              <RhineBadge tone="yellow" className="shrink-0 py-0 text-[10px]">
                BPC
              </RhineBadge>
            )}
            <button
              type="button"
              className="truncate text-left text-[var(--primary)] hover:underline cursor-pointer min-w-0"
              onClick={(e) => {
                e.stopPropagation();
                if (isBpc) onOpenBpcPanel(row);
                else onSelectItem?.(row.type_id, row.name);
              }}
            >
              {row.name}
            </button>
            {row.quantity > 1 && (
              <span className="shrink-0 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                ×{row.quantity}
              </span>
            )}
          </div>
        );
      },
    },
    {
      id: "corp_name",
      header: "军团 / 势力",
      accessorKey: "corp_name",
      size: 145,
      meta: {
        tooltip: (row) => `${row.corp_name} · ${row.faction}`,
      },
      cell: (c) => {
        const row = c.row.original;
        return (
          <span className="text-[var(--text-secondary)] truncate">
            {row.corp_name}
            {row.faction ? ` · ${row.faction}` : ""}
          </span>
        );
      },
    },
    {
      id: "lp_cost",
      header: "LP消耗",
      accessorKey: "lp_cost",
      size: 80,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtNum(c.getValue() as number)}</span>,
    },
    {
      id: "isk_cost",
      header: "现金ISK",
      accessorKey: "isk_cost",
      size: 86,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtIsk(c.getValue() as number)}</span>,
    },
    {
      id: "bpc_cost",
      header: "材料/BPC费",
      accessorFn: (row) => Number(row.req_cost ?? 0) + Number(row.build_cost ?? 0),
      size: 98,
      meta: {
        numeric: true,
        align: "right",
        tooltip: (row) =>
          `附加材料：${fmtIsk(row.req_cost ?? 0)} ISK\nBPC制造BOM：${fmtIsk(row.build_cost ?? 0)} ISK\n安装费：${fmtIsk(row.install_fee ?? 0)} ISK`,
      },
      cell: (c) => {
        const row = c.row.original;
        const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
        const total = Number(c.getValue() || 0);
        return (
          <span className={isBpc && total > 0 ? "text-[var(--accent-orange)]" : "text-[var(--text-secondary)]"}>
            {total > 0 ? fmtIsk(total) : "—"}
          </span>
        );
      },
    },
    {
      id: "market_price",
      header: priceBasis === "buy" ? "买价(成品)" : "卖价(成品)",
      accessorFn: (row) => (priceBasis === "buy" ? row.buy_price : row.sell_price),
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => fmtIsk(c.getValue() as number | null),
    },
    {
      id: "isk_per_lp",
      header: "挂单ISK/LP",
      accessorFn: (row) => row.order_isk_per_lp ?? row.isk_per_lp,
      size: 96,
      meta: {
        numeric: true,
        align: "right",
        tooltip: (row) =>
          `主汇率 ISK/LP：${fmtNum(row.isk_per_lp, 0)}\n挂单 ISK/LP：${fmtNum(row.order_isk_per_lp, 0)}\n即时 ISK/LP：${fmtNum(row.instant_isk_per_lp, 0)}`,
      },
      cell: (c) => {
        const v = Number(c.getValue() ?? 0);
        return <span className={`font-semibold ${valueToneClass(v)}`}>{fmtNum(v, 0)}</span>;
      },
    },
    {
      id: "instant_isk_per_lp",
      header: "即时ISK/LP",
      accessorKey: "instant_isk_per_lp",
      size: 92,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = Number(c.getValue() ?? 0);
        const cls = v > 0 ? "text-[var(--accent-cyan)]" : v < 0 ? "text-[var(--accent-red)]" : "text-[var(--text-secondary)]";
        return <span className={cls}>{fmtNum(v, 0)}</span>;
      },
    },
    {
      id: "net_profit",
      header: "净利",
      accessorKey: "net_profit",
      size: 96,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = Number(c.getValue() ?? 0);
        return <span className={valueToneClass(v)}>{fmtSignedIsk(v)}</span>;
      },
    },
    {
      id: "daily_isk_30d",
      header: "日成交(30d)",
      accessorFn: (row) => row.daily_isk_30d ?? row.daily_isk ?? 0,
      size: 94,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtIsk(c.getValue() as number)}</span>,
    },
    {
      id: "liquidity_score",
      header: "流动性/可靠",
      accessorKey: "liquidity_score",
      size: 98,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const row = c.row.original;
        const score = Number(row.liquidity_score ?? 0);
        return (
          <div className="inline-flex items-center gap-1">
            <span className="text-[var(--text-secondary)] tabular-nums">{Math.round(score)}</span>
            {row.reliable === false ? (
              <RhineBadge tone="red" className="py-0 px-1 text-[10px]">
                低
              </RhineBadge>
            ) : (
              <RhineBadge tone="green" className="py-0 px-1 text-[10px]">
                稳
              </RhineBadge>
            )}
          </div>
        );
      },
    },
    {
      id: "actions",
      header: "操作",
      size: 168,
      enableSorting: false,
      meta: { align: "right" },
      cell: (c) => {
        const row = c.row.original;
        const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
        return (
          <div className="inline-flex items-center gap-1">
            {isBpc && (
              <RhineButton
                size="compact"
                variant={selectedOfferId === row.offer_id ? "primary" : "default"}
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenBpcPanel(row);
                }}
              >
                拆料
              </RhineButton>
            )}
            <RhineButton
              size="compact"
              onClick={(e) => {
                e.stopPropagation();
                onSelectItem?.(row.type_id, row.name);
              }}
            >
              K线
            </RhineButton>
            {onAskAi && (
              <RhineButton
                size="compact"
                onClick={(e) => {
                  e.stopPropagation();
                  onAskAi(
                    `请评估 LP 商店兑品「${row.name}」（军团 ${row.corp_name}，${row.lp_cost} LP，挂单 ${fmtNum(row.order_isk_per_lp, 0)} ISK/LP，即时 ${fmtNum(row.instant_isk_per_lp, 0)} ISK/LP，净利 ${fmtSignedIsk(row.net_profit)}，日成交 ${fmtIsk(row.daily_isk_30d ?? row.daily_isk)}）的兑换价值与流动性风险。`,
                    [{ id: String(row.type_id), label: row.name, type: "item" }]
                  );
                }}
              >
                问AI
              </RhineButton>
            )}
          </div>
        );
      },
    },
  ];
}

export function buildBpcMaterialColumns(): ColumnDef<BpcMaterialRow, unknown>[] {
  return [
    { header: "材料名称", accessorKey: "name", size: 220, meta: { stretch: true } },
    {
      header: "需求量",
      accessorKey: "required_qty",
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => fmtNum(c.getValue() as number),
    },
    {
      header: "机库库存",
      accessorKey: "in_hangar_qty",
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtNum(c.getValue() as number)}</span>,
    },
    {
      header: "缺口数量",
      accessorKey: "missing_qty",
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const q = Number(c.getValue() || 0);
        return (
          <span className={q > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--accent-green)]"}>
            {fmtNum(q)}
          </span>
        );
      },
    },
    {
      header: "单价",
      accessorKey: "unit_price",
      size: 100,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtIsk(c.getValue() as number, 2)}</span>,
    },
    {
      header: "缺口成本",
      accessorKey: "missing_cost",
      size: 110,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = Number(c.getValue() || 0);
        return <span className={v > 0 ? "text-[var(--accent-orange)]" : "text-[var(--text-secondary)]"}>{fmtIsk(v, 0)}</span>;
      },
    },
  ];
}
