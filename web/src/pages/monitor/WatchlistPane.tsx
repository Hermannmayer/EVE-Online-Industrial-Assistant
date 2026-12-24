/**
 * 关注列表与单品监控详情双栏面板：对接 /api/pulse/watchlist 全闭环接口。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import {
  RhineBadge,
  RhineButton,
  RhineCard,
  RhineInput,
  RhineSearchField,
  RhineSplitView,
} from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { RhineChartStage, RhineEChart } from "../../components/chart/RhineEChart";
import { RhineIcon } from "../../components/ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";

export interface WatchlistPaneProps {
  onOpenItemDetail?: (typeId: number, name: string, regionId?: number) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
  sseVersion?: number;
}

interface HubOption {
  name: string;
  region_id: number;
}

interface WatchItem {
  id: number;
  type_id: number;
  name: string;
  icon_url?: string;
  region: string;
  region_id: number;
  note: string;
  price_threshold_buy: number | null;
  price_threshold_sell: number | null;
  added_price: number | null;
  added_chg_pct: number | null;
  last_buy_price: number | null;
  last_sell_price: number | null;
  buy_dist_pct: number | null;
  sell_dist_pct: number | null;
  alert_triggered: boolean;
  alert_side: "buy" | "sell" | "both" | null;
}

interface AlertPayload {
  count: number;
  threshold_count: number;
  alerts: Array<Record<string, unknown>>;
  summary: string;
}

interface SuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  text?: string;
}

interface ComparisonRow {
  period: string;
  label: string;
  caliber: string;
  price: number | null;
  delta: number | null;
  pct: number | null;
}

interface RefLine {
  value: number;
  label: string;
  color?: string;
  kind?: string;
}

interface CandleRow {
  date: string;
  open: number;
  close: number;
  low: number;
  high: number;
  average: number;
  volume: number;
  ma5: number | null;
  ma10: number | null;
  ma20: number | null;
}

interface BomRow {
  type_id: number;
  name: string;
  level: number;
  indent: number;
  qty: number;
  price: number | null;
  price_30d_ago: number | null;
  chg_30d_pct: number | null;
  caliber?: string;
}

interface BomSeriesItem {
  type_id: number;
  label: string;
  color: string;
  points: Array<{ date: string; raw_price: number; value: number }>;
}

interface WatchDetailPayload {
  item: WatchItem;
  note: string;
  source: string;
  latest_buy_price: number | null;
  latest_sell_price: number | null;
  comparisons: ComparisonRow[];
  ref_lines: RefLine[];
  candles: CandleRow[];
  bom_rows: BomRow[];
  bom_series: BomSeriesItem[];
  bom_hint: string;
}

const DEFAULT_HUBS: HubOption[] = [
  { name: "Jita", region_id: 10000002 },
  { name: "Amarr", region_id: 10000043 },
  { name: "Dodixie", region_id: 10000032 },
  { name: "Rens", region_id: 10000030 },
  { name: "Hek", region_id: 10000042 },
];

const SORT_OPTIONS = [
  { value: "updated", label: "最近更新" },
  { value: "alert", label: "预警优先" },
  { value: "chg_desc", label: "较加入涨幅 ↓" },
  { value: "chg_asc", label: "较加入涨幅 ↑" },
  { value: "name", label: "名称 A-Z" },
] as const;

const ALERT_POLL_MS = 60_000;

function formatMultibuyClean(name: string, qty = 1): string {
  const cleanName = String(name || "").replace(/\*+$/g, "").trim();
  if (!cleanName) return "";
  return `${cleanName} ${Math.max(1, Math.round(qty))}`;
}

function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return `${n > 0 ? "+" : ""}${n.toFixed(2)}%`;
}

function pctClass(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v)) || Number(v) === 0) {
    return "text-[var(--text-secondary)]";
  }
  return Number(v) > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]";
}

function fmtDistBadge(side: "buy" | "sell", distPct: number | null | undefined, triggered: boolean): string {
  if (distPct === null || distPct === undefined || Number.isNaN(Number(distPct))) return "";
  const n = Number(distPct);
  if (triggered && ((side === "buy" && n <= 0) || (side === "sell" && n <= 0))) {
    return side === "buy" ? "买触发" : "卖触发";
  }
  const absStr = Math.abs(n) >= 100 ? `${Math.round(n)}%` : `${n.toFixed(1)}%`;
  return side === "buy" ? `距买${absStr}` : `距卖${absStr}`;
}

export const WatchlistPane: React.FC<WatchlistPaneProps> = ({
  onOpenItemDetail,
  onAskAi,
  sseVersion = 0,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const storeAskAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  const [items, setItems] = useState<WatchItem[]>([]);
  const [hubs, setHubs] = useState<HubOption[]>(DEFAULT_HUBS);
  const [loading, setLoading] = useState(false);
  const [filterRegion, setFilterRegion] = useState<string>("all");
  const [sortKey, setSortKey] = useState<string>("updated");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const [alertState, setAlertState] = useState<AlertPayload>({
    count: 0,
    threshold_count: 0,
    alerts: [],
    summary: "",
  });
  const [checkingAlerts, setCheckingAlerts] = useState(false);

  const [searchText, setSearchText] = useState("");
  const [suggests, setSuggests] = useState<SuggestItem[]>([]);
  const [suggestOpen, setSuggestOpen] = useState(false);
  const [pickedItem, setPickedItem] = useState<{ type_id: number; name: string } | null>(null);
  const [addRegion, setAddRegion] = useState("Jita");
  const [addNote, setAddNote] = useState("");
  const [addHint, setAddHint] = useState("");
  const [adding, setAdding] = useState(false);
  const searchWrapRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const [detail, setDetail] = useState<WatchDetailPayload | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [klineDays, setKlineDays] = useState<number>(90);
  const [showMaterials, setShowMaterials] = useState<boolean>(true);
  const [noteDraft, setNoteDraft] = useState<string>("");
  const [savingNote, setSavingNote] = useState(false);
  const [fullscreenChart, setFullscreenChart] = useState<null | "kline" | "bom">(null);

  const [thresholdDlg, setThresholdDlg] = useState<{
    open: boolean;
    item: WatchItem | null;
    kind: "buy" | "sell";
    value: string;
    saving: boolean;
    error: string;
  }>({ open: false, item: null, kind: "buy", value: "", saving: false, error: "" });

  const [deleteTarget, setDeleteTarget] = useState<WatchItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; item: WatchItem } | null>(null);

  const dispatchAi = useCallback(
    (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => {
      if (onAskAi) {
        onAskAi(prompt, pills);
        return;
      }
      if (pills) {
        for (const p of pills) addAiContextPill(p);
      }
      storeAskAi(prompt);
    },
    [onAskAi, addAiContextPill, storeAskAi]
  );

  const loadList = useCallback(
    async (keepSelection = true) => {
      setLoading(true);
      try {
        const params = new URLSearchParams({ sort: sortKey });
        if (filterRegion !== "all") params.set("region", filterRegion);
        const res = await apiGet<{ items: WatchItem[]; hubs?: HubOption[]; total: number }>(
          `/api/pulse/watchlist?${params.toString()}`
        );
        const nextItems = res.items || [];
        setItems(nextItems);
        if (res.hubs && res.hubs.length > 0) setHubs(res.hubs);
        setSelectedId((prev) => {
          if (keepSelection && prev !== null && nextItems.some((it) => it.id === prev)) return prev;
          return nextItems.length > 0 ? nextItems[0].id : null;
        });
      } catch (err) {
        pushToast("关注列表", `加载失败：${String(err)}`, "error");
      } finally {
        setLoading(false);
      }
    },
    [filterRegion, sortKey, pushToast]
  );

  const checkAlerts = useCallback(
    async (manual = false) => {
      if (manual) setCheckingAlerts(true);
      try {
        const res = await apiGet<AlertPayload>("/api/pulse/watchlist/alerts?cooldown_minutes=0");
        setAlertState(res);
        if (manual) {
          pushToast(
            "预警检测完成",
            res.threshold_count > 0 || res.count > 0
              ? res.summary || `触发 ${res.threshold_count || res.count} 条预警`
              : "当前没有触发新的价格/放量预警",
            res.threshold_count > 0 || res.count > 0 ? "warning" : "info"
          );
        }
      } catch {
        if (manual) pushToast("预警检测", "检测请求失败", "error");
      } finally {
        if (manual) setCheckingAlerts(false);
      }
    },
    [pushToast]
  );

  const loadDetail = useCallback(
    async (itemId: number | null, days: number, includeMaterials: boolean) => {
      if (itemId === null) {
        setDetail(null);
        return;
      }
      setDetailLoading(true);
      try {
        const res = await apiGet<WatchDetailPayload>(
          `/api/pulse/watchlist/${itemId}/detail?days=${days}&include_materials=${includeMaterials ? "true" : "false"}`
        );
        setDetail(res);
      } catch (err) {
        setDetail(null);
        pushToast("关注详情", `读取详情失败：${String(err)}`, "error");
      } finally {
        setDetailLoading(false);
      }
    },
    [pushToast]
  );

  useEffect(() => {
    void loadList(true);
  }, [loadList, sseVersion]);

  useEffect(() => {
    void checkAlerts(false);
    const timer = window.setInterval(() => {
      void checkAlerts(false);
    }, ALERT_POLL_MS);
    return () => window.clearInterval(timer);
  }, [checkAlerts]);

  useEffect(() => {
    void loadDetail(selectedId, klineDays, showMaterials);
  }, [selectedId, klineDays, showMaterials, loadDetail]);

  const activeItem = useMemo(
    () => items.find((it) => it.id === selectedId) ?? detail?.item ?? null,
    [items, selectedId, detail]
  );

  useEffect(() => {
    if (activeItem) setNoteDraft(activeItem.note || "");
  }, [activeItem?.id]);

  // 搜索建议防抖
  useEffect(() => {
    const q = searchText.trim();
    if (!q) {
      setSuggests([]);
      setSuggestOpen(false);
      setPickedItem(null);
      return;
    }
    if (/^\d+$/.test(q)) {
      setPickedItem({ type_id: Number(q), name: `Type #${q}` });
      setSuggests([]);
      setSuggestOpen(false);
      return;
    }
    if (pickedItem && pickedItem.name === q) return;

    const timer = window.setTimeout(() => {
      void apiGet<SuggestItem[] | { items?: SuggestItem[] }>(
        `/api/query/suggest?q=${encodeURIComponent(q)}&limit=10`
      )
        .then((res) => {
          const list = Array.isArray(res) ? res : res?.items || [];
          setSuggests(list);
          setSuggestOpen(list.length > 0);
        })
        .catch(() => {
          setSuggests([]);
          setSuggestOpen(false);
        });
    }, 150);
    return () => window.clearTimeout(timer);
  }, [searchText, pickedItem]);

  useEffect(() => {
    const onDocDown = (ev: MouseEvent) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(ev.target as Node)) {
        setSuggestOpen(false);
      }
      setCtxMenu(null);
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setCtxMenu(null);
        setSuggestOpen(false);
        if (fullscreenChart) setFullscreenChart(null);
      }
    };
    window.addEventListener("mousedown", onDocDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDocDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [fullscreenChart]);

  const handleAdd = async () => {
    const tid =
      pickedItem?.type_id || (/^\d+$/.test(searchText.trim()) ? Number(searchText.trim()) : 0);
    if (!tid || tid <= 0) {
      setAddHint("请先搜索并选择一个物品（或输入 Type ID）");
      return;
    }
    setAddHint("");
    setAdding(true);
    try {
      const res = await apiSend<{ ok: boolean; id?: number | null }>("POST", "/api/pulse/watchlist", {
        type_id: tid,
        region: addRegion,
        note: addNote.trim(),
      });
      setSearchText("");
      setPickedItem(null);
      setAddNote("");
      setSuggestOpen(false);
      await loadList(false);
      if (res.id) setSelectedId(res.id);
      pushToast("关注列表", `已添加关注物品 #${tid}`, "success");
    } catch (err) {
      setAddHint(`添加失败：${String(err)}`);
    } finally {
      setAdding(false);
    }
  };

  const handleSaveNote = async () => {
    if (!activeItem || noteDraft === (activeItem.note || "")) return;
    setSavingNote(true);
    try {
      await apiSend("PATCH", `/api/pulse/watchlist/${activeItem.id}`, { note: noteDraft });
      setItems((prev) =>
        prev.map((it) => (it.id === activeItem.id ? { ...it, note: noteDraft } : it))
      );
      setDetail((prev) =>
        prev && prev.item.id === activeItem.id
          ? { ...prev, note: noteDraft, item: { ...prev.item, note: noteDraft } }
          : prev
      );
      pushToast("备注已保存", activeItem.name, "success");
    } catch (err) {
      pushToast("保存备注失败", String(err), "error");
    } finally {
      setSavingNote(false);
    }
  };

  const openThreshold = (item: WatchItem, kind: "buy" | "sell") => {
    const currentVal = kind === "buy" ? item.price_threshold_buy : item.price_threshold_sell;
    setThresholdDlg({
      open: true,
      item,
      kind,
      value: currentVal !== null && currentVal !== undefined ? String(currentVal) : "",
      saving: false,
      error: "",
    });
  };

  const submitThreshold = async () => {
    const target = thresholdDlg.item;
    if (!target) return;
    const raw = thresholdDlg.value.trim();
    let parsed: number | null = null;
    if (raw !== "") {
      const n = Number(raw);
      if (!Number.isFinite(n) || n < 0) {
        setThresholdDlg((d) => ({ ...d, error: "请输入非负数字（留空清除阈值）" }));
        return;
      }
      parsed = n === 0 ? null : n;
    }
    setThresholdDlg((d) => ({ ...d, saving: true, error: "" }));
    try {
      const payload =
        thresholdDlg.kind === "buy"
          ? { price_threshold_buy: parsed }
          : { price_threshold_sell: parsed };
      await apiSend("PATCH", `/api/pulse/watchlist/${target.id}`, payload);
      setThresholdDlg((d) => ({ ...d, open: false, saving: false }));
      await loadList(true);
      if (selectedId === target.id) {
        await loadDetail(target.id, klineDays, showMaterials);
      }
      void checkAlerts(false);
      pushToast(
        thresholdDlg.kind === "buy" ? "买价阈值已更新" : "卖价阈值已更新",
        `${target.name} → ${parsed === null ? "已清除" : `${fmtNum(parsed, 2)} ISK`}`,
        "success"
      );
    } catch (err) {
      setThresholdDlg((d) => ({ ...d, saving: false, error: String(err) }));
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await apiSend("DELETE", `/api/pulse/watchlist/${deleteTarget.id}`);
      const removedId = deleteTarget.id;
      setDeleteTarget(null);
      await loadList(true);
      if (selectedId === removedId) setDetail(null);
      pushToast("已取消关注", deleteTarget.name, "info");
    } catch (err) {
      pushToast("删除失败", String(err), "error");
    } finally {
      setDeleting(false);
    }
  };

  const copyMultibuy = async (item: { name: string }, qty = 1) => {
    const line = formatMultibuyClean(item.name, qty);
    if (!line) return;
    await copyToClipboard(line);
    pushToast("已复制 Multibuy", line, "success");
  };

  const handleAskWithRefLines = () => {
    if (!activeItem) return;
    const refs = (detail?.ref_lines || [])
      .map((r) => `${r.label} ${fmtIsk(r.value, 2)} ISK`)
      .join("、");
    const prompt = [
      `请分析关注物品「${activeItem.name}」（type_id=${activeItem.type_id}，枢纽 ${activeItem.region}）。`,
      `当前卖价 ${fmtIsk(detail?.latest_sell_price ?? activeItem.last_sell_price, 2)} ISK，买价 ${fmtIsk(detail?.latest_buy_price ?? activeItem.last_buy_price, 2)} ISK，较加入 ${fmtPct(activeItem.added_chg_pct)}。`,
      refs ? `参考线：${refs}。` : "暂未设置参考线，请结合近 90 日区间给出进料与止盈建议。",
    ].join(" ");
    dispatchAi(prompt, [
      { id: `item:${activeItem.type_id}`, label: activeItem.name, type: "item" },
    ]);
  };

  const handleListKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (items.length === 0) return;
    const idx = items.findIndex((it) => it.id === selectedId);
    if (e.key === "ArrowDown") {
      e.preventDefault();
      const nextIdx = idx < 0 ? 0 : Math.min(items.length - 1, idx + 1);
      setSelectedId(items[nextIdx].id);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const nextIdx = idx < 0 ? items.length - 1 : Math.max(0, idx - 1);
      setSelectedId(items[nextIdx].id);
    } else if (e.key === "Delete" && activeItem) {
      e.preventDefault();
      setDeleteTarget(activeItem);
    }
  };

  const klineOption = useMemo<echarts.EChartsOption>(() => {
    const candles = detail?.candles || [];
    const dates = candles.map((c) => c.date);
    const ohlc = candles.map((c) => [c.open, c.close, c.low, c.high]);
    const ma5 = candles.map((c) => c.ma5);
    const ma10 = candles.map((c) => c.ma10);
    const ma20 = candles.map((c) => c.ma20);
    const vols = candles.map((c) => ({
      value: c.volume,
      itemStyle: {
        color: c.close >= c.open ? "rgba(52,211,153,0.45)" : "rgba(255,77,90,0.45)",
      },
    }));
    const markLines = (detail?.ref_lines || []).map((r) => ({
      yAxis: r.value,
      name: r.label,
      lineStyle: { color: r.color || "#22d3ee", type: "dashed" as const, width: 1.5 },
      label: {
        show: true,
        formatter: `${r.label}: ${fmtIsk(r.value, 2)}`,
        color: r.color || "#22d3ee",
        position: "insideEndTop" as const,
      },
    }));

    return {
      animation: false,
      legend: {
        top: 2,
        left: 8,
        textStyle: { fontSize: 10 },
        data: ["K线", "MA5", "MA10", "MA20"],
      },
      tooltip: { trigger: "axis", axisPointer: { type: "cross" } },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      grid: [
        { left: 62, right: 20, top: 28, height: "58%" },
        { left: 62, right: 20, top: "74%", height: "16%" },
      ],
      xAxis: [
        { type: "category", data: dates, boundaryGap: true, axisLabel: { show: false } },
        { type: "category", gridIndex: 1, data: dates, boundaryGap: true },
      ],
      yAxis: [
        { scale: true, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
        {
          gridIndex: 1,
          splitNumber: 2,
          axisLabel: { formatter: (v: number) => fmtIsk(v) },
        },
      ],
      dataZoom: [
        { type: "inside", xAxisIndex: [0, 1], start: 0, end: 100 },
      ],
      series: [
        {
          name: "K线",
          type: "candlestick",
          data: ohlc,
          itemStyle: {
            color: "#34d399",
            color0: "#ff4d5a",
            borderColor: "#34d399",
            borderColor0: "#ff4d5a",
          },
          markLine: markLines.length > 0 ? { symbol: "none", silent: true, data: markLines } : undefined,
        },
        { name: "MA5", type: "line", data: ma5, smooth: true, showSymbol: false, lineStyle: { width: 1.2, color: "#f5b82e" } },
        { name: "MA10", type: "line", data: ma10, smooth: true, showSymbol: false, lineStyle: { width: 1.2, color: "#22d3ee" } },
        { name: "MA20", type: "line", data: ma20, smooth: true, showSymbol: false, lineStyle: { width: 1.2, color: "#a78bfa" } },
        { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: vols },
      ],
    };
  }, [detail]);

  const bomChartOption = useMemo<echarts.EChartsOption>(() => {
    const seriesList = detail?.bom_series || [];
    const dateSet = new Set<string>();
    for (const s of seriesList) {
      for (const pt of s.points) dateSet.add(pt.date);
    }
    const dates = Array.from(dateSet).sort();
    const series: echarts.SeriesOption[] = seriesList.map((s) => {
      const map = new Map(s.points.map((p) => [p.date, p.value]));
      return {
        name: s.label,
        type: "line",
        showSymbol: false,
        smooth: true,
        lineStyle: { width: 1.6, color: s.color },
        itemStyle: { color: s.color },
        data: dates.map((d) => map.get(d) ?? null),
      };
    });
    return {
      animation: false,
      legend: { top: 2, left: 8, type: "scroll", textStyle: { fontSize: 10 } },
      tooltip: { trigger: "axis" },
      grid: { left: 48, right: 20, top: 30, bottom: 26 },
      xAxis: { type: "category", data: dates },
      yAxis: {
        scale: true,
        axisLabel: { formatter: (v: number) => `${v.toFixed(0)}` },
      },
      dataZoom: [{ type: "inside", start: 0, end: 100 }],
      series,
    };
  }, [detail]);

  const bomColumns = useMemo<ColumnDef<BomRow, unknown>[]>(
    () => [
      {
        accessorKey: "name",
        header: "材料",
        size: 190,
        meta: { stretch: true },
        cell: ({ row }) => (
          <span style={{ paddingLeft: `${row.original.indent || row.original.level * 12}px` }} className="inline-flex items-center gap-1">
            {row.original.level > 0 && <span className="text-[var(--text-secondary)]">└</span>}
            <span className="truncate">{row.original.name}</span>
          </span>
        ),
      },
      {
        accessorKey: "level",
        header: "层级",
        size: 54,
        meta: { numeric: true },
        cell: ({ getValue }) => <span className="text-[var(--text-secondary)]">L{Number(getValue() ?? 0)}</span>,
      },
      {
        accessorKey: "qty",
        header: "数量",
        size: 76,
        meta: { numeric: true },
        cell: ({ getValue }) => fmtNum(Number(getValue() ?? 0), 2),
      },
      {
        accessorKey: "price",
        header: "挂单价",
        size: 96,
        meta: { numeric: true },
        cell: ({ getValue }) => fmtIsk(getValue() as number | null, 2),
      },
      {
        accessorKey: "price_30d_ago",
        header: "30天前",
        size: 96,
        meta: { numeric: true },
        cell: ({ getValue }) => fmtIsk(getValue() as number | null, 2),
      },
      {
        accessorKey: "chg_30d_pct",
        header: "涨跌%",
        size: 78,
        meta: { numeric: true },
        cell: ({ getValue }) => {
          const v = getValue() as number | null;
          return <span className={`font-medium ${pctClass(v)}`}>{fmtPct(v)}</span>;
        },
      },
    ],
    []
  );

  const triggeredCount = alertState.threshold_count > 0 ? alertState.threshold_count : alertState.count;

  const leftPane = (
    <div className="h-full flex flex-col bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[2px] min-h-0">
      <div className="p-2 border-b border-[var(--border)]/70 flex flex-col gap-1.5 shrink-0">
        <div className="flex items-center gap-1.5">
          <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
            枢纽:
          </span>
          <select
            value={filterRegion}
            onChange={(e) => setFilterRegion(e.target.value)}
            className="flex-1 min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <option value="all">全部枢纽</option>
            {hubs.map((h) => (
              <option key={h.region_id} value={h.name}>
                {h.name}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
            排序:
          </span>
          <select
            value={sortKey}
            onChange={(e) => setSortKey(e.target.value)}
            className="flex-1 min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div
        ref={listRef}
        tabIndex={0}
        onKeyDown={handleListKeyDown}
        className="flex-1 min-h-0 overflow-auto outline-none"
      >
        {loading && items.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
            加载中...
          </div>
        ) : items.length === 0 ? (
          <div className="py-10 px-3 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
            暂无关注物品，请在上方搜索添加
          </div>
        ) : (
          items.map((it) => {
            const isSel = it.id === selectedId;
            const buyBadge = fmtDistBadge("buy", it.buy_dist_pct, it.alert_side === "buy" || it.alert_side === "both");
            const sellBadge = fmtDistBadge("sell", it.sell_dist_pct, it.alert_side === "sell" || it.alert_side === "both");
            return (
              <div
                key={it.id}
                onClick={() => {
                  setSelectedId(it.id);
                  listRef.current?.focus();
                }}
                onDoubleClick={() => openThreshold(it, "buy")}
                onContextMenu={(ev) => {
                  ev.preventDefault();
                  setSelectedId(it.id);
                  setCtxMenu({
                    x: Math.min(ev.clientX, window.innerWidth - 190),
                    y: Math.min(ev.clientY, window.innerHeight - 220),
                    item: it,
                  });
                }}
                className={`relative flex items-center gap-2 px-2 py-1.5 border-b border-[var(--border)]/60 cursor-pointer select-none transition-colors ${
                  isSel
                    ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)]"
                    : it.alert_triggered
                    ? "bg-[var(--accent-yellow)]/12 hover:bg-[var(--row-hover-bg)]"
                    : "hover:bg-[var(--row-hover-bg)]"
                }`}
              >
                <span
                  aria-hidden="true"
                  className={`absolute left-0 top-0 bottom-0 ${
                    isSel
                      ? "w-[3px] bg-[var(--primary)]"
                      : it.alert_triggered
                      ? "w-[3px] bg-[var(--accent-yellow)]"
                      : "w-0"
                  }`}
                />
                <img
                  src={it.icon_url || `/api/icons/${it.type_id}.png`}
                  alt=""
                  className="w-6 h-6 shrink-0 rounded-[2px] bg-[var(--bg-dark)] object-contain"
                  onError={(e) => {
                    (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                  }}
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-1 min-w-0">
                    <span className="truncate font-medium" style={{ fontSize: "var(--fs-base)" }}>
                      {it.name}
                    </span>
                    {buyBadge && (
                      <span
                        className="shrink-0 px-1 rounded-[2px] border border-[var(--accent-green)]/70 text-[var(--accent-green)] bg-[var(--bg-surface-light)] font-semibold"
                        style={{ fontSize: "var(--fs-xs)" }}
                      >
                        {buyBadge}
                      </span>
                    )}
                    {sellBadge && (
                      <span
                        className="shrink-0 px-1 rounded-[2px] border border-[var(--accent-yellow)]/70 text-[var(--accent-yellow)] bg-[var(--bg-surface-light)] font-semibold"
                        style={{ fontSize: "var(--fs-xs)" }}
                      >
                        {sellBadge}
                      </span>
                    )}
                  </div>
                  <div
                    className="flex items-center justify-between gap-2 text-[var(--text-secondary)] tabular-nums"
                    style={{ fontSize: "var(--fs-sm)" }}
                  >
                    <span className="truncate">
                      买 {fmtIsk(it.last_buy_price)} · 卖 {fmtIsk(it.last_sell_price)}
                    </span>
                    <span className={`shrink-0 font-semibold ${pctClass(it.added_chg_pct)}`}>
                      {fmtPct(it.added_chg_pct)}
                    </span>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      <div
        className="shrink-0 px-2 py-1 border-t border-[var(--border)]/70 flex items-center justify-between text-[var(--text-secondary)]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <span>共 {items.length} 项</span>
        <div className="flex items-center gap-1">
          <RhineButton size="compact" onClick={() => void loadList(true)} title="刷新列表">
            刷新
          </RhineButton>
          <RhineButton
            size="compact"
            variant="danger"
            disabled={!activeItem}
            onClick={() => activeItem && setDeleteTarget(activeItem)}
          >
            删除
          </RhineButton>
        </div>
      </div>
    </div>
  );

  const rightPane = (
    <div className="h-full flex flex-col gap-2 overflow-auto pr-0.5 min-w-0 min-h-0">
      {!activeItem ? (
        <RhineCard className="h-full flex items-center justify-center">
          <div className="p-8 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
            在左侧选择一项关注，这里显示它的价格对比、K 线参考线与制造材料走势
          </div>
        </RhineCard>
      ) : (
        <>
          {/* 头部信息与行内备注编辑 */}
          <div className="bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[2px] px-3 py-2 flex flex-wrap items-center gap-2 shrink-0">
            <img
              src={activeItem.icon_url || `/api/icons/${activeItem.type_id}.png`}
              alt=""
              className="w-7 h-7 rounded-[2px] bg-[var(--bg-dark)] object-contain shrink-0"
              onError={(e) => {
                (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
              }}
            />
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-md)" }}>
                  {activeItem.name}
                </span>
                <RhineBadge tone="neutral">{activeItem.region}</RhineBadge>
                <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                  Type {activeItem.type_id}
                </span>
              </div>
              <div className="flex items-center gap-3 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                <span>卖 {fmtIsk(detail?.latest_sell_price ?? activeItem.last_sell_price, 2)}</span>
                <span>买 {fmtIsk(detail?.latest_buy_price ?? activeItem.last_buy_price, 2)}</span>
                <span className={`font-semibold ${pctClass(activeItem.added_chg_pct)}`}>
                  较加入 {fmtPct(activeItem.added_chg_pct)}
                </span>
              </div>
            </div>

            <div className="flex-1" />

            <div className="flex items-center gap-1.5">
              <RhineInput
                label="备注"
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
                onBlur={() => void handleSaveNote()}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.currentTarget.blur();
                  }
                }}
                placeholder="回车/失焦保存"
                className="w-40"
                disabled={savingNote}
              />
              <RhineButton size="compact" onClick={() => openThreshold(activeItem, "buy")}>
                设进料线
              </RhineButton>
              <RhineButton size="compact" onClick={() => openThreshold(activeItem, "sell")}>
                设出货线
              </RhineButton>
              <RhineButton size="compact" onClick={() => void copyMultibuy(activeItem, 1)}>
                复制 Multibuy
              </RhineButton>
              {onOpenItemDetail && (
                <RhineButton
                  size="compact"
                  onClick={() => onOpenItemDetail(activeItem.type_id, activeItem.name, activeItem.region_id)}
                >
                  详情抽屉
                </RhineButton>
              )}
              <RhineButton size="compact" variant="primary" onClick={handleAskWithRefLines}>
                带划线问 AI
              </RhineButton>
            </div>
          </div>

          {/* 单品 K 线与价格参考线 */}
          <RhineChartStage
            title="单品 K 线与价格参考线"
            note={detail?.source ? `数据源：${detail.source}` : ""}
            initialHeight={260}
            minHeight={180}
            persistKey="watchlist_kline"
            expanded={fullscreenChart === "kline"}
            onExpandedChange={(exp) => setFullscreenChart(exp ? "kline" : null)}
            extra={
              <div className="flex items-center gap-1">
                {([30, 90, 180] as const).map((d) => (
                  <RhineButton
                    key={d}
                    size="compact"
                    variant={klineDays === d ? "primary" : "default"}
                    onClick={() => setKlineDays(d)}
                  >
                    {d}天
                  </RhineButton>
                ))}
              </div>
            }
          >
            <div className="h-full flex flex-col min-h-0">
              {(detail?.ref_lines?.length || 0) > 0 && (
                <div className="shrink-0 flex flex-wrap items-center gap-1.5 px-2 pt-1">
                  {detail?.ref_lines.map((r, i) => (
                    <span
                      key={`${r.kind || r.label}-${i}`}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] border bg-[var(--bg-surface-light)] tabular-nums"
                      style={{ borderColor: r.color || "var(--border)", fontSize: "var(--fs-xs)" }}
                    >
                      <span
                        className="inline-block w-2 h-0.5"
                        style={{ backgroundColor: r.color || "var(--accent-cyan)" }}
                      />
                      <span>{r.label}</span>
                      <span className="text-[var(--text-secondary)]">{fmtIsk(r.value, 2)}</span>
                    </span>
                  ))}
                </div>
              )}
              <div className="flex-1 min-h-0">
                {detailLoading && !detail ? (
                  <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                    加载 K 线中...
                  </div>
                ) : (detail?.candles?.length || 0) === 0 ? (
                  <div className="h-full flex items-center justify-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
                    本地暂无成交历史（请先在顶部「数据同步」同步行情历史）
                  </div>
                ) : (
                  <RhineEChart option={klineOption} height="100%" />
                )}
              </div>
            </div>
          </RhineChartStage>

          {/* 5 周期价格对比表 */}
          <RhineCard title="价格对比（当前 / 加入锚点 / 1d / 7d / 14d / 30d / 90d）" className="shrink-0">
            <div className="overflow-x-auto">
              <table className="w-full border-collapse tabular-nums" style={{ fontSize: "var(--fs-base)" }}>
                <thead>
                  <tr className="border-b border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]/60" style={{ fontSize: "var(--fs-sm)" }}>
                    <th className="text-left px-3 py-1.5 font-medium">档位</th>
                    <th className="text-left px-3 py-1.5 font-medium">口径</th>
                    <th className="text-right px-3 py-1.5 font-medium">价格 (ISK)</th>
                    <th className="text-right px-3 py-1.5 font-medium">涨跌</th>
                    <th className="text-right px-3 py-1.5 font-medium">涨跌%</th>
                  </tr>
                </thead>
                <tbody>
                  {(detail?.comparisons || []).map((row, idx) => (
                    <tr
                      key={row.period}
                      className={`border-b border-[var(--border)]/30 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                    >
                      <td className="px-3 py-1.5 font-medium text-[var(--text-primary)]">{row.label}</td>
                      <td className="px-3 py-1.5 text-[var(--text-secondary)]">{row.caliber}</td>
                      <td className="px-3 py-1.5 text-right">{fmtIsk(row.price, 2)}</td>
                      <td className={`px-3 py-1.5 text-right ${pctClass(row.delta)}`}>
                        {row.delta === null ? "—" : `${row.delta > 0 ? "+" : ""}${fmtIsk(row.delta, 2)}`}
                      </td>
                      <td className={`px-3 py-1.5 text-right font-semibold ${pctClass(row.pct)}`}>
                        {fmtPct(row.pct)}
                      </td>
                    </tr>
                  ))}
                  {(!detail || detail.comparisons.length === 0) && (
                    <tr>
                      <td colSpan={5} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                        {detailLoading ? "加载价格对比中..." : "暂无对比数据"}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </RhineCard>

          {/* 2 级 BOM 制造材料归一化走势 + 6 列 BOM 成本表 */}
          <RhineCard
            title="制造材料（2 级 BOM 归一化基期=100）"
            extra={
              <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none" style={{ fontSize: "var(--fs-sm)" }}>
                <input
                  type="checkbox"
                  checked={showMaterials}
                  onChange={(e) => setShowMaterials(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                显示制造材料
              </label>
            }
          >
            {showMaterials && (
              <div className="p-2 flex flex-col gap-2">
                {detail?.bom_hint && (
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {detail.bom_hint}
                  </div>
                )}

                {(detail?.bom_series?.length || 0) > 0 && (
                  <RhineChartStage
                    title="材料走势（基期=100）"
                    initialHeight={220}
                    minHeight={160}
                    persistKey="watchlist_bom"
                    expanded={fullscreenChart === "bom"}
                    onExpandedChange={(exp) => setFullscreenChart(exp ? "bom" : null)}
                  >
                    <RhineEChart option={bomChartOption} height="100%" />
                  </RhineChartStage>
                )}

                <div className="h-[240px] border border-[var(--border)]/70 rounded-[2px]">
                  <RhineDataTable
                    data={detail?.bom_rows || []}
                    columns={bomColumns}
                    persistKey="watchlist_bom_table"
                    emptyText={detailLoading ? "展开 BOM 中..." : "该物品暂无可展开的 2 级制造材料"}
                    onRowDoubleClick={(row) =>
                      onOpenItemDetail?.(row.type_id, row.name, activeItem.region_id)
                    }
                    getContextMenu={(row) => [
                      {
                        label: "查看详情抽屉",
                        onClick: () =>
                          onOpenItemDetail?.(row.type_id, row.name, activeItem.region_id),
                      },
                      {
                        label: "复制 Multibuy",
                        onClick: () => void copyMultibuy(row, Math.ceil(row.qty || 1)),
                      },
                    ]}
                  />
                </div>
              </div>
            )}
          </RhineCard>
        </>
      )}
    </div>
  );

  return (
    <div className="h-full w-full flex flex-col gap-2 min-h-0 min-w-0">
      {/* 顶部工具条：搜索添加关注 */}
      <div className="shrink-0 flex flex-wrap items-center gap-2 px-2.5 py-2 bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[2px]">
        <div ref={searchWrapRef} className="relative">
          <RhineSearchField
            value={searchText}
            onChange={(v) => {
              setSearchText(v);
              setAddHint("");
              if (pickedItem && pickedItem.name !== v) setPickedItem(null);
            }}
            onSubmit={() => void handleAdd()}
            placeholder="输入物品名称或 Type ID..."
            debounceMs={150}
            className="w-64"
          />
          {suggestOpen && suggests.length > 0 && (
            <div className="absolute left-0 top-full mt-1 w-80 max-h-60 overflow-auto z-40 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl py-1">
              {suggests.map((s) => {
                const label = s.zh_name || s.name || s.text || s.en_name || `Type #${s.type_id}`;
                return (
                  <button
                    key={s.type_id}
                    type="button"
                    onClick={() => {
                      setPickedItem({ type_id: s.type_id, name: label });
                      setSearchText(label);
                      setSuggestOpen(false);
                    }}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                    style={{ fontSize: "var(--fs-base)" }}
                  >
                    <span className="truncate text-[var(--text-primary)]">{label}</span>
                    <span className="text-[var(--text-secondary)] shrink-0 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                      #{s.type_id}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {pickedItem && (
          <RhineBadge tone="primary">
            已选：{pickedItem.name}
          </RhineBadge>
        )}

        <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
          <span>区域:</span>
          <select
            value={addRegion}
            onChange={(e) => setAddRegion(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            style={{ fontSize: "var(--fs-base)" }}
          >
            {hubs.map((h) => (
              <option key={h.region_id} value={h.name}>
                {h.name}
              </option>
            ))}
          </select>
        </label>

        <RhineInput
          label="备注"
          value={addNote}
          onChange={(e) => setAddNote(e.target.value)}
          placeholder="可选"
          className="w-36"
          onKeyDown={(e) => {
            if (e.key === "Enter") void handleAdd();
          }}
        />

        <RhineButton variant="primary" disabled={adding} onClick={() => void handleAdd()}>
          {adding ? "添加中..." : "添加关注"}
        </RhineButton>

        {addHint && (
          <span className="text-[var(--accent-yellow)]" style={{ fontSize: "var(--fs-sm)" }}>
            {addHint}
          </span>
        )}
      </div>

      {/* 60 秒告警横幅 */}
      {triggeredCount > 0 && (
        <div
          className="shrink-0 flex items-center gap-2 px-3 py-1.5 rounded-[2px] border border-[var(--accent-yellow)] bg-[var(--accent-yellow)]/12"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <RhineIcon name="warning" size={14} className="text-[var(--accent-yellow)] shrink-0" />
          <span className="flex-1 truncate font-semibold text-[var(--accent-yellow)]">
            当前触发 {triggeredCount} 条价格/放量预警
            {alertState.summary ? ` · ${alertState.summary}` : ""}
          </span>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={checkingAlerts}
            onClick={() => void checkAlerts(true)}
          >
            {checkingAlerts ? "检测中..." : "立即检测预警"}
          </RhineButton>
        </div>
      )}

      {/* 主分割视图 */}
      <div className="flex-1 min-h-0 min-w-0">
        <RhineSplitView
          direction="horizontal"
          persistKey="watchlist_split"
          initialRatio={0.26}
          minFirstPx={220}
          maxFirstPx={440}
          first={leftPane}
          second={rightPane}
        />
      </div>

      {/* 右键菜单 */}
      {ctxMenu && (
        <div
          className="fixed z-[110] min-w-[172px] bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 rhine-frame"
          style={{ left: ctxMenu.x, top: ctxMenu.y, fontSize: "var(--fs-base)" }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const target = ctxMenu.item;
              setCtxMenu(null);
              openThreshold(target, "buy");
            }}
          >
            设置买价阈值
          </button>
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const target = ctxMenu.item;
              setCtxMenu(null);
              openThreshold(target, "sell");
            }}
          >
            设置卖价阈值
          </button>
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const target = ctxMenu.item;
              setCtxMenu(null);
              void copyMultibuy(target, 1);
            }}
          >
            复制 Multibuy
          </button>
          {onOpenItemDetail && (
            <button
              type="button"
              className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
              onClick={() => {
                const target = ctxMenu.item;
                setCtxMenu(null);
                onOpenItemDetail(target.type_id, target.name, target.region_id);
              }}
            >
              打开详情抽屉
            </button>
          )}
          <div className="my-1 border-t border-[var(--border)]" />
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 text-[var(--accent-red)] hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const target = ctxMenu.item;
              setCtxMenu(null);
              setDeleteTarget(target);
            }}
          >
            删除
          </button>
        </div>
      )}

      {/* 全屏放大覆层 */}
      {fullscreenChart && activeItem && (
        <div className="fixed inset-0 z-[120] bg-[var(--bg-dark)]/96 p-4 flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
            <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
              {activeItem.name} · {fullscreenChart === "kline" ? "单品 K 线与价格参考线" : "制造材料走势（基期=100）"}
            </div>
            <RhineButton size="compact" onClick={() => setFullscreenChart(null)}>
              返回（Esc）
            </RhineButton>
          </div>
          <div className="flex-1 min-h-0">
            <RhineEChart
              option={fullscreenChart === "kline" ? klineOption : bomChartOption}
              height="100%"
            />
          </div>
        </div>
      )}

      {/* 阈值设置弹窗 */}
      <RhineDialog
        open={thresholdDlg.open}
        onOpenChange={(open) => setThresholdDlg((d) => ({ ...d, open }))}
        title={thresholdDlg.kind === "buy" ? "设置买价阈值" : "设置卖价阈值"}
        subtitle={thresholdDlg.item?.name}
        width={380}
        error={thresholdDlg.error}
        footer={
          <>
            <RhineButton onClick={() => setThresholdDlg((d) => ({ ...d, open: false }))}>
              取消
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={thresholdDlg.saving}
              onClick={() => void submitThreshold()}
            >
              {thresholdDlg.saving ? "保存中..." : "确定"}
            </RhineButton>
          </>
        }
      >
        <div className="flex flex-col gap-2" style={{ fontSize: "var(--fs-base)" }}>
          <p className="text-[var(--text-secondary)]">
            {thresholdDlg.kind === "buy"
              ? "当买价 ≤ 此值时触发进料预警（填 0 或留空则清除阈值）。"
              : "当卖价 ≥ 此值时触发止盈预警（填 0 或留空则清除阈值）。"}
          </p>
          <input
            type="number"
            min={0}
            step="any"
            value={thresholdDlg.value}
            onChange={(e) => setThresholdDlg((d) => ({ ...d, value: e.target.value, error: "" }))}
            onKeyDown={(e) => {
              if (e.key === "Enter") void submitThreshold();
            }}
            placeholder="例如：1250000"
            className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2.5 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)] tabular-nums"
          />
        </div>
      </RhineDialog>

      {/* 删除确认弹窗 */}
      <RhineDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="确认删除关注"
        width={360}
        defaultReject
        footer={
          <>
            <RhineButton data-rhine-cancel="" onClick={() => setDeleteTarget(null)}>
              取消
            </RhineButton>
            <RhineButton variant="danger" disabled={deleting} onClick={() => void confirmDelete()}>
              {deleting ? "删除中..." : "删除"}
            </RhineButton>
          </>
        }
      >
        <p className="text-[var(--text-primary)]" style={{ fontSize: "var(--fs-base)" }}>
          确定要从关注列表移除「{deleteTarget?.name}」吗？
        </p>
      </RhineDialog>
    </div>
  );
};
