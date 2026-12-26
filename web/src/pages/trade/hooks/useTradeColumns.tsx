/** 市场贸易套利页排行表的 12 列定义。 */

import React, { useMemo } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { RhineButton } from "../../../components/ui/RhineControls";
import { DASH } from "../constants";
import { formatOrderChange } from "../helpers";
import type { TradeRow, TradeSide } from "../types";

interface Params {
  srcRegion: string;
  dstRegion: string;
  fromSide: TradeSide;
  toSide: TradeSide;
  onAddToCart: (row: TradeRow) => void;
}

export function useTradeColumns({ srcRegion, dstRegion, fromSide, toSide, onAddToCart }: Params) {
  const { t } = useTranslation();

  /** 精确 12 列（1:1 对齐 ui_qml/models/trade_rank_model.py::COLUMNS）。 */
  return useMemo<ColumnDef<TradeRow, unknown>[]>(
    () => [
      {
        header: "",
        id: "icon",
        size: 36,
        enableSorting: false,
        enableHiding: false,
        meta: { align: "center" },
        cell: (c) => {
          const r = c.row.original;
          return r.icon_url ? (
            <img
              src={r.icon_url}
              alt=""
              width={20}
              height={20}
              loading="lazy"
              className="w-5 h-5 object-contain mx-auto"
              onError={(e) => {
                (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
              }}
            />
          ) : null;
        },
      },
      {
        header: t("trade.columns.chineseName"),
        id: "z",
        accessorFn: (r) => r.z || r.name || String(r.id),
        size: 170,
        meta: { align: "left", stretch: true },
        cell: (c) => <span className="truncate">{String(c.getValue() || DASH)}</span>,
      },
      {
        header: t("trade.columns.englishName"),
        id: "e",
        accessorFn: (r) => r.e || r.en_name || "",
        size: 190,
        meta: { align: "left" },
        cell: (c) => <span className="text-[var(--text-secondary)] truncate">{String(c.getValue() || "")}</span>,
      },
      {
        header: t("trade.columns.originPrice"),
        id: "pa",
        accessorKey: "pa",
        size: 112,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) =>
            t("trade.columns.tooltipOrigin", {
              region: srcRegion,
              side: t(fromSide === "sell" ? "trade.side.sell" : "trade.side.buy"),
              qty: fmtNum(r.va),
            }),
        },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return v ? fmtNum(v, 2) : DASH;
        },
      },
      {
        header: t("trade.columns.destinationPrice"),
        id: "pb",
        accessorKey: "pb",
        size: 112,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) =>
            t("trade.columns.tooltipDestination", {
              region: dstRegion,
              side: t(toSide === "sell" ? "trade.side.sell" : "trade.side.buy"),
              qty: fmtNum(r.vb),
            }),
        },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return v ? fmtNum(v, 2) : DASH;
        },
      },
      {
        header: t("trade.columns.spread"),
        id: "spread",
        accessorKey: "spread",
        size: 108,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) =>
            t("trade.columns.tooltipSpread", {
              spread: fmtNum(r.spread, 2),
              margin: Number(r.margin_pct ?? 0).toFixed(2),
            }),
        },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return fmtNum(v, 2);
        },
      },
      {
        header: t("trade.columns.volumePerUnit"),
        id: "v",
        accessorKey: "v",
        size: 92,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return v ? fmtNum(v, 2) : DASH;
        },
      },
      {
        header: t("trade.columns.profitPerM3"),
        id: "pm3",
        accessorKey: "pm3",
        size: 110,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          if (raw === null || raw === undefined || Number.isNaN(Number(raw))) {
            return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          }
          const v = Number(raw);
          const cls = v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : "";
          return <span className={cls}>{fmtNum(v, 2)}</span>;
        },
      },
      {
        header: t("trade.columns.orderChange"),
        id: "chg",
        accessorKey: "chg",
        size: 118,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) =>
            r.chg_days
              ? t("trade.columns.tooltipOrderChange", { days: r.chg_days })
              : t("trade.columns.tooltipNoOrderHistory"),
        },
        cell: (c) => {
          const raw = c.getValue();
          if (raw === null || raw === undefined || Number.isNaN(Number(raw))) {
            return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          }
          const v = Number(raw);
          const cls = v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : "";
          return <span className={cls}>{formatOrderChange(v)}</span>;
        },
      },
      {
        header: t("trade.columns.originDailyVolume"),
        id: "vola",
        accessorKey: "vola",
        size: 104,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          return raw === null || raw === undefined ? (
            <span className="text-[var(--text-secondary)]">{DASH}</span>
          ) : (
            fmtNum(Number(raw), 0)
          );
        },
      },
      {
        header: t("trade.columns.destinationDailyVolume"),
        id: "volb",
        accessorKey: "volb",
        size: 104,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          return raw === null || raw === undefined ? (
            <span className="text-[var(--text-secondary)]">{DASH}</span>
          ) : (
            fmtNum(Number(raw), 0)
          );
        },
      },
      {
        header: "",
        id: "action",
        size: 92,
        enableSorting: false,
        enableHiding: false,
        meta: { align: "center" },
        cell: (c) => (
          <RhineButton
            size="compact"
            onClick={(e) => {
              e.stopPropagation();
              void onAddToCart(c.row.original);
            }}
          >
            {t("trade.columns.addToCart")}
          </RhineButton>
        ),
      },
    ],
    [srcRegion, dstRegion, fromSide, toSide, onAddToCart, t]
  );
}
