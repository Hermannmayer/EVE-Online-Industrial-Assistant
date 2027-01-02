/** LP 商店兑换率表与 BPC 原料缺口表的列定义纯函数。 */

import type { TFunction } from "i18next";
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
  selectedStationCorpId?: number;
  onOpenBpcPanel: (row: LpRow) => void;
  onOpenCorpStations?: (corpId: number, corpName: string) => void;
  onSelectItem?: LpStorePaneProps["onSelectItem"];
  onAskAi?: LpStorePaneProps["onAskAi"];
  t: TFunction;
}

export function buildLpColumns({
  favoriteCorps,
  onToggleFavCorp,
  priceBasis,
  selectedOfferId,
  selectedStationCorpId,
  onOpenBpcPanel,
  onOpenCorpStations,
  onSelectItem,
  t,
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
            title={
              isFav
                ? t("monitor.lp.unfavoriteCorpPlain", { name: row.corp_name })
                : t("monitor.lp.favoriteCorpPlain", { name: row.corp_name })
            }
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
      header: t("monitor.lp.colItem"),
      accessorKey: "name",
      size: 220,
      meta: {
        stretch: true,
        tooltip: (row) =>
          t("monitor.lp.nameTooltip", {
            name: row.name,
            bpcSuffix: row.offer_type === "bpc" ? t("monitor.lp.bpcNameSuffix") : "",
            corp: row.corp_name,
          }),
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
                else onSelectItem?.(row.product_type_id && row.product_type_id > 0 ? row.product_type_id : row.type_id, row.product_name || row.name);
              }}
            >
              {row.name}
            </button>
            {row.ak_cost != null && row.ak_cost > 0 && (
              <RhineBadge tone="cyan" className="shrink-0 py-0 text-[10px]">
                AK {fmtNum(row.ak_cost, 0)}
              </RhineBadge>
            )}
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
      header: t("monitor.lp.colCorpFaction"),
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
      header: t("monitor.lp.colLpCost"),
      accessorKey: "lp_cost",
      size: 80,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtNum(c.getValue() as number)}</span>,
    },
    {
      id: "isk_cost",
      header: t("monitor.lp.colCashIsk"),
      accessorKey: "isk_cost",
      size: 86,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtIsk(c.getValue() as number)}</span>,
    },
    {
      id: "bpc_cost",
      header: t("monitor.lp.colMaterialBpcFee"),
      accessorFn: (row) => Number(row.req_cost ?? 0) + Number(row.build_cost ?? 0),
      size: 98,
      meta: {
        numeric: true,
        align: "right",
        tooltip: (row) =>
          t("monitor.lp.bpcCostTooltip", {
            req: fmtIsk(row.req_cost ?? 0),
            build: fmtIsk(row.build_cost ?? 0),
            install: fmtIsk(row.install_fee ?? 0),
          }),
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
      header: priceBasis === "buy" ? t("monitor.lp.colBuyPriceProduct") : t("monitor.lp.colSellPriceProduct"),
      accessorFn: (row) => (priceBasis === "buy" ? row.buy_price : row.sell_price),
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => fmtIsk(c.getValue() as number | null),
    },
    {
      id: "isk_per_lp",
      header: priceBasis === "buy" ? t("monitor.lp.colInstantIskPerLp") : t("monitor.lp.colOrderIskPerLp"),
      accessorKey: "isk_per_lp",
      size: 96,
      meta: {
        numeric: true,
        align: "right",
        tooltip: (row) =>
          t("monitor.lp.iskPerLpTooltip", {
            base: fmtNum(row.isk_per_lp, 0),
            order: fmtNum(row.order_isk_per_lp, 0),
            instant: fmtNum(row.instant_isk_per_lp, 0),
          }),
      },
      cell: (c) => {
        const v = Number(c.getValue() ?? 0);
        return <span className={`font-semibold ${valueToneClass(v)}`}>{fmtNum(v, 0)}</span>;
      },
    },
    {
      id: "instant_isk_per_lp",
      header: t("monitor.lp.colInstantIskPerLp"),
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
      header: t("monitor.lp.colNetProfit"),
      accessorKey: "net_profit",
      size: 96,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = Number(c.getValue() ?? 0);
        return <span className={valueToneClass(v)}>{fmtSignedIsk(v)}</span>;
      },
    },
    {
      id: "daily_vol_30d",
      header: t("monitor.lp.colDailyVol30d"),
      accessorFn: (row) => row.daily_vol_30d ?? 0,
      size: 74,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtNum(c.getValue() as number, 1)}</span>,
    },
    {
      id: "daily_isk_30d",
      header: t("monitor.lp.colDailyIsk30d"),
      accessorFn: (row) => row.daily_isk_30d ?? row.daily_isk ?? 0,
      size: 94,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtIsk(c.getValue() as number)}</span>,
    },
    {
      id: "liquidity_score",
      header: t("monitor.lp.colLiquidityReliability"),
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
                {t("monitor.common.low")}
              </RhineBadge>
            ) : (
              <RhineBadge tone="green" className="py-0 px-1 text-[10px]">
                {t("monitor.lp.reliableStable")}
              </RhineBadge>
            )}
          </div>
        );
      },
    },
    {
      id: "actions",
      header: t("monitor.common.actions"),
      size: 168,
      enableSorting: false,
      meta: { align: "right" },
      cell: (c) => {
        const row = c.row.original;
        const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
        return (
          <div className="inline-flex items-center gap-1">
            {onOpenCorpStations && row.corp_id > 0 && (
              <RhineButton
                size="compact"
                variant={selectedStationCorpId === row.corp_id ? "primary" : "default"}
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenCorpStations(row.corp_id, row.corp_name);
                }}
              >
                {t("monitor.lp.exchangeStationsShort")}
              </RhineButton>
            )}
            {isBpc && (
              <RhineButton
                size="compact"
                variant={selectedOfferId === row.offer_id ? "primary" : "default"}
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenBpcPanel(row);
                }}
              >
                {t("monitor.lp.breakdown")}
              </RhineButton>
            )}
            <RhineButton
              size="compact"
              onClick={(e) => {
                e.stopPropagation();
                const isBpcItem = String(row.offer_type || "").toLowerCase() === "bpc";
                const tid = isBpcItem && row.product_type_id && row.product_type_id > 0 ? row.product_type_id : row.type_id;
                const nm = isBpcItem && row.product_name ? row.product_name : row.name;
                onSelectItem?.(tid, nm);
              }}
            >
              {t("monitor.common.kline")}
            </RhineButton>
          </div>
        );
      },
    },
  ];
}

export function buildBpcMaterialColumns(t: TFunction): ColumnDef<BpcMaterialRow, unknown>[] {
  return [
    { header: t("monitor.lp.colMaterialName"), accessorKey: "name", size: 220, meta: { stretch: true } },
    {
      header: t("monitor.lp.colRequiredQty"),
      accessorKey: "required_qty",
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => fmtNum(c.getValue() as number),
    },
    {
      header: t("monitor.lp.colHangarQty"),
      accessorKey: "in_hangar_qty",
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtNum(c.getValue() as number)}</span>,
    },
    {
      header: t("monitor.lp.colMissingQty"),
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
      header: t("monitor.lp.colUnitPrice"),
      accessorKey: "unit_price",
      size: 100,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtIsk(c.getValue() as number, 2)}</span>,
    },
    {
      header: t("monitor.lp.colMissingCost"),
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
