/**
 * 合同市场页 ContractPage：1:1 复刻 ui_qml ContractPage + ContractTabPane，含 ESI 抓取/补齐进度条、全宇宙星域模糊搜索、3 定制主表、RhineSplitView 下半区 13 列物品明细与批量关注。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtNum } from "../../lib/api";
import { copyToClipboard, formatBlueprintGameName } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineButton, RhineInput, RhineSearchField, RhineSplitView } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";

type ContractTabKey = "auction" | "item_exchange" | "courier";

interface RegionSuggestItem {
  region_id: number;
  name: string;
  en_name: string;
}

interface ContractTaskState {
  busy: boolean;
  task_id?: string;
  kind?: string;
  title?: string;
  current?: number;
  total?: number;
  message?: string;
  error?: string;
}

interface ContractCounts {
  auction: number;
  item_exchange: number;
  courier: number;
}

const HUB_REGION_IDS: Record<string, number> = {
  Jita: 10000002,
  Amarr: 10000043,
  Dodixie: 10000032,
  Rens: 10000030,
  Hek: 10000042,
};

const DASH = "—";
const UNVALUED_STATUSES = new Set(["no_items", "no_price"]);

const JUMP_MODE_OPTIONS = [
  { value: "none", label: "不计算" },
  { value: "shortest", label: "最短路线" },
  { value: "highsec", label: "避开低安" },
  { value: "custom", label: "自定义安全下限" },
] as const;

const JUMP_STATUS_TEXT: Record<string, string> = {
  not_computed: "未计算",
  unknown_endpoint: "未知地点",
  unroutable: "需穿低安",
  ok: "",
};

const TAB_DEFS: { key: ContractTabKey; label: string }[] = [
  { key: "auction", label: "拍卖" },
  { key: "item_exchange", label: "物品交换" },
  { key: "courier", label: "运输" },
];

function isValued(row: Record<string, unknown>): boolean {
  return !UNVALUED_STATUSES.has(String(row.status ?? ""));
}

function fmtIskInt(val: unknown): string {
  const n = Number(val);
  if (!val || Number.isNaN(n)) return DASH;
  return n.toLocaleString("zh-CN", { maximumFractionDigits: 0 });
}

function fmtIskSigned(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  return `${n >= 0 ? "+" : ""}${n.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}`;
}

function fmtPctSigned(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  return `${n >= 0 ? "+" : ""}${n.toFixed(1)}%`;
}

function fmtRemaining(seconds: unknown): string {
  if (seconds === null || seconds === undefined || seconds === "") return DASH;
  const secs = Math.floor(Number(seconds));
  if (Number.isNaN(secs)) return DASH;
  if (secs <= 0) return "已过期";
  const days = Math.floor(secs / 86400);
  const rest = secs % 86400;
  const hours = Math.floor(rest / 3600);
  if (days > 0) return `${days}天${hours}小时`;
  const minutes = Math.floor((rest % 3600) / 60);
  return `${hours}小时${minutes}分`;
}

function fmtPlace(station: unknown, system: unknown, security: unknown): string {
  if (!station) return "未知地点";
  const sec = security !== null && security !== undefined && !Number.isNaN(Number(security))
    ? ` ${Number(security).toFixed(1)}`
    : "";
  return system ? `${String(station)} (${String(system)}${sec})` : String(station);
}

function contentCellText(row: Record<string, unknown>): string {
  const name = String(row.top_item_name ?? "");
  if (!name) return "";
  const cnt = Number(row.item_count ?? 0);
  return cnt > 1 ? `${name} +${cnt - 1}` : name;
}

/** 渲染合同主表「物品」列图标组与主名称。 */
const ContractItemCell: React.FC<{ row: Record<string, unknown> }> = ({ row }) => {
  const text = contentCellText(row);
  const icons = Array.isArray(row.icon_urls)
    ? (row.icon_urls as string[])
    : Array.isArray(row.icon_type_ids)
    ? (row.icon_type_ids as number[]).map((t) => `/api/icons/${t}.png`)
    : [];

  return (
    <div className="flex items-center gap-1 min-w-0">
      {icons.slice(0, 3).map((src, idx) => (
        <img
          key={`${src}-${idx}`}
          src={src}
          alt=""
          width={18}
          height={18}
          loading="lazy"
          className="w-[18px] h-[18px] object-contain shrink-0"
          onError={(e) => {
            (e.currentTarget as HTMLImageElement).style.display = "none";
          }}
        />
      ))}
      <span className="truncate">{text}</span>
    </div>
  );
};

