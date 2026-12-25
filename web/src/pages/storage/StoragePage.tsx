/**
 * 仓库管理页 StoragePage：共享机库切换、机库管理（10 列）与蓝图管理（14 列 + 双行价源 + 4 筛选器）
 * 双 Tab、全套右键多选菜单、剪贴板/钱包/蓝图导入审阅弹窗与底部可折叠 FAiDrawer 盘点摘要。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, formatBlueprintGameName } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import {
  RhineBadge,
  RhineButton,
  RhineInput,
  RhineSearchField,
} from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { FAiDrawer, type FAiDrawerMetric } from "../../components/ui/FAiDrawer";
import { RhineDataTable, type TableContextItem } from "../../components/table/RhineDataTable";
import {
  BatchCostPriceDialog,
  BlueprintPlanDialog,
  type BlueprintPlanActivity,
  getHangarDisplayLabel,
  HangarPickDialog,
  type HangarOption,
  type HangarPickItem,
  ImportReviewDialog,
  WalletPurchaseImportDialog,
} from "../../components/dialogs/StorageDialogs";
import { BlueprintImportReviewDialog } from "../../components/dialogs/ExtendedDialogs";
import { useShellStore } from "../../stores/useShellStore";

interface InventoryItemRow {
  id: number;
  type_id: number;
  hangar_id: number;
  hangar_name: string;
  display_name: string;
  name: string;
  zh_name: string;
  en_name: string;
  quantity: number;
  cost_price: number;
  plan_usage: number;
  plan_active: number;
  plan_remain: number;
  shortage: number;
  tied_capital: number;
  sell_price: number | null;
  sell_total: number | null;
  buy_price: number | null;
  price_credible: boolean | null;
  price_tip: string;
  volume: number;
}

interface BlueprintRow {
  id: number;
  blueprint_type_id: number;
  type_id: number;
  name: string;
  display_name: string;
  zh_name: string;
  en_name: string;
  hangar_id: number;
  hangar_name: string;
  product_type_id: number | null;
  product_name: string;
  product_quantity: number;
  is_bpo: boolean;
  is_copy: boolean;
  occupied: boolean;
  me_level: number;
  te_level: number;
  me: number;
  te: number;
  runs: number;
  runs_text: string;
  quantity: number;
  notes: string;
  tech_level: string;
  tech_level_num: number;
  is_reaction: boolean;
  market_group_id: number | null;
  base_time: number;
  mfg_time_text: string;
  cost_per_run: number;
  cost_per_run_text: string;
  status_text: string;
  status: string;
  material_cost: number | null;
  revenue: number | null;
  profit_per_run: number | null;
  margin_pct: number | null;
  margin: number | null;
}

interface PriceSettings {
  mat_hub: string;
  mat_price_type: "sell" | "buy" | "avg" | "tiered";
  mat_mult: number;
  prod_hub: string;
  prod_price_type: "sell" | "buy" | "avg";
  prod_mult: number;
}

interface MarketCategory {
  id: number;
  name: string;
}

interface BlueprintSummary {
  total: number;
  bpo: number;
  bpc: number;
  unused: number;
}

interface InventoryTotals {
  item_count: number;
  sell_total_value: number;
  unreliable_count: number;
  unreliable_value: number;
  book_total_cost: number;
}

const DEFAULT_PRICE_SETTINGS: PriceSettings = {
  mat_hub: "Jita",
  mat_price_type: "sell",
  mat_mult: 1.0,
  prod_hub: "Jita",
  prod_price_type: "sell",
  prod_mult: 1.0,
};

const PRICE_TYPE_OPTIONS: Array<{ value: "sell" | "buy"; label: string }> = [
  { value: "sell", label: "卖价" },
  { value: "buy", label: "买价" },
];

const BP_TYPE_FILTERS: Array<{ value: string; label: string }> = [
  { value: "all", label: "全部" },
  { value: "bpo", label: "蓝图原图" },
  { value: "bpc", label: "蓝图拷贝" },
  { value: "reaction", label: "反应公式" },
];

const BP_TECH_FILTERS: Array<{ value: string; label: string }> = [
  { value: "all", label: "全部" },
  { value: "T1", label: "T1" },
  { value: "T2", label: "T2" },
  { value: "T3", label: "T3" },
  { value: "faction", label: "势力" },
];

const PRICE_UNRELIABLE_TIP =
  "该物品的市场深度立不住价：卖侧挂单量极小（或根本没有买盘），" +
  "「最低卖单价」不代表能卖到的价；本行按卖单价的估值已不计入总额。";

function formatMfgTime(secs: number): string {
  if (!Number.isFinite(secs) || secs <= 0) return "-";
  const totalMin = Math.floor(secs / 60);
  const hTotal = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  const d = Math.floor(hTotal / 24);
  const h = hTotal % 24;
  return d > 0 ? `${d}d ${h}h ${m}m` : `${h}h ${m}m`;
}

function normalizePriceSettings(raw?: Partial<PriceSettings> | null): PriceSettings {
  const matMult = Number(raw?.mat_mult);
  const prodMult = Number(raw?.prod_mult);
  const matType =
    raw?.mat_price_type === "buy" || raw?.mat_price_type === "avg" || raw?.mat_price_type === "tiered"
      ? raw.mat_price_type
      : "sell";
  const prodType = raw?.prod_price_type === "buy" || raw?.prod_price_type === "avg" ? raw.prod_price_type : "sell";
  return {
    mat_hub: raw?.mat_hub || "Jita",
    mat_price_type: matType,
    mat_mult: Number.isFinite(matMult) && matMult > 0 ? matMult : 1.0,
    prod_hub: raw?.prod_hub || "Jita",
    prod_price_type: prodType,
    prod_mult: Number.isFinite(prodMult) && prodMult > 0 ? prodMult : 1.0,
  };
}

function itemDisplayName(row: InventoryItemRow): string {
  return row.display_name || row.zh_name || row.en_name || row.name || `ID:${row.type_id}`;
}

function bpDisplayName(row: BlueprintRow): string {
  return row.zh_name || row.display_name || row.name || row.en_name || `ID:${row.blueprint_type_id}`;
}

const EveIconCell: React.FC<{ typeId: number | null | undefined; size: number }> = ({ typeId, size }) => {
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
  }, [typeId]);
  if (!typeId || typeId <= 0 || failed) {
    return <span className="inline-block" style={{ width: size, height: size }} />;
  }
  return (
    <img
      src={`/api/icons/${typeId}.png`}
      alt=""
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
      className="object-contain block mx-auto select-none"
      style={{ width: size, height: size }}
    />
  );
};

interface PriceSourceRowProps {
  label: string;
  hub: string;
  priceType: "sell" | "buy" | "avg" | "tiered";
  mult: number;
  onChange: (patch: Partial<PriceSettings>) => void;
  hubKey: "mat_hub" | "prod_hub";
  typeKey: "mat_price_type" | "prod_price_type";
  multKey: "mat_mult" | "prod_mult";
}

const PriceSourceRow: React.FC<PriceSourceRowProps> = ({
  label,
  hub,
  priceType,
  mult,
  onChange,
  hubKey,
  typeKey,
  multKey,
}) => {
  const [multText, setMultText] = useState(() => mult.toFixed(2));
  useEffect(() => {
    setMultText(mult.toFixed(2));
  }, [mult]);

  const commitMult = () => {
    const parsed = Number(multText);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setMultText(mult.toFixed(2));
      return;
    }
    const clamped = Math.min(10, Math.max(0.1, Number(parsed.toFixed(2))));
    setMultText(clamped.toFixed(2));
    if (Math.abs(clamped - mult) > 0.0001) {
      onChange({ [multKey]: clamped });
    }
  };

  return (
    <div className="inline-flex items-center gap-1.5">
      <span
        style={{ fontSize: "var(--fs-base)" }}
        className="font-semibold text-[var(--text-primary)] whitespace-nowrap"
      >
        {label}
      </span>
      <select
        value={hub}
        onChange={(e) => onChange({ [hubKey]: e.target.value })}
        style={{ fontSize: "var(--fs-base)" }}
        className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      >
        {TRADE_HUBS.map((h) => (
          <option key={h.name} value={h.name}>
            {h.label}
          </option>
        ))}
      </select>
      <select
        value={priceType}
        onChange={(e) => onChange({ [typeKey]: e.target.value as "sell" | "buy" | "avg" | "tiered" })}
        style={{ fontSize: "var(--fs-base)" }}
        className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      >
        {typeKey === "mat_price_type" && <option value="tiered">智能分级</option>}
        {PRICE_TYPE_OPTIONS.map((pt) => (
          <option key={pt.value} value={pt.value}>
            {typeKey === "mat_price_type" && pt.value === "sell" ? "卖价(扫货)" : pt.label}
          </option>
        ))}
        {priceType === "avg" && <option value="avg">均价</option>}
      </select>
      <input
        type="number"
        min={0.1}
        max={10}
        step={0.05}
        value={multText}
        onChange={(e) => setMultText(e.target.value)}
        onBlur={commitMult}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.currentTarget.blur();
          }
        }}
        title="价格调整倍率（0.10 ~ 10.00）"
        style={{ fontSize: "var(--fs-base)" }}
        className="w-20 h-7 px-2 text-right tabular-nums bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      />
    </div>
  );
};

export const StoragePage: React.FC = () => {
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);
  const setNav = useShellStore((s) => s.setNav);

  const inventoryTick = useShellStore(
    (s) =>
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.inventory || 0) +
      (s.eventVersion.prices_updated || 0)
  );
  const industryTick = useShellStore(
    (s) => (s.eventVersion.plans_changed || 0) + (s.eventVersion.industry || 0)
  );
  const hangarTick = useShellStore((s) => s.eventVersion.hangar_config_changed || 0);

  const prevInvTick = useRef(inventoryTick);
  const prevIndTick = useRef(industryTick);
  const prevHangarTick = useRef(hangarTick);

  const [activeTab, setActiveTab] = useState<"items" | "blueprints">("items");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [hangarId, setHangarId] = useState<number | null>(null);
  const [hangarsLoaded, setHangarsLoaded] = useState(false);

  const [items, setItems] = useState<InventoryItemRow[]>([]);
  const [itemTotals, setItemTotals] = useState<InventoryTotals>({
    item_count: 0,
    sell_total_value: 0,
    unreliable_count: 0,
    unreliable_value: 0,
    book_total_cost: 0,
  });
  const [itemsLoading, setItemsLoading] = useState(false);

  const [blueprints, setBlueprints] = useState<BlueprintRow[]>([]);
  const [bpSummary, setBpSummary] = useState<BlueprintSummary>({ total: 0, bpo: 0, bpc: 0, unused: 0 });
  const [categories, setCategories] = useState<MarketCategory[]>([]);
  const [priceSettings, setPriceSettings] = useState<PriceSettings>(DEFAULT_PRICE_SETTINGS);
  const [bpsLoading, setBpsLoading] = useState(false);

  const [bpTypeFilter, setBpTypeFilter] = useState<string>("all");
  const [bpTechFilter, setBpTechFilter] = useState<string>("all");
  const [bpMarketGroupId, setBpMarketGroupId] = useState<number | null>(null);
  const [bpOnlyUnused, setBpOnlyUnused] = useState(false);
  const [bpSearchInput, setBpSearchInput] = useState("");
  const [bpSearchQuery, setBpSearchQuery] = useState("");

  const [drawerExpanded, setDrawerExpanded] = useState(false);

  const [importOpen, setImportOpen] = useState(false);
  const [importMode, setImportMode] = useState<"full" | "incremental">("full");
  const [walletImportOpen, setWalletImportOpen] = useState(false);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const [bpImportOpen, setBpImportOpen] = useState(false);
  const [clearBpOpen, setClearBpOpen] = useState(false);
  const [clearingBps, setClearingBps] = useState(false);

  const [batchCostItems, setBatchCostItems] = useState<
    { id: number; type_id?: number; name: string; cost_price: number }[]
  >([]);
  const [batchCostOpen, setBatchCostOpen] = useState(false);

  const [pickSourceHangar, setPickSourceHangar] = useState<HangarOption | null>(null);
  const [pickSourceSelectOpen, setPickSourceSelectOpen] = useState(false);

  const [planBp, setPlanBp] = useState<Record<string, unknown> | null>(null);
  const [planActivity, setPlanActivity] = useState<BlueprintPlanActivity>("manufacturing");
  const [planOpen, setPlanOpen] = useState(false);

  const [editQtyRow, setEditQtyRow] = useState<InventoryItemRow | null>(null);
  const [editQtyVal, setEditQtyVal] = useState(0);

  const [editBpTargets, setEditBpTargets] = useState<BlueprintRow[]>([]);
  const [editBpMode, setEditBpMode] = useState<"full" | "levels" | "runs" | "cost" | "hangar" | null>(null);
  const [bpMe, setBpMe] = useState(0);
  const [bpTe, setBpTe] = useState(0);
  const [bpRuns, setBpRuns] = useState(1);
  const [bpCostRun, setBpCostRun] = useState(0);
  const [bpTargetHangar, setBpTargetHangar] = useState(0);

  const [researchTarget, setResearchTarget] = useState<BlueprintRow | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setBpSearchQuery(bpSearchInput.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [bpSearchInput]);

  const loadHangars = useCallback(async () => {
    try {
      const res = await apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars");
      const list = Array.isArray(res.items) ? res.items : [];
      setHangars(list);
      setHangarId((prev) => {
        if (prev !== null && list.some((h) => h.id === prev)) return prev;
        return list[0]?.id ?? null;
      });
    } catch (err) {
      pushToast("加载机库列表失败", String(err), "error");
    } finally {
      setHangarsLoaded(true);
    }
  }, [pushToast]);

  const loadItems = useCallback(
    async (activeHangar: number | null = hangarId) => {
      if (activeHangar === null) {
        setItems([]);
        setItemTotals({
          item_count: 0,
          sell_total_value: 0,
          unreliable_count: 0,
          unreliable_value: 0,
          book_total_cost: 0,
        });
        return;
      }
      setItemsLoading(true);
      try {
        const res = await apiGet<{
          items?: InventoryItemRow[];
          item_count?: number;
          sell_total_value?: number;
          unreliable_count?: number;
          unreliable_value?: number;
          book_total_cost?: number;
        }>(`/api/inventory/items?hangar_id=${activeHangar}`);
        const rows = Array.isArray(res.items) ? res.items : [];
        setItems(rows);
        setItemTotals({
          item_count: Number(res.item_count ?? rows.length),
          sell_total_value: Number(res.sell_total_value ?? 0),
          unreliable_count: Number(res.unreliable_count ?? 0),
          unreliable_value: Number(res.unreliable_value ?? 0),
          book_total_cost: Number(res.book_total_cost ?? 0),
        });
      } catch (err) {
        pushToast("加载机库物品失败", String(err), "error");
      } finally {
        setItemsLoading(false);
      }
    },
    [hangarId, pushToast]
  );

  const loadBlueprints = useCallback(
    async (activeHangar: number | null = hangarId) => {
      if (activeHangar === null) {
        setBlueprints([]);
        setBpSummary({ total: 0, bpo: 0, bpc: 0, unused: 0 });
        return;
      }
      setBpsLoading(true);
      try {
        const params = new URLSearchParams();
        params.set("hangar_id", String(activeHangar));
        if (bpTypeFilter && bpTypeFilter !== "all") params.set("type_filter", bpTypeFilter);
        if (bpTechFilter && bpTechFilter !== "all" && bpTechFilter !== "faction") {
          params.set("tech_level", bpTechFilter);
        }
        if (bpMarketGroupId !== null) params.set("market_group_id", String(bpMarketGroupId));
        if (bpSearchQuery) params.set("q", bpSearchQuery);
        const qs = params.toString();
        const res = await apiGet<{
          items?: BlueprintRow[];
          summary?: BlueprintSummary;
          categories?: MarketCategory[];
          price_settings?: Partial<PriceSettings>;
        }>(`/api/inventory/blueprints${qs ? `?${qs}` : ""}`);
        setBlueprints(Array.isArray(res.items) ? res.items : []);
        if (res.summary) setBpSummary(res.summary);
        if (Array.isArray(res.categories)) setCategories(res.categories);
        if (res.price_settings) setPriceSettings(normalizePriceSettings(res.price_settings));
      } catch (err) {
        pushToast("加载蓝图库失败", String(err), "error");
      } finally {
        setBpsLoading(false);
      }
    },
    [hangarId, bpTypeFilter, bpTechFilter, bpMarketGroupId, bpSearchQuery, pushToast]
  );

  useEffect(() => {
    void loadHangars();
  }, [loadHangars]);

  useEffect(() => {
    if (!hangarsLoaded) return;
    void loadItems(hangarId);
  }, [hangarsLoaded, hangarId, loadItems]);

  useEffect(() => {
    if (!hangarsLoaded) return;
    void loadBlueprints(hangarId);
  }, [hangarsLoaded, hangarId, bpTypeFilter, bpTechFilter, bpMarketGroupId, bpSearchQuery, loadBlueprints]);

  useEffect(() => {
    if (prevHangarTick.current === hangarTick) return;
    prevHangarTick.current = hangarTick;
    void loadHangars();
  }, [hangarTick, loadHangars]);

  useEffect(() => {
    if (prevInvTick.current === inventoryTick) return;
    prevInvTick.current = inventoryTick;
    void loadItems(hangarId);
    void loadBlueprints(hangarId);
  }, [inventoryTick, hangarId, loadItems, loadBlueprints]);

  useEffect(() => {
    if (prevIndTick.current === industryTick) return;
    prevIndTick.current = industryTick;
    void loadItems(hangarId);
    void loadBlueprints(hangarId);
  }, [industryTick, hangarId, loadItems, loadBlueprints]);

  const currentHangar = useMemo(
    () => (hangarId !== null ? hangars.find((h) => h.id === hangarId) ?? null : null),
    [hangars, hangarId]
  );

  const currentHangarLabel = currentHangar ? getHangarDisplayLabel(currentHangar) : "未配置机库";

  const filteredBlueprints = useMemo(() => {
    return blueprints.filter((bp) => {
      if (bpOnlyUnused && bp.occupied) return false;
      if (bpTechFilter === "faction") {
        const tl = String(bp.tech_level || "");
        if (bp.tech_level_num < 4 && !tl.includes("势力") && !tl.toLowerCase().includes("faction")) {
          return false;
        }
      }
      return true;
    });
  }, [blueprints, bpOnlyUnused, bpTechFilter]);

  const shortageItems = useMemo(
    () => items.filter((r) => Number(r.shortage || 0) > 0),
    [items]
  );

  const handlePriceSettingsChange = useCallback(
    async (patch: Partial<PriceSettings>) => {
      const next = normalizePriceSettings({ ...priceSettings, ...patch });
      setPriceSettings(next);
      try {
        await apiSend("PATCH", "/api/system/settings", { price_settings: next });
        await loadBlueprints(hangarId);
      } catch (err) {
        pushToast("更新价格源设置失败", String(err), "error");
        setPriceSettings(priceSettings);
      }
    },
    [priceSettings, hangarId, loadBlueprints, pushToast]
  );

  const handleOpenImport = (mode: "full" | "incremental") => {
    if (hangars.length === 0) {
      pushToast("暂无可用机库", "请先点击「管理机库」新建机库", "warning");
      return;
    }
    setImportMode(mode);
    setImportOpen(true);
  };

  const handleSaveQty = async () => {
    if (!editQtyRow) return;
    const qty = Math.max(0, Math.round(editQtyVal));
    try {
      await apiSend("PATCH", `/api/inventory/items/${editQtyRow.id}`, { quantity: qty });
      pushToast("已修改数量", `${itemDisplayName(editQtyRow)} → ${fmtNum(qty)}`, "success");
      setEditQtyRow(null);
      await loadItems(hangarId);
    } catch (err) {
      pushToast("修改数量失败", String(err), "error");
    }
  };

  const handleDeleteItems = async (rows: InventoryItemRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    try {
      if (ids.length === 1) {
        await apiSend("DELETE", `/api/inventory/items/${ids[0]}`);
      } else {
        await apiSend("POST", "/api/inventory/items/batch-delete", { item_ids: ids });
      }
      pushToast("已删除库存", ids.length === 1 ? itemDisplayName(rows[0]) : `已删除 ${ids.length} 项`, "success");
      await loadItems(hangarId);
    } catch (err) {
      pushToast("删除失败", String(err), "error");
    }
  };

  const handleMoveItems = async (rows: InventoryItemRow[], targetHangarId: number) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    const target = hangars.find((h) => h.id === targetHangarId);
    try {
      await apiSend("POST", "/api/inventory/items/batch-move", {
        item_ids: ids,
        target_hangar_id: targetHangarId,
      });
      pushToast(
        "已移动机库",
        `已移动 ${ids.length} 项 → ${target ? getHangarDisplayLabel(target) : targetHangarId}`,
        "success"
      );
      await loadItems(hangarId);
    } catch (err) {
      pushToast("移动失败", String(err), "error");
    }
  };

  const handlePickConfirm = async (picked: HangarPickItem[]) => {
    const destId = hangarId ?? hangars[0]?.id;
    if (!destId || picked.length === 0) return;
    try {
      await apiSend("POST", "/api/inventory/items/batch-move", {
        item_ids: picked.map((p) => p.id),
        target_hangar_id: destId,
      });
      pushToast("已从其他机库移入", `已移入 ${picked.length} 项到 ${currentHangarLabel}`, "success");
      setPickSourceHangar(null);
      await loadItems(hangarId);
    } catch (err) {
      pushToast("移入失败", String(err), "error");
    }
  };

  const handleAddWatchlist = async (row: InventoryItemRow) => {
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: row.type_id,
        region: priceSettings.prod_hub || "Jita",
        note: `源自机库：${row.hangar_name || currentHangarLabel}`,
      });
      pushToast("已加入关注", `${itemDisplayName(row)} (${priceSettings.prod_hub || "Jita"})`, "success");
    } catch (err) {
      pushToast("加入关注失败", String(err), "error");
    }
  };

  const openBatchCost = (targets: InventoryItemRow[]) => {
    const list = targets
      .map((r) => ({
        id: r.id,
        type_id: r.type_id,
        name: itemDisplayName(r),
        cost_price: Number(r.cost_price ?? 0),
      }))
      .filter((x) => x.id > 0);
    if (!list.length) {
      pushToast("无有效记录", "请先选择至少一条库存记录", "warning");
      return;
    }
    setBatchCostItems(list);
    setBatchCostOpen(true);
  };

  const handleDeleteBlueprints = async (rows: BlueprintRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    try {
      if (ids.length === 1) {
        await apiSend("DELETE", `/api/inventory/blueprints/${ids[0]}`);
      } else {
        await apiSend("POST", "/api/inventory/blueprints/batch-delete", { blueprint_ids: ids });
      }
      pushToast("已删除蓝图", ids.length === 1 ? bpDisplayName(rows[0]) : `已删除 ${ids.length} 张蓝图`, "success");
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("删除蓝图失败", String(err), "error");
    }
  };

  const handleClearHangarBlueprints = async () => {
    if (hangarId === null) return;
    setClearingBps(true);
    try {
      const res = await apiGet<{ items?: BlueprintRow[] }>(`/api/inventory/blueprints?hangar_id=${hangarId}`);
      const ids = (Array.isArray(res.items) ? res.items : []).map((r) => r.id).filter((id) => id > 0);
      if (ids.length === 0) {
        pushToast("当前机库无蓝图", `${currentHangarLabel} 已经是空的`, "info");
        setClearBpOpen(false);
        return;
      }
      const delRes = await apiSend<{ deleted?: number }>("POST", "/api/inventory/blueprints/batch-delete", {
        blueprint_ids: ids,
      });
      pushToast("已清空机库蓝图", `共删除 ${Number(delRes.deleted ?? ids.length)} 张蓝图`, "success");
      setClearBpOpen(false);
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("清空机库蓝图失败", String(err), "error");
    } finally {
      setClearingBps(false);
    }
  };

  const handleAutoFillCost = async (rows: BlueprintRow[]) => {
    const candidates = rows.filter((r) => !r.is_bpo && (r.tech_level_num === 2 || r.tech_level_num === 3));
    if (!candidates.length) {
      pushToast("无可填充蓝图", "未找到 T2/T3 蓝图拷贝（BPC）；原图与 T1 不支持发明期望成本填充", "warning");
      return;
    }
    try {
      const res = await apiSend<{ updated?: number; skipped?: number }>(
        "POST",
        "/api/inventory/blueprints/auto-fill-cost",
        { blueprint_ids: candidates.map((c) => c.id) }
      );
      pushToast(
        "自动填充完成",
        `已更新 ${res.updated ?? 0} 张 T2/T3 BPC 蓝图成本${res.skipped ? `，跳过 ${res.skipped} 张` : ""}`,
        "success"
      );
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("自动填充失败", String(err), "error");
    }
  };

  const handleBatchAddToManufacturingPlan = async (rows: BlueprintRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    try {
      const res = await apiSend<{ groups?: number; blueprint_count?: number; skipped?: number }>(
        "POST",
        "/api/inventory/blueprints/add-to-plan",
        { blueprint_ids: ids }
      );
      pushToast(
        "已加入制造规划",
        `合并为 ${res.groups ?? 0} 条计划（${res.blueprint_count ?? ids.length} 张蓝图）${res.skipped ? `，跳过 ${res.skipped} 张` : ""}`,
        "success"
      );
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("加入制造规划失败", String(err), "error");
    }
  };

  const openBpEdit = (
    rows: BlueprintRow[],
    mode: "full" | "levels" | "runs" | "cost" | "hangar"
  ) => {
    if (!rows.length) return;
    const first = rows[0];
    setEditBpTargets(rows);
    setEditBpMode(mode);
    setBpMe(Number(first.me_level ?? first.me ?? 0));
    setBpTe(Number(first.te_level ?? first.te ?? 0));
    setBpRuns(first.is_bpo ? 0 : Math.max(1, Number(first.runs ?? 1)));
    setBpCostRun(Number(first.cost_per_run ?? 0));
    setBpTargetHangar(Number(first.hangar_id ?? hangars[0]?.id ?? 0));
  };

  const handleSaveBpEdit = async () => {
    if (!editBpMode || !editBpTargets.length) return;
    const ids = editBpTargets.map((r) => r.id);
    const hasBpo = editBpTargets.some((r) => r.is_bpo);
    const hasBpc = editBpTargets.some((r) => !r.is_bpo);

    if ((editBpMode === "full" || editBpMode === "runs") && editBpTargets.length === 1) {
      if (hasBpo && bpRuns < 0) {
        pushToast("参数无效", "原图（BPO）流程数不能为负数", "warning");
        return;
      }
      if (hasBpc && bpRuns < 1) {
        pushToast("参数无效", "拷贝图（BPC）流程数必须大于等于 1", "warning");
        return;
      }
    }

    try {
      if (editBpMode === "hangar") {
        if (!bpTargetHangar) return;
        await apiSend("POST", "/api/inventory/blueprints/batch-move", {
          blueprint_ids: ids,
          target_hangar_id: bpTargetHangar,
        });
      } else if (ids.length === 1) {
        const body: Record<string, unknown> = {};
        if (editBpMode === "full" || editBpMode === "levels") {
          body.me_level = Math.max(0, Math.min(10, Math.round(bpMe)));
          body.te_level = Math.max(0, Math.min(20, Math.round(bpTe)));
        }
        if (editBpMode === "full" || editBpMode === "runs") {
          body.runs = hasBpo ? 0 : Math.max(1, Math.round(bpRuns));
        }
        if (editBpMode === "full" || editBpMode === "cost") {
          body.cost_per_run = Math.max(0, Number(bpCostRun) || 0);
        }
        if (editBpMode === "full" && bpTargetHangar) {
          body.hangar_id = bpTargetHangar;
        }
        await apiSend("PATCH", `/api/inventory/blueprints/${ids[0]}`, body);
      } else {
        const body: Record<string, unknown> = { blueprint_ids: ids };
        if (editBpMode === "full" || editBpMode === "levels") {
          body.me_level = Math.max(0, Math.min(10, Math.round(bpMe)));
          body.te_level = Math.max(0, Math.min(20, Math.round(bpTe)));
        }
        if (editBpMode === "runs") {
          body.runs = Math.max(hasBpc ? 1 : 0, Math.round(bpRuns));
        }
        if (editBpMode === "full" || editBpMode === "cost") {
          body.cost_per_run = Math.max(0, Number(bpCostRun) || 0);
        }
        await apiSend("POST", "/api/inventory/blueprints/batch-update", body);
        if (editBpMode === "full" && bpTargetHangar) {
          await apiSend("POST", "/api/inventory/blueprints/batch-move", {
            blueprint_ids: ids,
            target_hangar_id: bpTargetHangar,
          });
        }
      }
      pushToast("蓝图已更新", ids.length === 1 ? bpDisplayName(editBpTargets[0]) : `已更新 ${ids.length} 张蓝图`, "success");
      setEditBpMode(null);
      setEditBpTargets([]);
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("更新蓝图失败", String(err), "error");
    }
  };

  const openBlueprintPlan = (row: BlueprintRow, activity: BlueprintPlanActivity) => {
    setPlanBp({ ...row });
    setPlanActivity(activity);
    setPlanOpen(true);
  };

  const handlePushDrawerToAi = () => {
    if (activeTab === "items") {
      addAiContextPill({
        id: `storage:hangar:${hangarId ?? "all"}`,
        label: `机库：${currentHangarLabel}`,
        type: "hangar",
        data: {
          hangar_id: hangarId,
          hangar_label: currentHangarLabel,
          item_count: itemTotals.item_count,
          sell_total_value: itemTotals.sell_total_value,
          book_total_cost: itemTotals.book_total_cost,
          unreliable_count: itemTotals.unreliable_count,
          unreliable_value: itemTotals.unreliable_value,
          shortage_count: shortageItems.length,
        },
      });
      askAi(
        `请盘点「${currentHangarLabel}」机库当前库存（共 ${itemTotals.item_count} 项，按卖单总估值 ${fmtIsk(
          itemTotals.sell_total_value,
          0
        )} ISK，账面总成本 ${fmtIsk(itemTotals.book_total_cost, 0)} ISK，缺口物品 ${shortageItems.length} 项），给出补货、变现与高毛利消耗建议。`
      );
      return;
    }

    addAiContextPill({
      id: `storage:blueprints:${hangarId ?? "all"}`,
      label: `蓝图：${currentHangarLabel}`,
      type: "blueprint_summary",
      data: {
        hangar_id: hangarId,
        hangar_label: currentHangarLabel,
        summary: bpSummary,
        price_settings: priceSettings,
      },
    });
    askAi(
      `请分析「${currentHangarLabel}」蓝图组合（总计 ${bpSummary.total} 张，BPO ${bpSummary.bpo} 张，BPC ${bpSummary.bpc} 张，从未使用 ${bpSummary.unused} 张），结合当前价源（材料 ${priceSettings.mat_hub}/${priceSettings.mat_price_type} ×${priceSettings.mat_mult.toFixed(
        2
      )}，成品 ${priceSettings.prod_hub}/${priceSettings.prod_price_type} ×${priceSettings.prod_mult.toFixed(
        2
      )}）推荐优先开工或研究的蓝图。`
    );
  };

  /** 机库 10 列（严格对齐 InvTableModel._HEADERS 与 inventory_bridge.itemColumns）。 */
  const itemColumns = useMemo<ColumnDef<InventoryItemRow, unknown>[]>(
    () => [
      {
        id: "icon",
        header: "图标",
        enableSorting: false,
        size: 40,
        meta: { align: "center" },
        cell: (c) => <EveIconCell typeId={c.row.original.type_id} size={26} />,
      },
      {
        id: "name",
        header: "名称",
        accessorFn: (r) => itemDisplayName(r),
        size: 240,
        meta: { align: "left", stretch: true },
        cell: (c) => <span className="text-[var(--text-bright)]">{String(c.getValue())}</span>,
      },
      {
        id: "quantity",
        header: "库存数量",
        accessorKey: "quantity",
        size: 92,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtNum(Number(c.getValue() ?? 0))}</span>,
      },
      {
        id: "cost_price",
        header: "单个成本记录",
        accessorKey: "cost_price",
        size: 112,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return <span className="tabular-nums">{v > 0 ? fmtNum(v, 2) : "-"}</span>;
        },
      },
      {
        id: "plan_usage",
        header: "规划占用",
        accessorKey: "plan_usage",
        size: 84,
        meta: { align: "right", numeric: true, tooltip: () => "待启动计划预留" },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return <span className="tabular-nums">{v > 0 ? fmtNum(v) : "0"}</span>;
        },
      },
      {
        id: "plan_remain",
        header: "规划剩余",
        accessorFn: (r) => r.plan_remain ?? r.quantity,
        size: 84,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtNum(Number(c.getValue() ?? 0))}</span>,
      },
      {
        id: "gap",
        header: "缺口",
        accessorFn: (r) => Math.max(0, Number(r.plan_usage || 0) - Number(r.quantity || 0)),
        size: 84,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const gap = Number(c.getValue() ?? 0);
          return gap > 0 ? (
            <span className="tabular-nums font-medium text-[var(--accent-red)]">缺 {fmtNum(gap)}</span>
          ) : (
            <span className="text-[var(--text-secondary)]">-</span>
          );
        },
      },
      {
        id: "locked_isk",
        header: "占用资金",
        accessorFn: (r) => Number(r.cost_price || 0) * Number(r.quantity || 0),
        size: 112,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return <span className="tabular-nums">{v > 0 ? fmtNum(v, 0) : "-"}</span>;
        },
      },
      {
        id: "sell_total",
        header: "按卖单总价值",
        accessorFn: (r) => (r.sell_price !== null ? Number(r.quantity || 0) * Number(r.sell_price || 0) : 0),
        size: 122,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) => (r.price_credible === false ? r.price_tip || PRICE_UNRELIABLE_TIP : ""),
        },
        cell: (c) => {
          const row = c.row.original;
          if (row.sell_price === null || row.sell_price === undefined) {
            return <span className="text-[var(--text-secondary)]">-</span>;
          }
          const total = Number(row.quantity || 0) * Number(row.sell_price || 0);
          const unreliable = row.price_credible === false;
          return (
            <span
              className={`tabular-nums ${unreliable ? "text-[var(--accent-orange)] font-medium" : ""}`}
              title={unreliable ? row.price_tip || PRICE_UNRELIABLE_TIP : undefined}
            >
              {fmtNum(total, 0)}
            </span>
          );
        },
      },
      {
        id: "price_credible",
        header: "估值可信",
        accessorFn: (r) => (r.price_credible === true ? 2 : r.price_credible === false ? 0 : 1),
        size: 102,
        meta: {
          align: "left",
          tooltip: (r) => (r.price_credible === false ? r.price_tip || PRICE_UNRELIABLE_TIP : ""),
        },
        cell: (c) => {
          const credible = c.row.original.price_credible;
          if (credible === null || credible === undefined) {
            return <span className="text-[var(--text-secondary)]">-</span>;
          }
          if (credible) return <span className="text-[var(--text-primary)]">可</span>;
          return (
            <span
              className="text-[var(--accent-orange)] font-medium"
              title={c.row.original.price_tip || PRICE_UNRELIABLE_TIP}
            >
              ⚠ 市价不可信
            </span>
          );
        },
      },
    ],
    []
  );

  /** 蓝图 14 列（严格对齐 BlueprintTableModel._HEADERS 与 inventory_bridge.blueprintColumns）。 */
  const blueprintColumns = useMemo<ColumnDef<BlueprintRow, unknown>[]>(
    () => [
      {
        id: "icon",
        header: "图标",
        accessorFn: (r) => r.product_type_id ?? 0,
        size: 36,
        meta: { align: "center" },
        cell: (c) => <EveIconCell typeId={c.row.original.product_type_id} size={20} />,
      },
      {
        id: "name",
        header: "名称",
        accessorFn: (r) => bpDisplayName(r),
        size: 185,
        meta: { align: "left", stretch: true },
        cell: (c) => <span className="text-[var(--text-bright)]">{String(c.getValue())}</span>,
      },
      {
        id: "bp_type",
        header: "类型",
        accessorFn: (r) => (r.is_bpo ? "蓝图原图" : "蓝图拷贝"),
        size: 112,
        meta: { align: "left" },
        cell: (c) => {
          const r = c.row.original;
          const base = r.is_bpo ? "蓝图原图" : "蓝图拷贝";
          const txt = r.occupied ? `${base}（占用中）` : base;
          return (
            <span className={r.occupied ? "text-[var(--accent-orange)] font-medium" : ""}>{txt}</span>
          );
        },
      },
      {
        id: "me_level",
        header: "材料等级",
        accessorKey: "me_level",
        size: 70,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{String(c.getValue() ?? 0)}</span>,
      },
      {
        id: "te_level",
        header: "时间等级",
        accessorKey: "te_level",
        size: 70,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{String(c.getValue() ?? 0)}</span>,
      },
      {
        id: "product_name",
        header: "产物名称",
        accessorKey: "product_name",
        size: 140,
        meta: { align: "left" },
        cell: (c) => String(c.getValue() || "-"),
      },
      {
        id: "base_time",
        header: "制造时间",
        accessorKey: "base_time",
        size: 92,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const r = c.row.original;
          return <span className="tabular-nums">{r.mfg_time_text || formatMfgTime(r.base_time)}</span>;
        },
      },
      {
        id: "runs",
        header: "流程数量",
        accessorFn: (r) => (r.is_bpo ? Number.POSITIVE_INFINITY : Number(r.runs || 0)),
        size: 76,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const r = c.row.original;
          return <span className="tabular-nums">{r.is_bpo ? "无限" : fmtNum(r.runs)}</span>;
        },
      },
      {
        id: "material_cost",
        header: "材料成本",
        accessorFn: (r) => r.material_cost ?? -1,
        size: 108,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = c.row.original.material_cost;
          return (
            <span className="tabular-nums">
              {v !== null && v !== undefined ? `${fmtNum(v, 0)} ISK` : "-"}
            </span>
          );
        },
      },
      {
        id: "revenue",
        header: "销售收入",
        accessorFn: (r) => r.revenue ?? -1,
        size: 108,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = c.row.original.revenue;
          return (
            <span className="tabular-nums">
              {v !== null && v !== undefined ? `${fmtNum(v, 0)} ISK` : "-"}
            </span>
          );
        },
      },
      {
        id: "profit_per_run",
        header: "每流程利润",
        accessorFn: (r) => r.profit_per_run ?? Number.NEGATIVE_INFINITY,
        size: 116,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = c.row.original.profit_per_run;
          if (v === null || v === undefined) {
            return <span className="text-[var(--text-secondary)]">-</span>;
          }
          return (
            <span
              className={`tabular-nums font-medium ${
                v >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
              }`}
            >
              {`${fmtNum(v, 0)} ISK`}
            </span>
          );
        },
      },
      {
        id: "margin_pct",
        header: "利润率",
        accessorFn: (r) => r.margin_pct ?? Number.NEGATIVE_INFINITY,
        size: 84,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = c.row.original.margin_pct;
          if (v === null || v === undefined) {
            return <span className="text-[var(--text-secondary)]">-</span>;
          }
          return (
            <span
              className={`tabular-nums font-medium ${
                v >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
              }`}
            >
              {`${v >= 0 ? "+" : ""}${v.toFixed(1)}%`}
            </span>
          );
        },
      },
      {
        id: "status_text",
        header: "状态",
        accessorFn: (r) => r.status_text || r.status || "-",
        size: 136,
        meta: { align: "left" },
        cell: (c) => String(c.getValue()),
      },
      {
        id: "cost_per_run",
        header: "蓝图成本",
        accessorKey: "cost_per_run",
        size: 112,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const r = c.row.original;
          if (r.is_bpo || (r.tech_level_num !== 2 && r.tech_level_num !== 3)) {
            return <span className="text-[var(--text-secondary)]">—</span>;
          }
          return (
            <span className="tabular-nums">
              {r.cost_per_run > 0 ? `${fmtNum(r.cost_per_run, 0)} ISK` : "—"}
            </span>
          );
        },
      },
    ],
    []
  );

  const drawerMetrics = useMemo<FAiDrawerMetric[]>(() => {
    if (activeTab === "blueprints") {
      return [
        { label: "蓝图总数", value: fmtNum(bpSummary.total), sub: `当前筛出 ${filteredBlueprints.length}` },
        { label: "原图 (BPO)", value: fmtNum(bpSummary.bpo), tone: "cyan" },
        { label: "拷贝 (BPC)", value: fmtNum(bpSummary.bpc), tone: "default" },
        {
          label: "从未使用",
          value: fmtNum(bpSummary.unused),
          tone: bpSummary.unused > 0 ? "warn" : "good",
          sub: bpSummary.unused > 0 ? "可优先排产或出售" : "全部已使用",
        },
      ];
    }
    return [
      { label: "库存项数", value: fmtNum(itemTotals.item_count), sub: currentHangarLabel },
      { label: "售卖总估值", value: `${fmtIsk(itemTotals.sell_total_value, 1)}`, tone: "cyan" },
      { label: "账面总成本", value: `${fmtIsk(itemTotals.book_total_cost, 1)}` },
      {
        label: "规划缺口项",
        value: fmtNum(shortageItems.length),
        tone: shortageItems.length > 0 ? "bad" : "good",
      },
      {
        label: "不可信市价项",
        value: fmtNum(itemTotals.unreliable_count),
        tone: itemTotals.unreliable_count > 0 ? "warn" : "good",
        sub:
          itemTotals.unreliable_count > 0
            ? `${fmtIsk(itemTotals.unreliable_value, 0)} 未计入`
            : "估值口径正常",
      },
      {
        label: "账面盈亏估测",
        value: fmtIsk(itemTotals.sell_total_value - itemTotals.book_total_cost, 1),
        tone:
          itemTotals.sell_total_value - itemTotals.book_total_cost >= 0 ? "good" : "bad",
      },
    ];
  }, [activeTab, bpSummary, filteredBlueprints.length, itemTotals, currentHangarLabel, shortageItems.length]);

  const drawerSummary = useMemo(() => {
    if (activeTab === "blueprints") {
      return `蓝图 ${bpSummary.total} 张 · 原图 ${bpSummary.bpo} · 拷贝 ${bpSummary.bpc} · 从未使用 ${bpSummary.unused}`;
    }
    const base = `项数 ${itemTotals.item_count} · 卖单估值 ${fmtIsk(itemTotals.sell_total_value, 1)} · 账面成本 ${fmtIsk(
      itemTotals.book_total_cost,
      1
    )} · 缺口 ${shortageItems.length} 项`;
    if (itemTotals.unreliable_count > 0) {
      return `${base} · ⚠ ${itemTotals.unreliable_count} 项市价不可信`;
    }
    return base;
  }, [activeTab, bpSummary, itemTotals, shortageItems.length]);

  const otherHangarsForPick = useMemo(
    () => hangars.filter((h) => h.id !== hangarId),
    [hangars, hangarId]
  );

  return (
    <div className="flex flex-col w-full h-full p-2.5 gap-2 min-h-0">
      {/* 共享机库选择器 */}
      <div className="shrink-0 flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-primary)]">
            机库:
          </span>
          <select
            value={hangarId ?? ""}
            onChange={(e) => {
              if (e.target.value) setHangarId(Number(e.target.value));
            }}
            style={{ fontSize: "var(--fs-base)" }}
            className="h-7 min-w-[240px] max-w-[360px] px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            {hangars.length === 0 && <option value="">暂无机库</option>}
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {getHangarDisplayLabel(h)}
              </option>
            ))}
          </select>
          <RhineButton size="compact" onClick={() => openDialog("hangar-settings")}>
            管理机库
          </RhineButton>
        </div>

        <div className="flex items-center gap-1.5">
          <RhineButton
            size="compact"
            icon="arrows-clockwise"
            onClick={() => {
              void loadHangars();
              void loadItems(hangarId);
              void loadBlueprints(hangarId);
            }}
          >
            刷新
          </RhineButton>
        </div>
      </div>

      {/* 靠左紧凑双 Tab */}
      <div className="shrink-0 flex items-center border-b border-[var(--border)]">
        <button
          type="button"
          onClick={() => setActiveTab("items")}
          style={{ fontSize: "var(--fs-base)" }}
          className={`px-3.5 py-1.5 border-b-2 transition-colors ${
            activeTab === "items"
              ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold bg-[var(--bg-surface)]"
              : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          机库管理
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("blueprints")}
          style={{ fontSize: "var(--fs-base)" }}
          className={`px-3.5 py-1.5 border-b-2 transition-colors ${
            activeTab === "blueprints"
              ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold bg-[var(--bg-surface)]"
              : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          蓝图管理
        </button>
      </div>

      {/* Tab 1：机库管理 */}
      {activeTab === "items" && (
        <div className="flex-1 min-h-0 flex flex-col gap-2">
          <div className="shrink-0 flex items-center gap-2 flex-wrap">
            <RhineButton variant="primary" onClick={() => handleOpenImport("full")}>
              库存修正
            </RhineButton>
            <RhineButton
              onClick={() => handleOpenImport("incremental")}
              title="读取剪贴板（游戏内复制物品 Ctrl+C），按增量累加的方式加入当前机库（只增不减）"
            >
              增量粘贴
            </RhineButton>
            <RhineButton
              onClick={() => setWalletImportOpen(true)}
              title="在游戏「钱包 → 交易记录」里 Ctrl+A/C 复制后点这里：把负 ISK 的买入行按单价（成本）入到指定机库"
            >
              从钱包交易记录粘贴
            </RhineButton>
            <RhineButton onClick={() => setCoverageOpen(true)}>
              查看规划缺失材料
            </RhineButton>
            <div className="flex-1" />
            <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-secondary)] tabular-nums">
              {itemsLoading ? "加载中..." : `共 ${itemTotals.item_count} 项`}
            </span>
          </div>

          {/* 售卖总估值汇总条 */}
          <div className="shrink-0 flex items-center justify-between gap-3 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
            <div className="flex items-center gap-3 flex-wrap">
              <span
                style={{ fontSize: "var(--fs-md)" }}
                className="font-bold text-[var(--primary)] tabular-nums"
              >
                按卖单价格: {fmtNum(itemTotals.sell_total_value, 0)} ISK
              </span>
              {itemTotals.unreliable_count > 0 && (
                <RhineBadge tone="yellow" className="tabular-nums">
                  <span title={PRICE_UNRELIABLE_TIP}>
                    ⚠ {itemTotals.unreliable_count} 项市价不可信，{fmtNum(itemTotals.unreliable_value, 0)} ISK 未计入
                  </span>
                </RhineBadge>
              )}
            </div>
            <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-secondary)] tabular-nums">
              账面总成本：<b className="text-[var(--text-bright)]">{fmtNum(itemTotals.book_total_cost, 0)} ISK</b>
            </span>
          </div>

          <div className="flex-1 min-h-0 flex flex-col">
            <RhineDataTable<InventoryItemRow>
              data={items}
              columns={itemColumns}
              persistKey="storage_items_v2"
              showSearchBar
              searchPlaceholder="搜索物品名称或 Type ID..."
              getRowId={(r) => String(r.id)}
              emptyText={itemsLoading ? "加载机库数据中..." : "暂无机库库存记录"}
              getContextMenu={(row, selected) => {
                const targetRows = selected.length > 0 ? selected : [row];
                const single = targetRows.length === 1;
                const moveTargets = hangars.filter((h) =>
                  targetRows.some((r) => r.hangar_id !== h.id)
                );
                const moveEntries: TableContextItem<InventoryItemRow>[] =
                  moveTargets.length > 0
                    ? [
                        {
                          label: targetRows.length > 1 ? `移动到 (${targetRows.length} 项)` : "移动到",
                          icon: "warehouse",
                          children: moveTargets.map((h) => ({
                            label: getHangarDisplayLabel(h),
                            onClick: () => void handleMoveItems(targetRows, h.id),
                          })),
                        },
                      ]
                    : [];
                return [
                  ...(single
                    ? [
                        {
                          label: "编辑数量",
                          icon: "wrench",
                          onClick: () => {
                            setEditQtyRow(row);
                            setEditQtyVal(Number(row.quantity ?? 0));
                          },
                        },
                      ]
                    : []),
                  {
                    label: targetRows.length > 1 ? `编辑成本价 (${targetRows.length} 项)` : "编辑成本价",
                    icon: "coins",
                    onClick: () => openBatchCost(targetRows),
                  },
                  {
                    label: targetRows.length > 1 ? `删除 (${targetRows.length})` : "删除",
                    icon: "trash",
                    danger: true,
                    onClick: () => void handleDeleteItems(targetRows),
                  },
                  ...moveEntries,
                  ...(otherHangarsForPick.length > 0
                    ? [
                        {
                          label: "从其他机库移入…",
                          icon: "package",
                          onClick: () => setPickSourceSelectOpen(true),
                        },
                      ]
                    : []),
                  { separator: true, label: "" },
                  {
                    label: "复制名称",
                    icon: "copy",
                    onClick: () => void copyToClipboard(targetRows.map((r) => itemDisplayName(r)).join("\n")),
                  },
                  {
                    label: "复制 Type ID",
                    icon: "copy",
                    onClick: () => void copyToClipboard(targetRows.map((r) => String(r.type_id)).join("\n")),
                  },
                  ...(single
                    ? [
                        { separator: true, label: "" },
                        {
                          label: "查看物品详情",
                          icon: "magnifying-glass",
                          onClick: () => {
                            void copyToClipboard(String(row.type_id));
                            setNav("query");
                            pushToast("已复制 Type ID", `请在物品查询页查看 ${itemDisplayName(row)} (${row.type_id})`, "info");
                          },
                        },
                        {
                          label: "加入关注",
                          icon: "star",
                          onClick: () => void handleAddWatchlist(row),
                        },
                        {
                          label: "问 AI 分析此物品",
                          icon: "lightbulb",
                          onClick: () => {
                            const name = itemDisplayName(row);
                            addAiContextPill({
                              id: `item:${row.type_id}`,
                              label: name,
                              type: "item",
                              data: { type_id: row.type_id, quantity: row.quantity, cost_price: row.cost_price },
                            });
                            askAi(
                              `请帮我分析 ${name} (type_id=${row.type_id}) 的当前库存成本（${fmtNum(
                                row.cost_price,
                                2
                              )} ISK，共 ${fmtNum(row.quantity)} 个）、近期市场行情与处理建议（留用、制造还是出售）。`
                            );
                          },
                        },
                      ]
                    : []),
                ];
              }}
            />
          </div>
        </div>
      )}

      {/* Tab 2：蓝图管理 */}
      {activeTab === "blueprints" && (
        <div className="flex-1 min-h-0 flex flex-col gap-2">
          <div className="shrink-0 flex items-center gap-2 flex-wrap">
            <RhineButton variant="primary" onClick={() => setBpImportOpen(true)}>
              粘贴导入蓝图
            </RhineButton>
            <RhineButton onClick={() => void loadBlueprints(hangarId)} disabled={bpsLoading}>
              {bpsLoading ? "计算中..." : "刷新计算"}
            </RhineButton>
            <RhineButton
              variant="danger"
              disabled={hangarId === null || bpSummary.total === 0}
              onClick={() => setClearBpOpen(true)}
            >
              清空当前机库蓝图
            </RhineButton>
            <div className="flex-1" />
            <div className="flex items-center gap-1.5 flex-wrap tabular-nums">
              <RhineBadge tone="neutral">总计 {bpSummary.total}</RhineBadge>
              <RhineBadge tone="primary">BPO {bpSummary.bpo}</RhineBadge>
              <RhineBadge tone="cyan">BPC {bpSummary.bpc}</RhineBadge>
              <RhineBadge tone={bpSummary.unused > 0 ? "yellow" : "green"}>
                未使用 {bpSummary.unused}
              </RhineBadge>
            </div>
          </div>

          {/* 双行价格来源工具条（共享 settings.json.price_settings） */}
          <div className="shrink-0 flex items-center gap-3 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
            <PriceSourceRow
              label="材料"
              hub={priceSettings.mat_hub}
              priceType={priceSettings.mat_price_type}
              mult={priceSettings.mat_mult}
              hubKey="mat_hub"
              typeKey="mat_price_type"
              multKey="mat_mult"
              onChange={(patch) => void handlePriceSettingsChange(patch)}
            />
            <div className="w-[1px] h-6 bg-[var(--border)] hidden sm:block" aria-hidden="true" />
            <PriceSourceRow
              label="成品"
              hub={priceSettings.prod_hub}
              priceType={priceSettings.prod_price_type}
              mult={priceSettings.prod_mult}
              hubKey="prod_hub"
              typeKey="prod_price_type"
              multKey="prod_mult"
              onChange={(patch) => void handlePriceSettingsChange(patch)}
            />
          </div>

          {/* 4 筛选器 + 搜索 + 自动填充 T2/T3 */}
          <div className="shrink-0 flex items-center gap-2 flex-wrap">
            <label className="inline-flex items-center gap-1" style={{ fontSize: "var(--fs-base)" }}>
              <span className="text-[var(--text-primary)] whitespace-nowrap">类型:</span>
              <select
                value={bpTypeFilter}
                onChange={(e) => setBpTypeFilter(e.target.value)}
                className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              >
                {BP_TYPE_FILTERS.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="inline-flex items-center gap-1" style={{ fontSize: "var(--fs-base)" }}>
              <span className="text-[var(--text-primary)] whitespace-nowrap">科技等级:</span>
              <select
                value={bpTechFilter}
                onChange={(e) => setBpTechFilter(e.target.value)}
                className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              >
                {BP_TECH_FILTERS.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="inline-flex items-center gap-1 flex-1 min-w-[160px] max-w-[260px]" style={{ fontSize: "var(--fs-base)" }}>
              <span className="text-[var(--text-primary)] whitespace-nowrap">市场分类:</span>
              <select
                value={bpMarketGroupId ?? ""}
                onChange={(e) => setBpMarketGroupId(e.target.value ? Number(e.target.value) : null)}
                className="h-7 flex-1 min-w-0 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              >
                <option value="">全部</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>

            <label
              className="inline-flex items-center gap-1.5 cursor-pointer select-none px-1.5"
              style={{ fontSize: "var(--fs-base)" }}
            >
              <input
                type="checkbox"
                checked={bpOnlyUnused}
                onChange={(e) => setBpOnlyUnused(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span className="text-[var(--text-primary)] whitespace-nowrap">仅看未使用</span>
            </label>

            <RhineSearchField
              value={bpSearchInput}
              onChange={setBpSearchInput}
              placeholder="输入蓝图/产物名称..."
              className="w-52"
            />

            <RhineButton
              onClick={() => void handleAutoFillCost(filteredBlueprints)}
              title="对当前筛选列表中的 T2/T3 蓝图拷贝按发明期望成本批量填写「蓝图成本」列（多选后右键也可仅填充选中项）"
            >
              批量填充 T2/T3 蓝图成本
            </RhineButton>
          </div>

          <div className="flex-1 min-h-0 flex flex-col">
            <RhineDataTable<BlueprintRow>
              data={filteredBlueprints}
              columns={blueprintColumns}
              persistKey="storage_blueprints_v2"
              getRowId={(r) => String(r.id)}
              emptyText={bpsLoading ? "加载蓝图数据中..." : "暂无蓝图记录"}
              getContextMenu={(row, selected) => {
                const targetRows = selected.length > 0 ? selected : [row];
                const single = targetRows.length === 1;
                return [
                  {
                    label: "研究分析",
                    onClick: () => setResearchTarget(row),
                  },
                  {
                    label: "复制蓝图名称",
                    onClick: () => {
                      const text = targetRows.map((r) => formatBlueprintGameName(bpDisplayName(r))).join("\n");
                      void copyToClipboard(text);
                      pushToast(
                        "已复制蓝图名称",
                        targetRows.length === 1 ? text : `已复制 ${targetRows.length} 个蓝图名称`,
                        "success"
                      );
                    },
                  },
                  {
                    label: "复制 Type ID",
                    onClick: () =>
                      void copyToClipboard(targetRows.map((r) => String(r.blueprint_type_id)).join("\n")),
                  },
                  { separator: true, label: "" },
                  {
                    label: targetRows.length > 1 ? `删除行 (${targetRows.length})` : "删除行",
                    danger: true,
                    onClick: () => void handleDeleteBlueprints(targetRows),
                  },
                  { separator: true, label: "" },
                  {
                    label: "修改蓝图所在机库",
                    onClick: () => openBpEdit(targetRows, "hangar"),
                  },
                  {
                    label: "修改蓝图每流程成本",
                    onClick: () => openBpEdit(targetRows, "cost"),
                  },
                  {
                    label: "自动填写每流程成本(T2/T3发明)",
                    onClick: () => void handleAutoFillCost(targetRows),
                  },
                  { separator: true, label: "" },
                  {
                    label: single ? "加入制造业规划" : `批量加入制造业规划 (${targetRows.length})`,
                    onClick: () =>
                      single
                        ? openBlueprintPlan(row, "manufacturing")
                        : void handleBatchAddToManufacturingPlan(targetRows),
                  },
                  {
                    label: "加入拷贝规划",
                    onClick: () => openBlueprintPlan(row, "copying"),
                  },
                  {
                    label: "加入发明规划",
                    onClick: () => openBlueprintPlan(row, "invention"),
                  },
                  {
                    label: "加入效率研究规划",
                    onClick: () => openBlueprintPlan(row, "research_material"),
                  },
                  { separator: true, label: "" },
                  {
                    label: "修改蓝图等级 (ME/TE)",
                    onClick: () => openBpEdit(targetRows, "levels"),
                  },
                  {
                    label: "修改流程数",
                    onClick: () => openBpEdit(targetRows, "runs"),
                  },
                  {
                    label: "编辑全部蓝图参数…",
                    onClick: () => openBpEdit(targetRows, "full"),
                  },
                ];
              }}
            />
          </div>

          <div
            style={{ fontSize: "var(--fs-sm)" }}
            className="shrink-0 flex items-center justify-between px-1 text-[var(--text-secondary)] tabular-nums"
          >
            <span>
              当前显示 {filteredBlueprints.length} / {bpSummary.total} 张（BPO {bpSummary.bpo} · BPC {bpSummary.bpc} ·
              从未使用 {bpSummary.unused}）
            </span>
            <span>右键蓝图可批量修改参数、移动机库、自动填充成本或加入规划</span>
          </div>
        </div>
      )}

      {/* 底部可折叠 AI 盘点抽屉 */}
      <FAiDrawer
        title={activeTab === "items" ? "AI 盘点" : "蓝图组合"}
        summary={drawerSummary}
        expanded={drawerExpanded}
        busy={activeTab === "items" ? itemsLoading : bpsLoading}
        metrics={drawerMetrics}
        onToggle={() => setDrawerExpanded((v) => !v)}
        onRefresh={() => {
          if (activeTab === "items") void loadItems(hangarId);
          else void loadBlueprints(hangarId);
        }}
        extra={
          <RhineButton
            size="compact"
            variant="primary"
            title="将当前机库/蓝图摘要推入 AI 助手上下文并打开对话抽屉"
            onClick={handlePushDrawerToAi}
          >
            推入 AI 分析
          </RhineButton>
        }
      />

      {/* 物品剪贴板导入审阅弹窗（含增量/全量 missing_row、9 项右键菜单、ImportChangeDialog） */}
      <ImportReviewDialog
        open={importOpen}
        onOpenChange={setImportOpen}
        hangars={hangars}
        defaultHangarId={hangarId ?? hangars[0]?.id ?? null}
        initialMode={importMode}
        onApplied={() => void loadItems(hangarId)}
      />

      {/* 钱包交易记录导入弹窗 */}
      <WalletPurchaseImportDialog
        open={walletImportOpen}
        onOpenChange={setWalletImportOpen}
        hangars={hangars}
        defaultHangarId={hangarId ?? hangars[0]?.id ?? null}
        onApplied={() => void loadItems(hangarId)}
      />

      {/* 批量设置成本价弹窗（market / manual） */}
      <BatchCostPriceDialog
        open={batchCostOpen}
        onOpenChange={setBatchCostOpen}
        items={batchCostItems}
        onUpdated={() => void loadItems(hangarId)}
      />

      {/* 蓝图剪贴板导入审核弹窗 */}
      <BlueprintImportReviewDialog
        open={bpImportOpen}
        hangars={hangars.map((h) => ({ id: h.id, name: getHangarDisplayLabel(h) }))}
        defaultHangarId={hangarId ?? hangars[0]?.id}
        onOpenChange={setBpImportOpen}
        onApplied={(cnt) => {
          pushToast("蓝图导入完成", `已变动 ${cnt} 张蓝图`, "success");
          void loadBlueprints(hangarId);
        }}
        onError={(m) => pushToast("蓝图导入失败", m, "error")}
      />

      {/* 清空当前机库蓝图二次确认 */}
      <RhineDialog
        open={clearBpOpen}
        onOpenChange={setClearBpOpen}
        title="清空当前机库蓝图"
        subtitle={`目标机库：${currentHangarLabel}（共 ${bpSummary.total} 张）`}
        width={420}
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <RhineButton onClick={() => setClearBpOpen(false)} disabled={clearingBps}>
              取消
            </RhineButton>
            <RhineButton
              variant="danger"
              disabled={clearingBps}
              onClick={() => void handleClearHangarBlueprints()}
            >
              {clearingBps ? "清空中..." : "确认清空"}
            </RhineButton>
          </div>
        }
      >
        <p className="text-[12px] text-[var(--text-primary)] leading-relaxed">
          将删除「{currentHangarLabel}」下的全部 <b>{bpSummary.total}</b> 张蓝图（不受当前筛选条件影响），并自动解除相关计划对这些蓝图的绑定。此操作不可撤销。
        </p>
      </RhineDialog>

      {/* 蓝图规划录入弹窗 */}
      <BlueprintPlanDialog
        open={planOpen}
        onOpenChange={setPlanOpen}
        blueprint={planBp}
        initialActivity={planActivity}
        hangars={hangars}
        onCreated={() => void loadBlueprints(hangarId)}
      />

      {/* 选择源机库并跨库移入 */}
      <RhineDialog
        open={pickSourceSelectOpen}
        onOpenChange={setPickSourceSelectOpen}
        title="选择源机库"
        subtitle="选择要从哪个机库挑选物品移入当前机库"
        width={420}
        height={220}
        footer={
          <RhineButton onClick={() => setPickSourceSelectOpen(false)}>取消</RhineButton>
        }
      >
        <div className="flex flex-col gap-1.5">
          {otherHangarsForPick.map((h) => (
            <RhineButton
              key={h.id}
              onClick={() => {
                setPickSourceSelectOpen(false);
                setPickSourceHangar(h);
              }}
              className="justify-start"
            >
              {getHangarDisplayLabel(h)}
            </RhineButton>
          ))}
        </div>
      </RhineDialog>

      <HangarPickDialog
        open={Boolean(pickSourceHangar)}
        onOpenChange={(o) => !o && setPickSourceHangar(null)}
        sourceHangar={pickSourceHangar}
        onConfirm={(picked) => void handlePickConfirm(picked)}
      />

      {/* 查看规划缺失材料弹窗 */}
      <RhineDialog
        open={coverageOpen}
        onOpenChange={setCoverageOpen}
        title="规划缺失材料"
        subtitle={`${currentHangarLabel} · 共 ${shortageItems.length} 项存在缺口`}
        width={680}
        height={460}
        footer={
          <>
            <RhineButton
              disabled={shortageItems.length === 0}
              onClick={() => {
                const text = shortageItems.map((r) => `${itemDisplayName(r)}\t${r.shortage}`).join("\n");
                void copyToClipboard(text);
                pushToast("已复制 Multibuy", `共 ${shortageItems.length} 项缺口材料`, "success");
              }}
            >
              复制 Multibuy
            </RhineButton>
            <RhineButton
              disabled={shortageItems.length === 0}
              onClick={() => {
                const summary = shortageItems
                  .slice(0, 12)
                  .map((r) => `${itemDisplayName(r)} 缺 ${r.shortage}`)
                  .join("，");
                askAi(`当前机库「${currentHangarLabel}」存在以下规划缺口材料：${summary}。请给出采购优先级与自制替代建议。`);
                setCoverageOpen(false);
              }}
            >
              问 AI 补货建议
            </RhineButton>
            <RhineButton variant="primary" onClick={() => setCoverageOpen(false)}>
              关闭
            </RhineButton>
          </>
        }
      >
        <div className="h-full overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
              <tr>
                <th className="px-2.5 py-1.5 text-left font-medium">物品名称</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-24">库存</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-24">规划占用</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-24">缺口</th>
              </tr>
            </thead>
            <tbody>
              {shortageItems.length === 0 ? (
                <tr>
                  <td colSpan={4} className="p-8 text-center text-[var(--text-secondary)]">
                    当前机库所有规划预留材料库存充足
                  </td>
                </tr>
              ) : (
                shortageItems.map((r, idx) => (
                  <tr
                    key={r.id}
                    className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                  >
                    <td className="px-2.5 py-1.5">{itemDisplayName(r)}</td>
                    <td className="px-2.5 py-1.5 text-right tabular-nums">{fmtNum(r.quantity)}</td>
                    <td className="px-2.5 py-1.5 text-right tabular-nums">{fmtNum(r.plan_usage)}</td>
                    <td className="px-2.5 py-1.5 text-right tabular-nums text-[var(--accent-red)] font-medium">
                      缺 {fmtNum(r.shortage)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </RhineDialog>

      {/* 编辑单条库存数量弹窗 */}
      <RhineDialog
        open={Boolean(editQtyRow)}
        onOpenChange={(o) => !o && setEditQtyRow(null)}
        title="编辑数量"
        subtitle={editQtyRow ? itemDisplayName(editQtyRow) : ""}
        width={380}
        height={220}
        footer={
          <>
            <RhineButton onClick={() => setEditQtyRow(null)}>取消</RhineButton>
            <RhineButton variant="primary" onClick={() => void handleSaveQty()}>
              保存
            </RhineButton>
          </>
        }
      >
        <RhineInput
          label="新数量（设为 0 将清空）"
          type="number"
          min={0}
          value={editQtyVal}
          onChange={(e) => setEditQtyVal(Number(e.target.value))}
        />
      </RhineDialog>

      {/* 编辑/批量编辑蓝图参数弹窗 */}
      <RhineDialog
        open={Boolean(editBpMode && editBpTargets.length > 0)}
        onOpenChange={(o) => {
          if (!o) {
            setEditBpMode(null);
            setEditBpTargets([]);
          }
        }}
        title={
          editBpMode === "hangar"
            ? "修改蓝图所在机库"
            : editBpMode === "cost"
            ? "修改蓝图每流程成本"
            : editBpMode === "levels"
            ? "修改蓝图等级 (ME/TE)"
            : editBpMode === "runs"
            ? "修改流程数"
            : "修改蓝图参数"
        }
        subtitle={
          editBpTargets.length === 1
            ? bpDisplayName(editBpTargets[0])
            : `已选择 ${editBpTargets.length} 张蓝图`
        }
        width={440}
        height={editBpMode === "full" ? 360 : 250}
        footer={
          <>
            <RhineButton
              onClick={() => {
                setEditBpMode(null);
                setEditBpTargets([]);
              }}
            >
              取消
            </RhineButton>
            <RhineButton variant="primary" onClick={() => void handleSaveBpEdit()}>
              保存修改
            </RhineButton>
          </>
        }
      >
        <div className="space-y-3" style={{ fontSize: "var(--fs-base)" }}>
          {(editBpMode === "full" || editBpMode === "levels") && (
            <div className="grid grid-cols-2 gap-2">
              <RhineInput
                label="ME (0-10)"
                type="number"
                min={0}
                max={10}
                value={bpMe}
                onChange={(e) => setBpMe(Number(e.target.value))}
              />
              <RhineInput
                label="TE (0-20)"
                type="number"
                min={0}
                max={20}
                value={bpTe}
                onChange={(e) => setBpTe(Number(e.target.value))}
              />
            </div>
          )}

          {(editBpMode === "full" || editBpMode === "runs") && (
            <RhineInput
              label={editBpTargets.length === 1 && editBpTargets[0].is_bpo ? "流程（原图固定为 0/无限）" : "流程数"}
              type="number"
              min={editBpTargets.some((r) => !r.is_bpo) ? 1 : 0}
              disabled={editBpTargets.length === 1 && editBpTargets[0].is_bpo}
              value={bpRuns}
              onChange={(e) => setBpRuns(Number(e.target.value))}
            />
          )}

          {(editBpMode === "full" || editBpMode === "cost") && (
            <RhineInput
              label="每流程蓝图成本 (ISK)"
              type="number"
              min={0}
              value={bpCostRun}
              onChange={(e) => setBpCostRun(Number(e.target.value))}
            />
          )}

          {(editBpMode === "full" || editBpMode === "hangar") && (
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">目标机库</span>
              <select
                value={bpTargetHangar}
                onChange={(e) => setBpTargetHangar(Number(e.target.value))}
                className="h-8 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              >
                {hangars.map((h) => (
                  <option key={h.id} value={h.id}>
                    {getHangarDisplayLabel(h)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      </RhineDialog>

      {/* 蓝图研究分析弹窗 */}
      <RhineDialog
        open={Boolean(researchTarget)}
        onOpenChange={(o) => !o && setResearchTarget(null)}
        title="蓝图研究与经济分析"
        subtitle={researchTarget ? bpDisplayName(researchTarget) : ""}
        width={480}
        height={320}
        footer={
          <>
            <RhineButton
              onClick={() => {
                if (!researchTarget) return;
                const name = bpDisplayName(researchTarget);
                addAiContextPill({
                  id: `bp:${researchTarget.blueprint_type_id}`,
                  label: name,
                  type: "blueprint",
                  data: {
                    blueprint_type_id: researchTarget.blueprint_type_id,
                    is_bpo: researchTarget.is_bpo,
                    me_level: researchTarget.me_level,
                    te_level: researchTarget.te_level,
                    runs: researchTarget.runs,
                    cost_per_run: researchTarget.cost_per_run,
                    profit_per_run: researchTarget.profit_per_run,
                    margin_pct: researchTarget.margin_pct,
                  },
                });
                askAi(
                  `请分析蓝图「${name}」(ID=${researchTarget.blueprint_type_id}, ${
                    researchTarget.is_bpo ? "BPO" : `BPC ${researchTarget.runs}流程`
                  }, ME${researchTarget.me_level}/TE${researchTarget.te_level}) 的制造、拷贝、发明与效率研究性价比。`
                );
                setResearchTarget(null);
              }}
            >
              交由 AI 深度评估
            </RhineButton>
            <RhineButton variant="primary" onClick={() => setResearchTarget(null)}>
              关闭
            </RhineButton>
          </>
        }
      >
        {researchTarget && (
          <div className="grid grid-cols-2 gap-2.5 text-[12px]">
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">产物名称</div>
              <div className="font-semibold text-[var(--text-bright)] mt-0.5">{researchTarget.product_name}</div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">类型 / 科技等级</div>
              <div className="font-semibold mt-0.5">
                {researchTarget.is_bpo ? "蓝图原图 (BPO)" : `蓝图拷贝 (${researchTarget.runs} 流程)`} · {researchTarget.tech_level}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">ME / TE</div>
              <div className="font-semibold tabular-nums mt-0.5">
                ME {researchTarget.me_level} / TE {researchTarget.te_level}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">单流程材料成本</div>
              <div className="font-semibold tabular-nums mt-0.5">
                {researchTarget.material_cost != null ? `${fmtNum(researchTarget.material_cost, 0)} ISK` : "-"}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">每流程利润 / 利润率</div>
              <div
                className={`font-semibold tabular-nums mt-0.5 ${
                  (researchTarget.profit_per_run ?? 0) >= 0
                    ? "text-[var(--accent-green)]"
                    : "text-[var(--accent-red)]"
                }`}
              >
                {researchTarget.profit_per_run != null
                  ? `${fmtNum(researchTarget.profit_per_run, 0)} ISK (${(researchTarget.margin_pct ?? 0).toFixed(1)}%)`
                  : "-"}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">单流程蓝图成本</div>
              <div className="font-semibold tabular-nums mt-0.5">{researchTarget.cost_per_run_text || "—"}</div>
            </div>
          </div>
        )}
      </RhineDialog>
    </div>
  );
};
