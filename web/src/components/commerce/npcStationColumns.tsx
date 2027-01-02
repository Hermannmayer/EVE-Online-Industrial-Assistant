/** NPC 空间站列表（LP 兑换地点 / 原图 NPC 卖家）的共享列定义纯函数。 */

import type { TFunction } from "i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineBadge } from "../ui/RhineControls";

export interface NpcStationLike {
  station_id: number;
  station_name: string;
  solar_system_id: number;
  solar_system_name: string;
  security: number;
  security_band: string;
  region_id: number;
  region_name: string;
  corp_id: number;
  corp_name: string;
  highsec_jumps?: number | null;
  shortest_jumps?: number | null;
}

export interface NpcStationColumnsOptions {
  showCorpColumn?: boolean;
  onCopyStation: (stationName: string) => void;
  t: TFunction;
}

function securityTone(band: string): "green" | "yellow" | "red" {
  if (band === "highsec") return "green";
  if (band === "lowsec") return "yellow";
  return "red";
}

export function buildNpcStationColumns<T extends NpcStationLike>({
  showCorpColumn = false,
  onCopyStation,
  t,
}: NpcStationColumnsOptions): ColumnDef<T, unknown>[] {
  const cols: ColumnDef<T, unknown>[] = [
    {
      id: "station_name",
      header: t("monitor.lp.colStationName"),
      accessorKey: "station_name",
      size: 280,
      meta: {
        stretch: true,
        tooltip: (row) => t("monitor.lp.clickCopyStationTooltip", { name: row.station_name }),
      },
      cell: (c) => {
        const row = c.row.original;
        return (
          <button
            type="button"
            className="truncate text-left text-[var(--primary)] hover:underline cursor-pointer max-w-full"
            onClick={(e) => {
              e.stopPropagation();
              onCopyStation(row.station_name);
            }}
          >
            {row.station_name}
          </button>
        );
      },
    },
  ];

  if (showCorpColumn) {
    cols.push({
      id: "corp_name",
      header: t("monitor.lp.colNpcCorp"),
      accessorKey: "corp_name",
      size: 150,
      cell: (c) => <span className="truncate text-[var(--text-secondary)]">{String(c.getValue() || "")}</span>,
    });
  }

  cols.push(
    {
      id: "solar_system_name",
      header: t("monitor.lp.colSolarSystem"),
      accessorKey: "solar_system_name",
      size: 115,
      cell: (c) => <span className="truncate">{String(c.getValue() || "")}</span>,
    },
    {
      id: "region_name",
      header: t("monitor.lp.colRegion"),
      accessorKey: "region_name",
      size: 115,
      cell: (c) => <span className="truncate text-[var(--text-secondary)]">{String(c.getValue() || "")}</span>,
    },
    {
      id: "security",
      header: t("monitor.lp.colSecurity"),
      accessorKey: "security",
      size: 70,
      meta: { numeric: true, align: "center" },
      cell: (c) => {
        const row = c.row.original;
        return (
          <RhineBadge tone={securityTone(row.security_band)} className="py-0 px-1.5 tabular-nums">
            {Number(row.security).toFixed(1)}
          </RhineBadge>
        );
      },
    },
    {
      id: "highsec_jumps",
      header: t("monitor.lp.colHighsecJumps"),
      accessorFn: (row) => (row.highsec_jumps == null ? 9999 : row.highsec_jumps),
      size: 84,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const j = c.row.original.highsec_jumps;
        if (j == null) return <span className="text-[var(--text-secondary)]">—</span>;
        return (
          <span className={j === 0 ? "text-[var(--accent-green)] font-semibold tabular-nums" : "tabular-nums"}>
            {t("monitor.lp.jumpsUnit", { n: j })}
          </span>
        );
      },
    },
    {
      id: "shortest_jumps",
      header: t("monitor.lp.colShortestJumps"),
      accessorFn: (row) => (row.shortest_jumps == null ? 9999 : row.shortest_jumps),
      size: 84,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const j = c.row.original.shortest_jumps;
        if (j == null) return <span className="text-[var(--text-secondary)]">—</span>;
        return <span className="text-[var(--text-secondary)] tabular-nums">{t("monitor.lp.jumpsUnit", { n: j })}</span>;
      },
    }
  );

  return cols;
}