export const ContractPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const contractsUpdatedTick = useShellStore((s) => s.eventVersion.contracts_updated || 0);
  const taskProgressTick = useShellStore((s) => s.eventVersion.contracts_task_progress || 0);

  const prevPricesTick = useRef(pricesTick);
  const prevContractsUpdatedTick = useRef(contractsUpdatedTick);
  const prevTaskProgressTick = useRef(taskProgressTick);
  const wasBusyRef = useRef(false);
  const regionBoxRef = useRef<HTMLDivElement>(null);

  const [tab, setTab] = useState<ContractTabKey>("auction");
  const [regionId, setRegionId] = useState<number>(HUB_REGION_IDS.Jita);
  const [regionLabel, setRegionLabel] = useState("伏尔戈 (Jita)");
  const [regionQuery, setRegionQuery] = useState("");
  const [regionSuggests, setRegionSuggests] = useState<RegionSuggestItem[]>([]);
  const [suggestOpen, setSuggestOpen] = useState(false);

  const [search, setSearch] = useState("");
  const [issuer, setIssuer] = useState("");
  const [priceType, setPriceType] = useState<"sell" | "buy">("sell");
  const [priceMin, setPriceMin] = useState("");
  const [priceMax, setPriceMax] = useState("");
  const [minHoursLeft, setMinHoursLeft] = useState("");
  const [blueprintOnly, setBlueprintOnly] = useState(false);
  const [hideExpired, setHideExpired] = useState(true);
  const [jumpMode, setJumpMode] = useState<"none" | "shortest" | "highsec" | "custom">("none");
  const [minSecurity, setMinSecurity] = useState(0.45);

  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [counts, setCounts] = useState<ContractCounts>({ auction: 0, item_exchange: 0, courier: 0 });
  const [loading, setLoading] = useState(false);
  const [statusText, setStatusText] = useState("尚未拉取合同");
  const [taskState, setTaskState] = useState<ContractTaskState>({ busy: false });

  const [selectedContract, setSelectedContract] = useState<Record<string, unknown> | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [detailItems, setDetailItems] = useState<Record<string, unknown>[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [checkedDetailIds, setCheckedDetailIds] = useState<Set<number>>(() => new Set());

  const loadContracts = useCallback(
    async (overrides?: { tab?: ContractTabKey; regionId?: number; jumpMode?: string; minSecurity?: number }) => {
      const targetTab = overrides?.tab ?? tab;
      const targetRid = overrides?.regionId !== undefined ? overrides.regionId : regionId;
      const targetJump = overrides?.jumpMode ?? jumpMode;
      const targetSec = overrides?.minSecurity !== undefined ? overrides.minSecurity : minSecurity;

      const params = new URLSearchParams({
        contract_type: targetTab,
        price_type: priceType,
        hide_expired: hideExpired ? "true" : "false",
        jump_mode: targetJump,
        min_security: String(targetSec),
        limit: "3000",
      });
      if (targetRid > 0) params.set("region_id", String(targetRid));
      if (search.trim()) params.set("q", search.trim());
      if (issuer.trim()) params.set("issuer", issuer.trim());
      if (priceMin.trim()) params.set("min_price", priceMin.trim());
      if (priceMax.trim()) params.set("max_price", priceMax.trim());
      if (minHoursLeft.trim()) params.set("min_hours_left", minHoursLeft.trim());
      if (blueprintOnly && targetTab === "item_exchange") params.set("blueprint_only", "true");

      setLoading(true);
      try {
        const res = await apiGet<{
          items?: Record<string, unknown>[];
          counts?: Partial<ContractCounts>;
          region_label?: string;
        }>(`/api/commerce/contracts?${params.toString()}`);

        const nextItems = Array.isArray(res.items) ? res.items : [];
        setItems(nextItems);
        setCounts({
          auction: Number(res.counts?.auction ?? 0),
          item_exchange: Number(res.counts?.item_exchange ?? 0),
          courier: Number(res.counts?.courier ?? 0),
        });
        if (res.region_label) setRegionLabel(res.region_label);
        const tabLabel = TAB_DEFS.find((t) => t.key === targetTab)?.label ?? targetTab;
        if (!taskState.busy) {
          setStatusText(`${tabLabel}: ${nextItems.length.toLocaleString("zh-CN")} 条`);
        }
        setSelectedContract((prev) => {
          if (!prev) return null;
          const prevId = Number(prev.contract_id ?? 0);
          const foundIdx = nextItems.findIndex((r) => Number(r.contract_id ?? 0) === prevId);
          if (foundIdx >= 0) {
            setSelectedIndex(foundIdx);
            return nextItems[foundIdx]!;
          }
          setSelectedIndex(null);
          setDetailItems([]);
          setCheckedDetailIds(new Set());
          return null;
        });
      } catch (err) {
        setStatusText(`数据库查询失败: ${String(err)}`);
        pushToast("加载合同失败", String(err), "error");
      } finally {
        setLoading(false);
      }
    },
    [
      tab,
      regionId,
      priceType,
      hideExpired,
      jumpMode,
      minSecurity,
      search,
      issuer,
      priceMin,
      priceMax,
      minHoursLeft,
      blueprintOnly,
      taskState.busy,
      pushToast,
    ]
  );

  const fetchTaskStatus = useCallback(async () => {
    try {
      const st = await apiGet<ContractTaskState>("/api/commerce/contracts/task-status");
      setTaskState(st);
      if (st.message) setStatusText(st.message);
      const finished = wasBusyRef.current && !st.busy;
      wasBusyRef.current = Boolean(st.busy);
      if (finished) {
        void loadContracts();
      }
    } catch {
      // ignore transient status poll error
    }
  }, [loadContracts]);

  useEffect(() => {
    void loadContracts();
    void fetchTaskStatus();
  }, [tab, regionId, priceType, hideExpired, blueprintOnly]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    void loadContracts();
  }, [pricesTick, loadContracts]);

  useEffect(() => {
    if (prevContractsUpdatedTick.current === contractsUpdatedTick) return;
    prevContractsUpdatedTick.current = contractsUpdatedTick;
    void loadContracts();
  }, [contractsUpdatedTick, loadContracts]);

  useEffect(() => {
    if (prevTaskProgressTick.current === taskProgressTick) return;
    prevTaskProgressTick.current = taskProgressTick;
    void fetchTaskStatus();
  }, [taskProgressTick, fetchTaskStatus]);

  useEffect(() => {
    if (!taskState.busy) return;
    const timer = window.setInterval(() => {
      void fetchTaskStatus();
    }, 800);
    return () => window.clearInterval(timer);
  }, [taskState.busy, fetchTaskStatus]);

  useEffect(() => {
    const q = regionQuery.trim();
    if (!q) {
      setRegionSuggests([]);
      return;
    }
    const timer = window.setTimeout(() => {
      void apiGet<{ items?: RegionSuggestItem[] }>(
        `/api/commerce/contracts/regions?q=${encodeURIComponent(q)}&limit=30`
      )
        .then((res) => {
          const list = Array.isArray(res.items) ? res.items : [];
          setRegionSuggests(list);
          setSuggestOpen(list.length > 0);
        })
        .catch(() => setRegionSuggests([]));
    }, 120);
    return () => window.clearTimeout(timer);
  }, [regionQuery]);

  useEffect(() => {
    if (!suggestOpen) return;
    const onDown = (e: MouseEvent) => {
      if (regionBoxRef.current && !regionBoxRef.current.contains(e.target as Node)) {
        setSuggestOpen(false);
      }
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [suggestOpen]);

  const loadDetail = useCallback(
    async (row: Record<string, unknown>, idx: number) => {
      setSelectedIndex(idx);
      setSelectedContract(row);
      setCheckedDetailIds(new Set());
      if (tab === "courier") {
        setDetailItems([]);
        return;
      }
      const cid = Number(row.contract_id ?? 0);
      if (!cid) {
        setDetailItems([]);
        return;
      }
      const rid = Number(row.region_id ?? regionId ?? HUB_REGION_IDS.Jita);
      setDetailLoading(true);
      try {
        const res = await apiGet<{ items?: Record<string, unknown>[] }>(
          `/api/commerce/contracts/${cid}/items?region_id=${rid}&price_type=${priceType}`
        );
        setDetailItems(Array.isArray(res.items) ? res.items : []);
      } catch (err) {
        setDetailItems([]);
        pushToast("读取合同明细失败", String(err), "error");
      } finally {
        setDetailLoading(false);
      }
    },
    [tab, regionId, priceType, pushToast]
  );

  const handleFetchContracts = async () => {
    if (taskState.busy) return;
    try {
      const payload = regionId > 0 ? { region_id: regionId } : {};
      const res = await apiSend<{ ok: boolean } & ContractTaskState>("POST", "/api/commerce/contracts/fetch", payload);
      wasBusyRef.current = Boolean(res.busy);
      setTaskState(res);
      setStatusText(res.message || "正在拉取合同列表…");
    } catch (err) {
      pushToast("启动合同抓取失败", String(err), "error");
    }
  };

  const handleFillItems = async () => {
    if (taskState.busy) return;
    if (tab === "courier") {
      setStatusText("运输合同没有物品详情，不需要补齐");
      return;
    }
    try {
      const res = await apiSend<{ ok: boolean; message?: string } & ContractTaskState>(
        "POST",
        "/api/commerce/contracts/fill-items",
        {
          region_id: regionId > 0 ? regionId : HUB_REGION_IDS.Jita,
          contract_type: tab,
        }
      );
      wasBusyRef.current = Boolean(res.busy);
      setTaskState(res);
      setStatusText(res.message || "正在补齐物品明细…");
      if (!res.ok) pushToast("提示", res.message || "未启动补齐任务", "warning");
    } catch (err) {
      pushToast("启动物品补齐失败", String(err), "error");
    }
  };

  const handleCancelTask = async () => {
    try {
      const res = await apiSend<{ ok: boolean; message?: string } & ContractTaskState>(
        "POST",
        "/api/commerce/contracts/cancel"
      );
      setTaskState(res);
      setStatusText(res.message || "正在停止…");
    } catch (err) {
      pushToast("取消任务失败", String(err), "error");
    }
  };

  const batchAddWatchlist = useCallback(
    async (typeIds: number[], contractId?: number) => {
      const unique = Array.from(new Set(typeIds.filter((t) => t > 0)));
      if (unique.length === 0) {
        pushToast("无可关注物品", "请先选中合同或勾选物品", "warning");
        return;
      }
      try {
        const res = await apiSend<{ ok: boolean; added?: number }>(
          "POST",
          "/api/commerce/contracts/watchlist-batch",
          {
            type_ids: unique,
            region_id: Number(selectedContract?.region_id ?? (regionId > 0 ? regionId : HUB_REGION_IDS.Jita)),
            contract_id: contractId ?? (selectedContract ? Number(selectedContract.contract_id ?? 0) : undefined),
          }
        );
        pushToast("已批量加入关注", `成功添加 ${res.added ?? unique.length} 个物品到关注列表`, "success");
      } catch (err) {
        pushToast("批量加入关注失败", String(err), "error");
      }
    },
    [selectedContract, regionId, pushToast]
  );

  const addContractWholeToWatchlist = useCallback(
    async (row: Record<string, unknown>) => {
      const cid = Number(row.contract_id ?? 0);
      if (!cid) return;
      if (selectedContract && Number(selectedContract.contract_id ?? 0) === cid && detailItems.length > 0) {
        await batchAddWatchlist(
          detailItems.map((d) => Number(d.type_id ?? 0)),
          cid
        );
        return;
      }
      try {
        const rid = Number(row.region_id ?? (regionId > 0 ? regionId : HUB_REGION_IDS.Jita));
        const res = await apiGet<{ items?: Record<string, unknown>[] }>(
          `/api/commerce/contracts/${cid}/items?region_id=${rid}&price_type=${priceType}`
        );
        const ids = (res.items ?? []).map((d) => Number(d.type_id ?? 0));
        await batchAddWatchlist(ids, cid);
      } catch (err) {
        pushToast("读取合同物品失败", String(err), "error");
      }
    },
    [selectedContract, detailItems, regionId, priceType, batchAddWatchlist, pushToast]
  );

  /** 3 种定制主表（拍卖 10 列 / 交换 12 列 / 运输 10 列，1:1 对齐 contract_models.py）。 */
  const mainColumns = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(() => {
    if (tab === "auction") {
      return [
        {
          header: "物品",
          id: "content",
          accessorFn: (r) => contentCellText(r),
          size: 230,
          meta: { align: "left", stretch: true },
          cell: (c) => <ContractItemCell row={c.row.original} />,
        },
        { header: "标题", accessorKey: "title", size: 150, cell: (c) => String(c.getValue() || DASH) },
        { header: "发布者", accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
        { header: "一口价", accessorKey: "buyout", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
        { header: "当前出价", accessorKey: "current_bid", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
        {
          header: "内容物市价",
          accessorKey: "market_value",
          size: 130,
          meta: { numeric: true },
          cell: (c) => (isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
        },
        {
          header: "价差",
          accessorKey: "price_diff",
          size: 125,
          meta: { numeric: true },
          cell: (c) => {
            if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
              return <span className="text-[var(--text-secondary)]">{DASH}</span>;
            }
            const v = Number(c.getValue());
            return <span className={v > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtIskSigned(v)}</span>;
          },
        },
        {
          header: "价差%",
          accessorKey: "diff_pct",
          size: 82,
          meta: { numeric: true },
          cell: (c) => {
            if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
              return <span className="text-[var(--text-secondary)]">{DASH}</span>;
            }
            const diff = Number(c.row.original.price_diff ?? 0);
            return <span className={diff > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtPctSigned(c.getValue())}</span>;
          },
        },
        { header: "剩余", accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue()) },
        {
          header: "地点",
          id: "place",
          accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security),
          size: 230,
          cell: (c) => String(c.getValue() || "未知地点"),
        },
      ];
    }

    if (tab === "item_exchange") {
      return [
        {
          header: "物品",
          id: "content",
          accessorFn: (r) => contentCellText(r),
          size: 230,
          meta: { align: "left", stretch: true },
          cell: (c) => <ContractItemCell row={c.row.original} />,
        },
        { header: "标题", accessorKey: "title", size: 150, cell: (c) => String(c.getValue() || DASH) },
        { header: "发布者", accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
        { header: "合同价", accessorKey: "entry_cost", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
        {
          header: "内容物市价",
          accessorKey: "market_value",
          size: 130,
          meta: { numeric: true },
          cell: (c) => (isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
        },
        {
          header: "价差",
          accessorKey: "price_diff",
          size: 125,
          meta: { numeric: true },
          cell: (c) => {
            if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
              return <span className="text-[var(--text-secondary)]">{DASH}</span>;
            }
            const v = Number(c.getValue());
            return <span className={v > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtIskSigned(v)}</span>;
          },
        },
        {
          header: "价差%",
          accessorKey: "diff_pct",
          size: 82,
          meta: { numeric: true },
          cell: (c) => {
            if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
              return <span className="text-[var(--text-secondary)]">{DASH}</span>;
            }
            const diff = Number(c.row.original.price_diff ?? 0);
            return <span className={diff > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtPctSigned(c.getValue())}</span>;
          },
        },
        {
          header: "蓝图",
          accessorKey: "has_blueprint",
          size: 52,
          meta: { align: "center" },
          cell: (c) => (c.getValue() ? "是" : ""),
        },
        {
          header: "蓝图市价",
          accessorKey: "blueprint_value",
          size: 120,
          meta: { numeric: true },
          cell: (c) => (c.row.original.has_blueprint && isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
        },
        {
          header: "制造利润",
          accessorKey: "manufacturing_profit",
          size: 120,
          meta: { numeric: true },
          cell: (c) => (c.row.original.has_blueprint && isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
        },
        { header: "剩余", accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue()) },
        {
          header: "地点",
          id: "place",
          accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security),
          size: 230,
          cell: (c) => String(c.getValue() || "未知地点"),
        },
      ];
    }

    return [
      { header: "发布者", accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
      {
        header: "起点",
        id: "start_place",
        accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security),
        size: 190,
        meta: { stretch: true },
        cell: (c) => String(c.getValue() || "未知地点"),
      },
      {
        header: "终点",
        id: "end_place",
        accessorFn: (r) => fmtPlace(r.end_station, r.end_system, r.end_security),
        size: 190,
        meta: { stretch: true },
        cell: (c) => String(c.getValue() || "未知地点"),
      },
      {
        header: "跳数",
        accessorKey: "jumps",
        size: 86,
        meta: { numeric: true },
        cell: (c) => {
          const j = c.getValue();
          if (j !== null && j !== undefined) return String(j);
          const status = String(c.row.original.jumps_status ?? "");
          return <span className="text-[var(--text-secondary)]">{JUMP_STATUS_TEXT[status] ?? DASH}</span>;
        },
      },
      {
        header: "方数",
        accessorKey: "volume_m3",
        size: 92,
        meta: { numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() ?? c.row.original.volume ?? 0);
          return v ? fmtNum(v, 1) : DASH;
        },
      },
      { header: "报酬", accessorKey: "reward", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
      { header: "抵押", accessorKey: "collateral", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
      { header: "每跳 ISK", accessorKey: "isk_per_jump", size: 112, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
      { header: "每方每跳 ISK", accessorKey: "isk_per_jump_m3", size: 120, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
      { header: "剩余", accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue()) },
    ];
  }, [tab]);

  /** 13 列合同物品明细（1:1 对齐 contract_models.py::ITEM_COLUMNS）。 */
  const detailColumns = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      {
        header: "中文名",
        id: "zh_name",
        accessorFn: (r) => String(r.zh_name || r.name || DASH),
        size: 185,
        meta: { align: "left", stretch: true },
        cell: (c) => {
          const r = c.row.original;
          const tid = Number(r.type_id ?? 0);
          const checked = checkedDetailIds.has(tid);
          const icon = String(r.icon_url || (tid ? `/api/icons/${tid}.png` : ""));
          return (
            <div className="flex items-center gap-1.5 min-w-0">
              {tid > 0 && (
                <input
                  type="checkbox"
                  checked={checked}
                  onClick={(e) => e.stopPropagation()}
                  onChange={() => {
                    setCheckedDetailIds((prev) => {
                      const next = new Set(prev);
                      if (next.has(tid)) next.delete(tid);
                      else next.add(tid);
                      return next;
                    });
                  }}
                  className="accent-[var(--primary)] shrink-0 cursor-pointer"
                />
              )}
              {icon && (
                <img
                  src={icon}
                  alt=""
                  width={18}
                  height={18}
                  loading="lazy"
                  className="w-[18px] h-[18px] object-contain shrink-0"
                  onError={(e) => {
                    (e.currentTarget as HTMLImageElement).style.display = "none";
                  }}
                />
              )}
              <span className="truncate">{String(c.getValue() || DASH)}</span>
            </div>
          );
        },
      },
      { header: "英文名", accessorKey: "en_name", size: 150, cell: (c) => String(c.getValue() || DASH) },
      { header: "数量", accessorKey: "quantity", size: 70, meta: { numeric: true }, cell: (c) => String(Number(c.getValue() ?? 0)) },
      { header: "蓝图复制品", accessorKey: "is_blueprint_copy", size: 80, meta: { align: "center" }, cell: (c) => (c.getValue() ? "是" : "否") },
      { header: "包含", accessorKey: "is_included", size: 60, meta: { align: "center" }, cell: (c) => (c.getValue() === 0 || c.getValue() === false ? "否" : "是") },
      {
        header: "ME",
        accessorKey: "material_efficiency",
        size: 50,
        meta: { align: "center" },
        cell: (c) => (c.getValue() ? String(c.getValue()) : DASH),
      },
      {
        header: "PE",
        accessorKey: "time_efficiency",
        size: 50,
        meta: { align: "center" },
        cell: (c) => (c.getValue() ? String(c.getValue()) : DASH),
      },
      {
        header: "剩余流程数",
        accessorKey: "runs",
        size: 88,
        meta: { numeric: true },
        cell: (c) => (c.row.original.is_blueprint_copy && c.getValue() ? fmtNum(Number(c.getValue()), 0) : DASH),
      },
      { header: "单价", accessorKey: "unit_price", size: 110, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
      {
        header: "小计",
        id: "subtotal",
        accessorFn: (r) => r.subtotal ?? r.total_value ?? null,
        size: 118,
        meta: { numeric: true },
        cell: (c) => fmtIskInt(c.getValue()),
      },
      {
        header: "合同价",
        accessorKey: "entry_cost",
        size: 122,
        meta: { numeric: true },
        cell: (c) => fmtIskInt(c.getValue() ?? selectedContract?.entry_cost),
      },
      {
        header: "内容物市价",
        accessorKey: "market_value",
        size: 126,
        meta: { numeric: true },
        cell: (c) => {
          const r = c.row.original;
          return isValued(r) ? fmtIskInt(c.getValue() ?? selectedContract?.market_value) : DASH;
        },
      },
      {
        header: "价差",
        accessorKey: "price_diff",
        size: 122,
        meta: { numeric: true },
        cell: (c) => {
          const r = c.row.original;
          const v = c.getValue() ?? selectedContract?.price_diff;
          if (!isValued(r) || v === null || v === undefined) {
            return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          }
          const num = Number(v);
          return <span className={num > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtIskSigned(num)}</span>;
        },
      },
    ],
    [checkedDetailIds, selectedContract]
  );

  const taskPct =
    taskState.busy && Number(taskState.total ?? 0) > 0
      ? Math.min(100, Math.round((Number(taskState.current ?? 0) / Number(taskState.total)) * 100))
      : null;

  const currentHubName = useMemo(() => {
    const entry = Object.entries(HUB_REGION_IDS).find(([, id]) => id === regionId);
    return entry ? entry[0] : "";
  }, [regionId]);

  const copySelectedIssuer = (row: Record<string, unknown>) => {
    const name = String(row.issuer_name ?? "");
    if (!name) {
      setStatusText("发布者名字还没解析出来，稍后再试（可点击「补齐全部物品」）");
      return;
    }
    void copyToClipboard(name);
    pushToast("已复制发布者", name, "success");
  };

  const handleAskAiContract = (row: Record<string, unknown>) => {
    const cid = Number(row.contract_id ?? 0);
    const title = String(row.title ?? "");
    const price = Number(row.price ?? row.buyout ?? row.start_bid ?? 0);
    addAiContextPill({
      id: `contract:${cid}`,
      label: `合同 #${cid}`,
      type: "contract",
      data: {
        contract_id: cid,
        title,
        contract_type: tab,
        price,
        region_id: regionId,
        region_label: regionLabel,
        issuer_name: row.issuer_name,
        volume: row.volume,
        collateral: row.collateral,
        reward: row.reward,
      },
    });
    askAi(
      `请调用 contract.inspect 核验合同 #${cid}${title ? `「${title}」` : ""}（类型 ${tab}，星域 ${regionLabel}，报价 ${fmtIskInt(price)} ISK）的物品明细、市场估值偏差与常见骗局风险，并给出是否值得接单/竞拍的审计结论。`
    );
  };

  const resetFilters = () => {
    setSearch("");
    setIssuer("");
    setPriceMin("");
    setPriceMax("");
    setMinHoursLeft("");
    setBlueprintOnly(false);
    setHideExpired(true);
    setJumpMode("none");
    setMinSecurity(0.45);
  };

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)]">
      {/* 1. 顶栏工具条 */}
      <div className="flex items-center gap-2 px-3 pt-2 pb-1 shrink-0 flex-wrap text-[12px]">
        <span>星域:</span>
        <select
          aria-label="常用星域"
          value={currentHubName}
          onChange={(e) => {
            const hub = e.target.value;
            if (!hub) {
              setRegionId(0);
              setRegionLabel("全部星域");
              return;
            }
            const id = HUB_REGION_IDS[hub];
            if (id) {
              setRegionId(id);
              setRegionLabel(hub);
            }
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[140px]"
        >
          <option value="">全部星域</option>
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>
              {h.label}
            </option>
          ))}
        </select>

        {/* 全宇宙星域模糊搜索 */}
        <div ref={regionBoxRef} className="relative w-[220px]">
          <RhineSearchField
            value={regionQuery}
            onChange={(v) => {
              setRegionQuery(v);
              if (!v.trim()) setSuggestOpen(false);
            }}
            placeholder="或输入星域名（如 静谧谷 / Domain）"
            className="w-full"
          />
          {suggestOpen && regionSuggests.length > 0 && (
            <div className="absolute left-0 top-full mt-0.5 z-50 w-[280px] max-h-[280px] overflow-y-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1">
              {regionSuggests.map((s) => (
                <button
                  key={s.region_id}
                  type="button"
                  onClick={() => {
                    setRegionId(s.region_id);
                    setRegionLabel(s.name);
                    setRegionQuery("");
                    setRegionSuggests([]);
                    setSuggestOpen(false);
                  }}
                  className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] truncate cursor-pointer"
                >
                  {s.name} <span className="text-[var(--text-secondary)]">({s.en_name})</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <span className="text-[var(--text-secondary)]">当前: {regionLabel}</span>

        <span className="ml-1">发布者:</span>
        <RhineSearchField
          value={issuer}
          onChange={setIssuer}
          onSubmit={() => void loadContracts()}
          placeholder="发布者名字，回车查询"
          className="w-[168px]"
        />

        <div className="flex-1" />

        <RhineButton variant="primary" disabled={taskState.busy} onClick={() => void handleFetchContracts()}>
          拉取合同
        </RhineButton>
        <RhineButton disabled={taskState.busy} onClick={() => void handleFillItems()}>
          补齐全部物品
        </RhineButton>
        {taskState.busy && (
          <RhineButton variant="danger" onClick={() => void handleCancelTask()}>
            停止
          </RhineButton>
        )}
      </div>

      {/* 2. 状态条与 3px 实时进度条 */}
      <div className="px-3 pb-1 shrink-0 flex items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)]">
        <span className="truncate">{statusText}</span>
        {taskState.busy && taskPct !== null && (
          <span className="tabular-nums shrink-0 text-[var(--primary)]">
            {taskPct}% ({taskState.current ?? 0}/{taskState.total ?? 0})
          </span>
        )}
      </div>
      <div className="w-full h-[3px] shrink-0 bg-[var(--bg-surface-light)] overflow-hidden relative">
        {(taskState.busy || loading) &&
          (taskPct !== null ? (
            <div
              className="h-full bg-[var(--primary)] transition-all duration-200"
              style={{ width: `${taskPct}%` }}
            />
          ) : (
            <div className="h-full w-1/3 bg-[var(--primary)] animate-pulse" />
          ))}
      </div>

      {/* 3. 分段 Tab 条 */}
      <div className="flex items-center justify-between gap-2 px-3 pt-2 shrink-0 flex-wrap">
        <div className="inline-flex items-center bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-0.5">
          {TAB_DEFS.map((t, idx) => {
            const active = tab === t.key;
            const count = counts[t.key] ?? 0;
            const nextActive = idx < TAB_DEFS.length - 1 && tab === TAB_DEFS[idx + 1]!.key;
            return (
              <React.Fragment key={t.key}>
                <button
                  type="button"
                  onClick={() => setTab(t.key)}
                  className={`inline-flex items-center gap-2 px-4 h-[30px] text-[12px] rounded-[2px] cursor-pointer transition-colors ${
                    active
                      ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  <span>{t.label}</span>
                  {count > 0 && (
                    <span className="text-[11px] opacity-80 tabular-nums">
                      {count.toLocaleString("zh-CN")}
                    </span>
                  )}
                </button>
                {idx < TAB_DEFS.length - 1 && !active && !nextActive && (
                  <span className="w-[1px] h-4 bg-[var(--border)]" />
                )}
              </React.Fragment>
            );
          })}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <select
            aria-label="估值价格口径"
            value={priceType}
            onChange={(e) => setPriceType(e.target.value as "sell" | "buy")}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            <option value="sell">估值：卖单最低价</option>
            <option value="buy">估值：买单最高价</option>
          </select>
          <RhineSearchField
            value={search}
            onChange={setSearch}
            onSubmit={() => void loadContracts()}
            placeholder="搜索标题 / 合同ID..."
            className="w-[180px]"
          />
        </div>
      </div>

      {/* 4. 筛选栏 */}
      <div className="flex items-center gap-2 px-3 py-2 shrink-0 flex-wrap text-[12px]">
        {tab !== "courier" && (
          <>
            <span>价格:</span>
            <RhineInput
              type="number"
              value={priceMin}
              onChange={(e) => setPriceMin(e.target.value)}
              placeholder="最低 ISK"
              className="w-28"
            />
            <span className="text-[var(--text-secondary)]">~</span>
            <RhineInput
              type="number"
              value={priceMax}
              onChange={(e) => setPriceMax(e.target.value)}
              placeholder="最高 ISK"
              className="w-28"
            />
          </>
        )}

        {tab === "item_exchange" && (
          <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={blueprintOnly}
              onChange={(e) => setBlueprintOnly(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>只看蓝图合同</span>
          </label>
        )}

        <span>剩余至少:</span>
        <RhineInput
          type="number"
          min={0}
          max={720}
          value={minHoursLeft}
          onChange={(e) => setMinHoursLeft(e.target.value)}
          placeholder="0"
          className="w-16"
        />
        <span className="text-[var(--text-secondary)]">小时</span>

        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={hideExpired}
            onChange={(e) => setHideExpired(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>隐藏已过期</span>
        </label>

        {tab === "courier" && (
          <>
            <span>跳数口径:</span>
            <select
              aria-label="跳数口径"
              value={jumpMode}
              onChange={(e) => {
                const next = e.target.value as typeof jumpMode;
                setJumpMode(next);
                void loadContracts({ jumpMode: next });
              }}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              {JUMP_MODE_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            {jumpMode === "custom" && (
              <RhineInput
                label="最低安全"
                type="number"
                step="0.05"
                min={-1}
                max={1}
                value={minSecurity}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  setMinSecurity(val);
                  if (Number.isFinite(val)) void loadContracts({ minSecurity: val });
                }}
                className="w-20"
              />
            )}
          </>
        )}

        <div className="flex-1" />

        <RhineButton size="compact" onClick={resetFilters}>
          重置
        </RhineButton>
        <RhineButton variant="primary" size="compact" onClick={() => void loadContracts()}>
          应用筛选
        </RhineButton>
      </div>

      {/* 5. 主表 + 可拖 SplitView 下半区 13 列合同物品明细 */}
      <div className="flex-1 min-h-0 px-3 pb-2">
        {tab === "courier" ? (
          <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)]">
            <RhineDataTable
              data={items}
              columns={mainColumns}
              persistKey="contract_courier_v3"
              rowHeight={26}
              selectedIndex={selectedIndex}
              getRowId={(r) => String(r.contract_id ?? "")}
              emptyText="本地尚无匹配的运输合同缓存"
              onRowClick={(row, idx) => {
                setSelectedIndex(idx);
                setSelectedContract(row);
              }}
              onRowDoubleClick={(row) => copySelectedIssuer(row)}
              getContextMenu={(row) => [
                { label: "复制发布者", onClick: () => copySelectedIssuer(row) },
                { label: "复制合同 ID", onClick: () => void copyToClipboard(String(row.contract_id ?? "")) },
                { separator: true, label: "" },
                { label: "AI 防骗与利润审计", onClick: () => handleAskAiContract(row) },
              ]}
            />
          </div>
        ) : (
          <RhineSplitView
            direction="vertical"
            initialRatio={0.6}
            persistKey={`contract_tab_split_${tab}`}
            first={
              <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)]">
                <RhineDataTable
                  data={items}
                  columns={mainColumns}
                  persistKey={`contract_${tab}_v3`}
                  rowHeight={26}
                  selectedIndex={selectedIndex}
                  getRowId={(r) => String(r.contract_id ?? "")}
                  emptyText="本地尚无匹配条件的合同缓存"
                  onRowClick={(row, idx) => void loadDetail(row, idx)}
                  onRowDoubleClick={(row) => copySelectedIssuer(row)}
                  getContextMenu={(row) => [
                    { label: "查看物品明细", onClick: () => void loadDetail(row, items.indexOf(row)) },
                    { label: "复制发布者", onClick: () => copySelectedIssuer(row) },
                    { label: "复制合同 ID", onClick: () => void copyToClipboard(String(row.contract_id ?? "")) },
                    {
                      label: "复制物品列表",
                      onClick: () => {
                        if (!detailItems.length || Number(selectedContract?.contract_id ?? 0) !== Number(row.contract_id ?? 0)) {
                          pushToast("提示", "请先点击合同加载物品明细", "info");
                          return;
                        }
                        const txt = detailItems
                          .map((d) => `${d.zh_name || d.en_name || d.type_id}\tx${d.quantity ?? 1}${d.unit_price ? `\t${Number(d.unit_price).toLocaleString("zh-CN")}` : ""}`)
                          .join("\n");
                        void copyToClipboard(txt);
                        pushToast("已复制物品列表", `共 ${detailItems.length} 项`, "success");
                      },
                    },
                    { separator: true, label: "" },
                    { label: "整单物品加入关注列表", onClick: () => void addContractWholeToWatchlist(row) },
                    { label: "AI 防骗与利润审计", onClick: () => handleAskAiContract(row) },
                  ]}
                />
              </div>
            }
            second={
              <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)] flex flex-col min-h-0">
                <div className="flex items-center justify-between gap-2 px-2.5 h-[28px] border-b border-[var(--border)] bg-[var(--bg-surface-light)]/55 shrink-0">
                  <span className="text-[11px] font-semibold text-[var(--text-secondary)] truncate">
                    {selectedContract
                      ? `合同物品 · #${String(selectedContract.contract_id)}（单价按合同星域计价，缺价回落 Jita）`
                      : "合同物品（选中上方合同查看；单价按该星域市价，缺价回落 Jita）"}
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {checkedDetailIds.size > 0 && (
                      <RhineButton
                        size="compact"
                        variant="primary"
                        onClick={() => void batchAddWatchlist(Array.from(checkedDetailIds))}
                      >
                        关注已勾 ({checkedDetailIds.size})
                      </RhineButton>
                    )}
                    {detailItems.length > 0 && (
                      <RhineButton
                        size="compact"
                        onClick={() => void batchAddWatchlist(detailItems.map((d) => Number(d.type_id ?? 0)))}
                      >
                        整单关注 ({detailItems.length})
                      </RhineButton>
                    )}
                  </div>
                </div>
                <div className="flex-1 min-h-0">
                  <RhineDataTable
                    data={detailItems}
                    columns={detailColumns}
                    persistKey="contract_items_detail_v3"
                    rowHeight={26}
                    emptyText={
                      selectedContract
                        ? detailLoading
                          ? "正在读取物品明细..."
                          : "该合同暂无缓存物品明细"
                        : "请选择一份合同以查看物品明细"
                    }
                    getContextMenu={(row) => {
                      const tid = Number(row.type_id ?? 0);
                      const batchIds = checkedDetailIds.size > 0 ? Array.from(checkedDetailIds) : tid ? [tid] : [];
                      return [
                        { label: "复制物品名", onClick: () => void copyToClipboard(formatBlueprintGameName(String(row.zh_name || row.name || tid))) },
                        { label: "复制 Type ID", onClick: () => void copyToClipboard(String(tid)) },
                        { separator: true, label: "" },
                        {
                          label: checkedDetailIds.size > 0 ? `批量加入关注列表 (${checkedDetailIds.size} 项)` : "加入关注列表",
                          onClick: () => void batchAddWatchlist(batchIds),
                        },
                      ];
                    }}
                  />
                </div>
              </div>
            }
          />
        )}
      </div>
    </div>
  );
};
