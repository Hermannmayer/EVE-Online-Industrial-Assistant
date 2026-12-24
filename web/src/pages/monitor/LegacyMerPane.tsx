/**
 * 经典 MER 5 指数视图子面板（1:1 复刻 QML LegacyMerPane.qml + PulseIndexCards/PulseChartPanel/PulseMoverTables）：
 * 对接 GET /api/pulse/mer，含诊断条、5 指数切换卡、归一化曲线（MA7/点选钉住/区间统计）、广度背离、3 张明细表与 5 枢纽状态。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { apiGet, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { type ChartRangeSelection, RhineChartStage, RhineEChart } from "../../components/chart/RhineEChart";
import { RhineDataTable, type TableContextItem } from "../../components/table/RhineDataTable";
import { RhineBadge, RhineButton, RhineCard } from "../../components/ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";

interface MerCard {
  key: string;
  label: string;
  subtitle?: string;
  value: number | null;
  chg1: number | null;
  chg7: number | null;
  chg30: number | null;
  chg90: number | null;
  chg180: number | null;
  days: number;
  base_date: string | null;
}

interface MerPoint {
  date: string;
  raw_value: number;
  value: number;
  ma7?: number | null;
}

interface MerStats {
  count?: number;
  start?: number | null;
  end?: number | null;
  chg_pct?: number | null;
  max_drawdown_pct?: number | null;
}

interface MerSeries {
  key: string;
  label: string;
  color: string;
  points: MerPoint[];
  stats?: MerStats;
}

interface MerDiagnosis {
  text: string;
  tone?: string;
}

interface MerBreadth {
  date: string | null;
  advancers: number | null;
  decliners: number | null;
  unchanged: number | null;
  turnover: number | null;
  turnover_series?: Array<{ date: string; isk: number }>;
  turnover_chg_pct?: number | null;
  divergence?: boolean;
  divergence_message?: string;
}

interface MerMemberRow {
  typeId?: number;
  type_id?: number;
  name?: string;
  weight?: number | null;
  capped?: boolean;
  price?: number | null;
  chg30?: number | null;
  source?: string;
}

interface MerMoverRow {
  typeId?: number;
  type_id?: number;
  name?: string;
  price?: number | null;
  chg?: number | null;
  volume?: number | null;
  volume_ratio?: number | null;
  qualified?: boolean;
  extreme?: boolean;
  thin?: boolean;
  index_keys?: string[];
}

interface MerHubStatus {
  hub: string;
  days: number;
  last: string;
  short: boolean;
}

interface MerResponse {
  region_id: number;
  days: number;
  selected_key: string;
  show_ma7: boolean;
  cards: MerCard[];
  series: MerSeries[];
  diagnosis: MerDiagnosis[];
  breadth: MerBreadth;
  tables: {
    members: MerMemberRow[];
    qualified_movers: MerMoverRow[];
    market_movers: MerMoverRow[];
  };
  hubs: MerHubStatus[];
}

type TableViewTab = "members" | "qualified_movers" | "market_movers" | "all";

const DAY_OPTIONS = [
  { days: 90, label: "近 90 天" },
  { days: 180, label: "近 180 天" },
  { days: 365, label: "近 365 天" },
] as const;

function cleanItemName(name: string): string {
  return name.replace(/\*+$/g, "").trim();
}

function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
  const n = Number(v);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

function pctToneClass(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "text-[var(--text-secondary)]";
  if (v > 0.01) return "text-[var(--accent-green)]";
  if (v < -0.01) return "text-[var(--accent-red)]";
  return "text-[var(--text-secondary)]";
}

function diagToneClass(tone: string | undefined): string {
  const t = String(tone || "").toLowerCase();
  if (t.includes("green") || t === "positive" || t === "ok") return "text-[var(--accent-green)]";
  if (t.includes("red") || t === "danger" || t === "negative") return "text-[var(--accent-red)]";
  if (t.includes("yellow") || t.includes("orange") || t === "warn") return "text-[var(--accent-yellow)]";
  if (t.includes("cyan") || t === "info") return "text-[var(--accent-cyan)]";
  return "text-[var(--text-primary)]";
}

function rowTid(row: { typeId?: number; type_id?: number }): number {
  return Number(row.typeId ?? row.type_id ?? 0) || 0;
}

export const LegacyMerPane: React.FC<{
  regionId: number;
  refreshToken?: number;
  onSelectItem?: (typeId: number, name: string) => void;
}> = ({ regionId, refreshToken = 0, onSelectItem }) => {
  const pushToast = useShellStore((s) => s.pushToast);

  const [days, setDays] = useState<number>(180);
  const [selectedKey, setSelectedKey] = useState<string>("cpi");
  const [showMa7, setShowMa7] = useState<boolean>(false);
  const [tableTab, setTableTab] = useState<TableViewTab>("members");
  const [loading, setLoading] = useState<boolean>(false);
  const [data, setData] = useState<MerResponse | null>(null);
  const [pinnedDateIdx, setPinnedDateIdx] = useState<number | null>(null);
  const [rangeSel, setRangeSel] = useState<ChartRangeSelection | null>(null);

  const loadMer = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({
        region_id: String(regionId || 10000002),
        days: String(days),
        key: selectedKey,
        show_ma7: String(showMa7),
      });
      const res = await apiGet<MerResponse>(`/api/pulse/mer?${qs.toString()}`);
      setData(res);
      setPinnedDateIdx(null);
      setRangeSel(null);
    } catch (err) {
      pushToast("经典 MER 指标", `加载失败：${String(err)}`, "error");
    } finally {
      setLoading(false);
    }
  }, [regionId, days, selectedKey, showMa7, pushToast]);

  useEffect(() => {
    void loadMer();
  }, [loadMer, refreshToken]);

  const seriesList = data?.series ?? [];
  const activeSeries = useMemo(() => {
    if (!seriesList.length) return null;
    return seriesList.find((s) => s.key.toLowerCase() === selectedKey.toLowerCase()) ?? seriesList[0];
  }, [seriesList, selectedKey]);

  const allDates = useMemo(() => {
    if (activeSeries?.points?.length) return activeSeries.points.map((p) => p.date);
    return seriesList[0]?.points?.map((p) => p.date) ?? [];
  }, [activeSeries, seriesList]);

  const chartOption = useMemo<echarts.EChartsOption>(() => {
    const lineSeries: echarts.SeriesOption[] = seriesList.map((s) => {
      const isActive = s.key.toLowerCase() === (activeSeries?.key ?? selectedKey).toLowerCase();
      return {
        name: s.label,
        type: "line",
        data: s.points.map((p) => p.value),
        smooth: false,
        showSymbol: false,
        lineStyle: {
          color: s.color,
          width: isActive ? 2.4 : 1.3,
          opacity: isActive ? 1 : 0.55,
        },
        emphasis: { focus: "series" },
        z: isActive ? 10 : 2,
      };
    });

    if (showMa7 && activeSeries?.points?.some((p) => p.ma7 !== null && p.ma7 !== undefined)) {
      lineSeries.push({
        name: `${activeSeries.label} MA7`,
        type: "line",
        data: activeSeries.points.map((p) => p.ma7 ?? null),
        smooth: true,
        showSymbol: false,
        lineStyle: {
          color: "#f5b82e",
          width: 1.6,
          type: "dashed",
        },
        z: 12,
      });
    }

    return {
      tooltip: {
        trigger: "axis",
      },
      legend: {
        top: 0,
        left: 10,
        textStyle: { fontSize: 10 },
      },
      dataZoom: [
        { type: "inside" },
        { type: "slider", bottom: 2, height: 14 },
      ],
      grid: { left: 56, right: 20, top: 32, bottom: 26 },
      xAxis: { type: "category", data: allDates },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { formatter: (v: number) => v.toFixed(1) },
      },
      series: lineSeries,
    };
  }, [seriesList, activeSeries, selectedKey, showMa7, allDates]);

  const pinnedRows = useMemo(() => {
    if (pinnedDateIdx === null || !allDates[pinnedDateIdx]) return [];
    const targetDate = allDates[pinnedDateIdx];
    return seriesList.map((s) => {
      const pt = s.points.find((p) => p.date === targetDate);
      return { key: s.key, label: s.label, color: s.color, pt };
    });
  }, [pinnedDateIdx, allDates, seriesList]);

  const rangeStatsRows = useMemo(() => {
    if (!rangeSel) return [];
    const from = Math.min(rangeSel.fromIdx, rangeSel.toIdx);
    const to = Math.max(rangeSel.fromIdx, rangeSel.toIdx);
    return seriesList.map((s) => {
      const slice = s.points.slice(from, to + 1);
      const start = slice[0]?.value ?? null;
      const end = slice[slice.length - 1]?.value ?? null;
      const chg = start && start > 0 && end !== null ? ((end - start) / start) * 100 : null;
      return { key: s.key, label: s.label, color: s.color, start, end, chg };
    });
  }, [rangeSel, seriesList]);

  const copyMultibuy = useCallback(
    (name: string) => {
      const clean = cleanItemName(name);
      if (!clean) return;
      void copyToClipboard(clean);
      pushToast("已复制 Multibuy", clean, "success");
    },
    [pushToast]
  );

  const memberColumns = useMemo<ColumnDef<MerMemberRow, unknown>[]>(
    () => [
      {
        header: "成分物品",
        accessorKey: "name",
        size: 230,
        meta: { stretch: true },
        cell: (c) => {
          const r = c.row.original;
          const tid = rowTid(r);
          const nm = String(r.name || tid);
          return (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                if (tid > 0) onSelectItem?.(tid, nm);
              }}
              className="text-left truncate text-[var(--text-bright)] hover:text-[var(--primary)] cursor-pointer max-w-full"
            >
              {nm}
            </button>
          );
        },
      },
      {
        header: "权重",
        accessorKey: "weight",
        size: 80,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null | undefined;
          return v !== null && v !== undefined && Number.isFinite(v) ? `${(v * 100).toFixed(2)}%` : "—";
        },
      },
      {
        header: "现价",
        accessorKey: "price",
        size: 110,
        meta: { numeric: true, align: "right" },
        cell: (c) => fmtIsk(c.getValue() as number | null, 2),
      },
      {
        header: "30日涨跌",
        accessorKey: "chg30",
        size: 95,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null;
          return <span className={pctToneClass(v)}>{fmtPct(v)}</span>;
        },
      },
      {
        header: "触顶",
        accessorKey: "capped",
        size: 72,
        meta: { align: "center" },
        cell: (c) => (c.getValue() ? <RhineBadge tone="yellow">已触顶</RhineBadge> : "—"),
      },
      {
        header: "来源",
        accessorKey: "source",
        size: 110,
        meta: { align: "right" },
        cell: (c) => <span className="text-[var(--text-secondary)]">{String(c.getValue() || "—")}</span>,
      },
    ],
    [onSelectItem]
  );

  const moverColumns = useMemo<ColumnDef<MerMoverRow, unknown>[]>(
    () => [
      {
        header: "物品",
        accessorKey: "name",
        size: 220,
        meta: { stretch: true },
        cell: (c) => {
          const r = c.row.original;
          const tid = rowTid(r);
          const nm = String(r.name || tid);
          return (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                if (tid > 0) onSelectItem?.(tid, nm);
              }}
              className="text-left truncate text-[var(--text-bright)] hover:text-[var(--primary)] cursor-pointer max-w-full"
            >
              {nm}
            </button>
          );
        },
      },
      {
        header: "现价",
        accessorKey: "price",
        size: 105,
        meta: { numeric: true, align: "right" },
        cell: (c) => fmtIsk(c.getValue() as number | null, 2),
      },
      {
        header: "涨跌",
        accessorKey: "chg",
        size: 90,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null;
          return <span className={`font-semibold ${pctToneClass(v)}`}>{fmtPct(v)}</span>;
        },
      },
      {
        header: "日成交量",
        accessorKey: "volume",
        size: 100,
        meta: { numeric: true, align: "right" },
        cell: (c) => <span className="text-[var(--text-secondary)]">{fmtNum(c.getValue() as number | null, 0)}</span>,
      },
      {
        header: "量比",
        accessorKey: "volume_ratio",
        size: 74,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null | undefined;
          return v !== null && v !== undefined && Number.isFinite(v) ? `${v.toFixed(2)}x` : "—";
        },
      },
      {
        header: "流动性",
        id: "liquidity",
        size: 72,
        meta: { align: "center" },
        cell: (c) => {
          const r = c.row.original;
          if (r.thin) return <RhineBadge tone="yellow">薄</RhineBadge>;
          if (r.extreme) return <RhineBadge tone="red">极端</RhineBadge>;
          return "—";
        },
      },
      {
        header: "命中指数",
        id: "index_keys",
        size: 120,
        meta: { align: "right" },
        cell: (c) => (
          <span className="text-[var(--text-secondary)]">
            {(c.row.original.index_keys ?? []).map((k) => k.toUpperCase()).join(", ") || "—"}
          </span>
        ),
      },
    ],
    [onSelectItem]
  );

  const memberContextMenu = useCallback(
    (row: MerMemberRow): TableContextItem<MerMemberRow>[] => {
      const tid = rowTid(row);
      const nm = String(row.name || tid);
      return [
        { label: "看 K 线 / 详情", disabled: tid <= 0, onClick: () => onSelectItem?.(tid, nm) },
        { label: "复制 Multibuy", onClick: () => copyMultibuy(nm) },
      ];
    },
    [onSelectItem, copyMultibuy]
  );

  const moverContextMenu = useCallback(
    (row: MerMoverRow): TableContextItem<MerMoverRow>[] => {
      const tid = rowTid(row);
      const nm = String(row.name || tid);
      return [
        { label: "看 K 线 / 详情", disabled: tid <= 0, onClick: () => onSelectItem?.(tid, nm) },
        { label: "复制 Multibuy", onClick: () => copyMultibuy(nm) },
      ];
    },
    [onSelectItem, copyMultibuy]
  );

  const cards = data?.cards ?? [];
  const diagnosis = data?.diagnosis ?? [];
  const breadth = data?.breadth;
  const members = data?.tables?.members ?? [];
  const qualifiedMovers = data?.tables?.qualified_movers ?? [];
  const marketMovers = data?.tables?.market_movers ?? [];
  const hubs = data?.hubs ?? [];

  return (
    <div className="flex flex-col gap-2.5 h-full min-h-0 overflow-y-auto pr-0.5">
      {/* 顶部引导与周期控制 */}
      <div
        className="shrink-0 flex items-center justify-between flex-wrap gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <span className="text-[var(--text-secondary)]">
          经典 MER（MPI/PPPI/SPPI/CPI/PLEX 宏观物价）看全服通胀与矿价周期；看板块轮动请切回「宏观矩阵」。
        </span>
        <div className="flex items-center gap-1.5 flex-wrap shrink-0">
          {DAY_OPTIONS.map((opt) => (
            <RhineButton
              key={opt.days}
              size="compact"
              variant={days === opt.days ? "primary" : "default"}
              onClick={() => setDays(opt.days)}
            >
              {opt.label}
            </RhineButton>
          ))}
          <label className="inline-flex items-center gap-1 px-1.5 cursor-pointer select-none text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={showMa7}
              onChange={(e) => setShowMa7(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>MA7</span>
          </label>
          <RhineButton size="compact" disabled={loading} onClick={() => void loadMer()}>
            {loading ? "加载中..." : "刷新"}
          </RhineButton>
        </div>
      </div>

      {/* 市场诊断条 */}
      {diagnosis.length > 0 && (
        <RhineCard
          title="市场诊断（规则推导，仅供参考）"
          className="shrink-0"
        >
          <div className="px-3 py-2 flex flex-col gap-1" style={{ fontSize: "var(--fs-sm)" }}>
            {diagnosis.map((d, i) => (
              <div key={i} className={`leading-relaxed ${diagToneClass(d.tone)}`}>
                · {d.text}
              </div>
            ))}
          </div>
        </RhineCard>
      )}

      {/* 5 张 MER 指数切换卡片 */}
      <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-2">
        {cards.length === 0 ? (
          <div
            className="col-span-full py-6 text-center text-[var(--text-secondary)] bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
            style={{ fontSize: "var(--fs-base)" }}
          >
            还没有指数数据 —— 先在顶部「数据同步」补齐成交均价历史与工业指数
          </div>
        ) : (
          cards.map((card) => {
            const picked = card.key.toLowerCase() === selectedKey.toLowerCase();
            return (
              <button
                key={card.key}
                type="button"
                onClick={() => setSelectedKey(card.key)}
                className={`text-left rounded-[2px] p-2.5 border transition-all cursor-pointer flex flex-col gap-1 min-w-0 ${
                  picked
                    ? "bg-[var(--bg-surface-light)] border-[var(--primary)] ring-1 ring-inset ring-[var(--primary)]"
                    : "bg-[var(--bg-surface)] border-[var(--border)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-base)" }}>
                    {card.label}
                  </span>
                  {picked && <RhineBadge tone="primary">当前</RhineBadge>}
                </div>
                {card.subtitle && (
                  <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
                    {card.subtitle}
                  </span>
                )}
                <div className="text-[var(--text-bright)] font-bold tabular-nums" style={{ fontSize: "var(--fs-lg)" }}>
                  {card.value !== null && card.value !== undefined ? fmtNum(card.value, 2) : "—"}
                </div>
                <div className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                  {card.base_date || "—"} · {card.days} 天
                </div>
                <div className="grid grid-cols-4 gap-1 pt-1 border-t border-[var(--border)]/40 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                  {[
                    { lbl: "1d", v: card.chg1 },
                    { lbl: "7d", v: card.chg7 },
                    { lbl: "30d", v: card.chg30 },
                    { lbl: "90d", v: card.chg90 },
                  ].map((c) => (
                    <div key={c.lbl} className="text-right">
                      <div className="text-[var(--text-secondary)]">{c.lbl}</div>
                      <div className={`font-semibold ${pctToneClass(c.v)}`}>{fmtPct(c.v, 1)}</div>
                    </div>
                  ))}
                </div>
              </button>
            );
          })
        )}
      </div>

      {/* 归一化指数曲线 */}
      <RhineChartStage
        title={`归一化指数走势（基期=100）· ${activeSeries?.label ?? selectedKey.toUpperCase()}`}
        note={
          activeSeries?.stats
            ? `区间 ${activeSeries.stats.start?.toFixed(1) ?? "—"} → ${activeSeries.stats.end?.toFixed(1) ?? "—"} · 涨跌 ${fmtPct(
                activeSeries.stats.chg_pct
              )} · 最大回撤 ${fmtPct(activeSeries.stats.max_drawdown_pct)}`
            : "点击图线钉住某日明细 · Shift+拖拽框选区间"
        }
        initialHeight={320}
        minHeight={220}
        persistKey="pulse.mer.chart"
        extra={
          (pinnedDateIdx !== null || rangeSel !== null) ? (
            <RhineButton
              size="compact"
              onClick={() => {
                setPinnedDateIdx(null);
                setRangeSel(null);
              }}
            >
              清除选择
            </RhineButton>
          ) : undefined
        }
      >
        <RhineEChart
          option={chartOption}
          height="100%"
          onPointClick={(params) => {
            const p = params as { dataIndex?: number };
            if (typeof p?.dataIndex === "number") {
              setPinnedDateIdx((cur) => (cur === p.dataIndex ? null : p.dataIndex!));
            }
          }}
          onRangeSelect={(r) => setRangeSel(r)}
        />
      </RhineChartStage>

      {/* 钉住某日 / 框选区间统计条 */}
      {(pinnedRows.length > 0 || rangeStatsRows.length > 0) && (
        <div
          className="shrink-0 bg-[var(--bg-surface)] border border-[var(--primary)]/50 rounded-[2px] px-3 py-2 flex flex-col gap-1.5"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {rangeSel && rangeStatsRows.length > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-[var(--primary)]">
                区间统计：{rangeSel.fromLabel} → {rangeSel.toLabel}
              </span>
              {rangeStatsRows.map((rs) => (
                <span key={rs.key} className="inline-flex items-center gap-1 tabular-nums">
                  <span className="w-2 h-2 rounded-full inline-block" style={{ backgroundColor: rs.color }} />
                  <span className="text-[var(--text-secondary)]">{rs.label}</span>
                  <span className={`font-semibold ${pctToneClass(rs.chg)}`}>{fmtPct(rs.chg)}</span>
                </span>
              ))}
            </div>
          )}
          {pinnedDateIdx !== null && pinnedRows.length > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-[var(--accent-cyan)]">
                已钉住：{allDates[pinnedDateIdx]}
              </span>
              {pinnedRows.map((pr) => (
                <span key={pr.key} className="inline-flex items-center gap-1 tabular-nums">
                  <span className="w-2 h-2 rounded-full inline-block" style={{ backgroundColor: pr.color }} />
                  <span className="text-[var(--text-secondary)]">{pr.label}</span>
                  <span className="text-[var(--text-bright)] font-semibold">
                    {pr.pt ? pr.pt.value.toFixed(2) : "—"}
                  </span>
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 市场宽度与背离度卡 */}
      <RhineCard title="量价 / 市场宽度与背离度" className="shrink-0">
        <div
          className="px-3 py-2 flex flex-wrap items-center gap-4 tabular-nums"
          style={{ fontSize: "var(--fs-base)" }}
        >
          <div>
            <span className="text-[var(--text-secondary)] mr-1.5">锚点日期</span>
            <span className="text-[var(--text-bright)]">{breadth?.date || "—"}</span>
          </div>
          <div>
            <span className="text-[var(--text-secondary)] mr-1.5">当日成交额</span>
            <span className="text-[var(--text-bright)] font-semibold">{fmtIsk(breadth?.turnover, 2)} ISK</span>
            {breadth?.turnover_chg_pct !== null && breadth?.turnover_chg_pct !== undefined && (
              <span className={`ml-1.5 ${pctToneClass(breadth.turnover_chg_pct)}`} style={{ fontSize: "var(--fs-sm)" }}>
                (环比 {fmtPct(breadth.turnover_chg_pct, 1)})
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[var(--accent-green)]">上涨 {breadth?.advancers ?? "—"}</span>
            <span className="text-[var(--accent-red)]">下跌 {breadth?.decliners ?? "—"}</span>
            <span className="text-[var(--text-secondary)]">持平 {breadth?.unchanged ?? "—"}</span>
          </div>
          {breadth?.divergence && breadth.divergence_message && (
            <RhineBadge tone="yellow">{breadth.divergence_message}</RhineBadge>
          )}
        </div>
      </RhineCard>

      {/* 3 张表切换 / 并列 */}
      <RhineCard
        title="篮子成分与异动榜"
        extra={
          <div className="flex items-center gap-1 flex-wrap">
            <RhineButton
              size="compact"
              variant={tableTab === "members" ? "primary" : "default"}
              onClick={() => setTableTab("members")}
            >
              篮子成分 ({members.length})
            </RhineButton>
            <RhineButton
              size="compact"
              variant={tableTab === "qualified_movers" ? "primary" : "default"}
              onClick={() => setTableTab("qualified_movers")}
            >
              达标异动 ({qualifiedMovers.length})
            </RhineButton>
            <RhineButton
              size="compact"
              variant={tableTab === "market_movers" ? "primary" : "default"}
              onClick={() => setTableTab("market_movers")}
            >
              全市场异动 ({marketMovers.length})
            </RhineButton>
            <RhineButton
              size="compact"
              variant={tableTab === "all" ? "primary" : "default"}
              onClick={() => setTableTab("all")}
            >
              全部并列
            </RhineButton>
          </div>
        }
        className="shrink-0"
      >
        {tableTab === "all" ? (
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-2 p-2">
            <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
              <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
                篮子成分 ({members.length})
              </div>
              <div className="flex-1 min-h-0">
                <RhineDataTable
                  data={members}
                  columns={memberColumns}
                  persistKey="pulse.mer.members"
                  emptyText="没有成分行"
                  getRowId={(r, i) => String(rowTid(r) || i)}
                  getContextMenu={memberContextMenu}
                />
              </div>
            </div>
            <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
              <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
                达标异动 ({qualifiedMovers.length})
              </div>
              <div className="flex-1 min-h-0">
                <RhineDataTable
                  data={qualifiedMovers}
                  columns={moverColumns}
                  persistKey="pulse.mer.qualified"
                  emptyText="暂无合格成分异动"
                  getRowId={(r, i) => String(rowTid(r) || i)}
                  getContextMenu={moverContextMenu}
                />
              </div>
            </div>
            <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
              <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
                全市场异动 ({marketMovers.length})
              </div>
              <div className="flex-1 min-h-0">
                <RhineDataTable
                  data={marketMovers}
                  columns={moverColumns}
                  persistKey="pulse.mer.market"
                  emptyText="暂无全市场异动数据"
                  getRowId={(r, i) => String(rowTid(r) || i)}
                  getContextMenu={moverContextMenu}
                />
              </div>
            </div>
          </div>
        ) : (
          <div className="h-[320px]">
            {tableTab === "members" && (
              <RhineDataTable
                data={members}
                columns={memberColumns}
                persistKey="pulse.mer.members"
                showSearchBar
                searchPlaceholder="筛选篮子成分..."
                initialSorting={[{ id: "weight", desc: true }]}
                emptyText="没有成分行"
                getRowId={(r, i) => String(rowTid(r) || i)}
                onRowDoubleClick={(r) => {
                  const tid = rowTid(r);
                  if (tid > 0) onSelectItem?.(tid, String(r.name || tid));
                }}
                getContextMenu={memberContextMenu}
              />
            )}
            {tableTab === "qualified_movers" && (
              <RhineDataTable
                data={qualifiedMovers}
                columns={moverColumns}
                persistKey="pulse.mer.qualified"
                showSearchBar
                searchPlaceholder="筛选达标异动..."
                initialSorting={[{ id: "chg", desc: true }]}
                emptyText="暂无合格成分异动"
                getRowId={(r, i) => String(rowTid(r) || i)}
                onRowDoubleClick={(r) => {
                  const tid = rowTid(r);
                  if (tid > 0) onSelectItem?.(tid, String(r.name || tid));
                }}
                getContextMenu={moverContextMenu}
              />
            )}
            {tableTab === "market_movers" && (
              <RhineDataTable
                data={marketMovers}
                columns={moverColumns}
                persistKey="pulse.mer.market"
                showSearchBar
                searchPlaceholder="筛选全市场异动..."
                initialSorting={[{ id: "chg", desc: true }]}
                emptyText="暂无全市场异动数据"
                getRowId={(r, i) => String(rowTid(r) || i)}
                onRowDoubleClick={(r) => {
                  const tid = rowTid(r);
                  if (tid > 0) onSelectItem?.(tid, String(r.name || tid));
                }}
                getContextMenu={moverContextMenu}
              />
            )}
          </div>
        )}
      </RhineCard>

      {/* 5 枢纽数据状态徽标 strip */}
      <RhineCard title="五大贸易枢纽快照状态" className="shrink-0">
        <div className="px-3 py-2 flex flex-wrap items-center gap-2" style={{ fontSize: "var(--fs-sm)" }}>
          {hubs.length === 0 ? (
            <span className="text-[var(--text-secondary)]">暂无枢纽快照统计</span>
          ) : (
            hubs.map((h) => (
              <RhineBadge key={h.hub} tone={h.short ? "yellow" : "green"} className="gap-1.5">
                <span className="font-semibold">{h.hub}</span>
                <span>{h.days} 天</span>
                {h.last && <span className="opacity-75">· {h.last}</span>}
                {h.short && <span>（偏短）</span>}
              </RhineBadge>
            ))
          )}
        </div>
      </RhineCard>
    </div>
  );
};
