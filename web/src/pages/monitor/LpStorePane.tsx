/**
 * LP 商店兑换率分析面板（1:1 复刻 QML LpStorePane.qml）：
 * 对接 GET /api/pulse/lp 与 GET /api/pulse/lp/{offer_id}/bpc-gaps，包含多维筛选、12 列兑换率表及 BPC 缺口原料拆解面板。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineDataTable, type TableContextItem } from "../../components/table/RhineDataTable";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";

interface LpFaction {
  faction: string;
  offer_count: number;
  best_isk_per_lp: number;
}

interface LpCorp {
  corp_id: number;
  corp_name: string;
  faction: string;
  offer_count: number;
  best_isk_per_lp: number;
}

interface LpRow {
  corp_id: number;
  corp_name: string;
  faction: string;
  offer_id: number;
  type_id: number;
  name: string;
  en_name?: string;
  offer_type: string;
  product_type_id?: number;
  product_name?: string;
  product_qty?: number;
  build_cost?: number;
  install_fee?: number;
  quantity: number;
  lp_cost: number;
  isk_cost: number;
  ak_cost?: number;
  req_cost?: number;
  req_items_cost?: number;
  sell_price: number | null;
  buy_price: number | null;
  net_profit: number;
  daily_isk?: number;
  daily_isk_30d?: number;
  daily_vol_30d?: number;
  isk_per_lp: number;
  instant_isk_per_lp: number;
  order_isk_per_lp: number;
  liquidity_score: number;
  reliable?: boolean;
  icon_url?: string;
  is_favorite_corp?: boolean;
}

interface LpResponse {
  synced: boolean;
  updated_at: string | null;
  sales_tax_pct?: number;
  broker_fee_pct?: number;
  items: LpRow[];
  total: number;
  factions: LpFaction[];
  corps: LpCorp[];
  hint?: string | null;
}

interface BpcMaterialRow {
  type_id: number;
  name: string;
  required_qty: number;
  in_hangar_qty: number;
  missing_qty: number;
  unit_price: number;
  missing_cost: number;
}

interface BpcGapsResponse {
  offer_id: number;
  bpc_type_id: number;
  product_type_id: number;
  product_name: string;
  output_qty: number;
  materials: BpcMaterialRow[];
  total_missing_cost: number;
  multibuy_text: string;
}

interface HangarOption {
  id: number;
  name: string;
}

const FAV_CORPS_STORAGE_KEY = "rhine_lp_fav_corps";

function loadFavCorps(): string[] {
  try {
    const raw = localStorage.getItem(FAV_CORPS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.map((x) => String(x).trim()).filter(Boolean) : [];
  } catch {
    return [];
  }
}

function saveFavCorps(corps: string[]): void {
  try {
    localStorage.setItem(FAV_CORPS_STORAGE_KEY, JSON.stringify(corps));
  } catch {
    // ignore storage errors
  }
}

function stripMultibuyAsterisk(text: string): string {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const m = line.match(/^(.+?)\s+(\d+(?:\.\d+)?)$/);
      if (m) return `${m[1].replace(/\*+$/, "").trim()} ${m[2]}`;
      return line.replace(/\*+$/, "").trim();
    })
    .join("\n");
}

function valueToneClass(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "text-[var(--text-secondary)]";
  if (val > 0) return "text-[var(--accent-green)]";
  if (val < 0) return "text-[var(--accent-red)]";
  return "text-[var(--text-primary)]";
}

function fmtSignedIsk(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n > 0 ? "+" : ""}${fmtIsk(n, 0)}`;
}

const DAILY_ISK_PRESETS = [
  { label: "不限", val: 0 },
  { label: "≥100M", val: 1e8 },
  { label: "≥500M", val: 5e8 },
  { label: "≥1B", val: 1e9 },
] as const;

const OFFER_TYPE_OPTIONS = [
  { key: "all", label: "全部" },
  { key: "item", label: "直接兑换" },
  { key: "bpc", label: "蓝图造船 (BPC)" },
] as const;

const SORT_OPTIONS = [
  { key: "isk_per_lp", label: "挂单 ISK/LP" },
  { key: "instant_isk_per_lp", label: "即时 ISK/LP" },
  { key: "liquidity", label: "综合流动性" },
  { key: "daily_isk", label: "日成交额" },
] as const;

export const LpStorePane: React.FC<{
  regionId: number;
  refreshToken?: number;
  onSelectItem?: (typeId: number, name: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}> = ({ regionId, refreshToken = 0, onSelectItem, onAskAi }) => {
  const pushToast = useShellStore((s) => s.pushToast);

  const [faction, setFaction] = useState<string>("");
  const [corpId, setCorpId] = useState<number>(0);
  const [favOnly, setFavOnly] = useState<boolean>(false);
  const [favoriteCorps, setFavoriteCorps] = useState<string[]>(() => loadFavCorps());
  const [offerType, setOfferType] = useState<"all" | "item" | "bpc">("all");
  const [priceBasis, setPriceBasis] = useState<"sell" | "buy">("sell");
  const [minDailyIsk, setMinDailyIsk] = useState<number>(0);
  const [minLiquidity, setMinLiquidity] = useState<string>("0");
  const [sortBy, setSortBy] = useState<string>("isk_per_lp");
  const [accountingLevel, setAccountingLevel] = useState<number>(5);
  const [brokerLevel, setBrokerLevel] = useState<number>(5);
  const [searchInput, setSearchInput] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [data, setData] = useState<LpResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [selectedOffer, setSelectedOffer] = useState<LpRow | null>(null);
  const [bpcHangarId, setBpcHangarId] = useState<string>("");
  const [bpcRuns, setBpcRuns] = useState<number>(1);
  const [bpcMe, setBpcMe] = useState<number>(0);
  const [bpcGaps, setBpcGaps] = useState<BpcGapsResponse | null>(null);
  const [bpcLoading, setBpcLoading] = useState<boolean>(false);

  useEffect(() => {
    void apiGet<{ hangars?: HangarOption[]; items?: HangarOption[] }>("/api/system/hangars")
      .then((res) => {
        const list = res.hangars ?? res.items ?? [];
        setHangars(list.map((h) => ({ id: Number(h.id), name: String(h.name || `机库 #${h.id}`) })));
      })
      .catch(() => {
        void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
          .then((res) => {
            const list = res.items ?? [];
            setHangars(list.map((h) => ({ id: Number(h.id), name: String(h.name || `机库 #${h.id}`) })));
          })
          .catch(() => {});
      });
  }, []);

  const toggleFavCorp = useCallback(
    (corpName: string) => {
      const clean = corpName.trim();
      if (!clean) return;
      setFavoriteCorps((prev) => {
        const exists = prev.includes(clean);
        const next = exists ? prev.filter((x) => x !== clean) : [...prev, clean];
        saveFavCorps(next);
        pushToast("常用军团", exists ? `已取消收藏「${clean}」` : `已收藏「${clean}」`, "info");
        return next;
      });
    },
    [pushToast]
  );

  const loadLp = useCallback(async () => {
    setLoading(true);
    try {
      const minLiqNum = Math.max(0, Number(minLiquidity) || 0);
      const params = new URLSearchParams({
        region_id: String(regionId || 10000002),
        limit: "200",
        faction,
        corp_id: String(corpId || 0),
        q: searchQuery.trim(),
        price_basis: priceBasis,
        offer_type: offerType,
        min_daily_isk: String(minDailyIsk),
        min_liquidity: String(minLiqNum),
        min_profit: "-1e18",
        sort_by: sortBy,
        fav_only: String(favOnly),
        favorite_corps: favoriteCorps.join(","),
        accounting_level: String(accountingLevel),
        broker_level: String(brokerLevel),
      });
      const res = await apiGet<LpResponse>(`/api/pulse/lp?${params.toString()}`);
      setData(res);
    } catch (err) {
      setData((prev) =>
        prev && prev.items.length > 0
          ? prev
          : {
              synced: false,
              updated_at: null,
              items: [],
              total: 0,
              factions: [],
              corps: [],
              hint: `加载 LP 商店数据失败：${String(err)}`,
            }
      );
    } finally {
      setLoading(false);
    }
  }, [
    regionId,
    faction,
    corpId,
    searchQuery,
    priceBasis,
    offerType,
    minDailyIsk,
    minLiquidity,
    sortBy,
    favOnly,
    favoriteCorps,
    accountingLevel,
    brokerLevel,
  ]);

  useEffect(() => {
    void loadLp();
  }, [loadLp, refreshToken]);

  const loadBpcGaps = useCallback(
    async (offer: LpRow, hangarVal = bpcHangarId, runsVal = bpcRuns, meVal = bpcMe) => {
      setBpcLoading(true);
      try {
        const params = new URLSearchParams({
          region_id: String(regionId || 10000002),
          runs: String(Math.max(1, runsVal)),
          me: String(Math.max(0, Math.min(10, meVal))),
        });
        if (hangarVal.trim()) params.set("hangar_id", hangarVal.trim());
        const res = await apiGet<BpcGapsResponse>(`/api/pulse/lp/${offer.offer_id}/bpc-gaps?${params.toString()}`);
        setBpcGaps({
          ...res,
          multibuy_text: stripMultibuyAsterisk(res.multibuy_text || ""),
        });
      } catch (err) {
        setBpcGaps(null);
        pushToast("BPC 缺口拆解", `加载失败：${String(err)}`, "error");
      } finally {
        setBpcLoading(false);
      }
    },
    [regionId, bpcHangarId, bpcRuns, bpcMe, pushToast]
  );

  const openBpcPanel = useCallback(
    (row: LpRow) => {
      if (selectedOffer?.offer_id === row.offer_id) {
        setSelectedOffer(null);
        setBpcGaps(null);
        return;
      }
      setSelectedOffer(row);
      void loadBpcGaps(row, bpcHangarId, bpcRuns, bpcMe);
    },
    [selectedOffer?.offer_id, loadBpcGaps, bpcHangarId, bpcRuns, bpcMe]
  );

  useEffect(() => {
    if (!selectedOffer) return;
    void loadBpcGaps(selectedOffer, bpcHangarId, bpcRuns, bpcMe);
  }, [bpcHangarId, bpcRuns, bpcMe]);

  const filteredCorps = useMemo(() => {
    const all = data?.corps ?? [];
    if (!faction) return all;
    return all.filter((c) => c.faction === faction);
  }, [data?.corps, faction]);

  const selectedCorpName = useMemo(() => {
    if (!corpId) return "";
    return filteredCorps.find((c) => c.corp_id === corpId)?.corp_name ?? "";
  }, [corpId, filteredCorps]);

  const rows = data?.items ?? [];

  const columns = useMemo<ColumnDef<LpRow, unknown>[]>(
    () => [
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
                toggleFavCorp(row.corp_name);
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
                  if (isBpc) openBpcPanel(row);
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
                  variant={selectedOffer?.offer_id === row.offer_id ? "primary" : "default"}
                  onClick={(e) => {
                    e.stopPropagation();
                    openBpcPanel(row);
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
    ],
    [favoriteCorps, toggleFavCorp, priceBasis, selectedOffer?.offer_id, openBpcPanel, onSelectItem, onAskAi]
  );

  const bpcColumns = useMemo<ColumnDef<BpcMaterialRow, unknown>[]>(
    () => [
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
    ],
    []
  );

  const getContextMenu = useCallback(
    (row: LpRow): TableContextItem<LpRow>[] => {
      const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
      const isFav = favoriteCorps.includes(row.corp_name);
      const items: TableContextItem<LpRow>[] = [
        { label: "查看 K 线", onClick: () => onSelectItem?.(row.type_id, row.name) },
        {
          label: "复制 Multibuy",
          onClick: () => {
            const cleanName = row.name.replace(/\*+$/, "").trim();
            const txt = `${cleanName} ${Math.max(1, row.quantity || 1)}`;
            void copyToClipboard(txt);
            pushToast("已复制 Multibuy", txt, "success");
          },
        },
      ];
      if (isBpc) {
        items.push({ label: "拆料看缺口", onClick: () => openBpcPanel(row) });
      }
      if (row.corp_name) {
        items.push({
          label: isFav ? `取消收藏「${row.corp_name}」` : `★ 收藏军团「${row.corp_name}」`,
          onClick: () => toggleFavCorp(row.corp_name),
        });
      }
      if (onAskAi) {
        items.push({ label: "", separator: true });
        items.push({
          label: "问 AI 分析",
          onClick: () =>
            onAskAi(
              `请分析 LP 兑品「${row.name}」（军团 ${row.corp_name}，${row.lp_cost} LP，ISK/LP ${fmtNum(row.isk_per_lp, 0)}）的兑换建议`,
              [{ id: String(row.type_id), label: row.name, type: "item" }]
            ),
        });
      }
      return items;
    },
    [favoriteCorps, onSelectItem, openBpcPanel, toggleFavCorp, onAskAi, pushToast]
  );

  const cleanMultibuy = useMemo(
    () => stripMultibuyAsterisk(bpcGaps?.multibuy_text || ""),
    [bpcGaps?.multibuy_text]
  );

  return (
    <div className="flex flex-col gap-2 h-full min-h-0 overflow-hidden">
      {/* 顶部引导横幅 */}
      <div
        className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <span className="text-[var(--text-secondary)]">
          对比 LP 消耗、现金 ISK、附加材料/BOM 成本与吉他成交深度；点击 BPC 行可展开缺口原料拆解。
        </span>
        <div className="flex items-center gap-1.5 shrink-0">
          <RhineBadge tone="neutral">
            销售税 {data?.sales_tax_pct != null ? `${data.sales_tax_pct.toFixed(2)}%` : "—"} · 中介费{" "}
            {data?.broker_fee_pct != null ? `${data.broker_fee_pct.toFixed(2)}%` : "—"}
          </RhineBadge>
          <span className="text-[var(--text-secondary)] tabular-nums">
            {rows.length} / {data?.total ?? 0} 条 · {data?.updated_at ? `更新于 ${data.updated_at}` : "未同步"}
          </span>
        </div>
      </div>

      {/* 筛选与参数条 第 1 行 */}
      <div
        className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>势力</span>
          <select
            value={faction}
            onChange={(e) => {
              setFaction(e.target.value);
              setCorpId(0);
            }}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none"
          >
            <option value="">全部势力</option>
            {(data?.factions ?? []).map((f) => (
              <option key={f.faction} value={f.faction}>
                {f.faction} ({f.offer_count})
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>军团</span>
          <select
            value={corpId}
            onChange={(e) => setCorpId(Number(e.target.value) || 0)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none max-w-[200px]"
          >
            <option value={0}>全部军团</option>
            {filteredCorps.map((c) => (
              <option key={c.corp_id} value={c.corp_id}>
                {c.corp_name} ({c.offer_count})
              </option>
            ))}
          </select>
        </label>

        <RhineButton
          size="compact"
          variant={favOnly ? "primary" : "default"}
          onClick={() => setFavOnly((v) => !v)}
        >
          ★ 仅看收藏{favoriteCorps.length > 0 ? ` (${favoriteCorps.length})` : ""}
        </RhineButton>

        {selectedCorpName && (
          <RhineButton
            size="compact"
            variant={favoriteCorps.includes(selectedCorpName) ? "primary" : "default"}
            onClick={() => toggleFavCorp(selectedCorpName)}
          >
            {favoriteCorps.includes(selectedCorpName) ? "★ 已收藏" : "☆ 收藏军团"}
          </RhineButton>
        )}

        <span className="h-4 w-[1px] bg-[var(--border)]" />

        <div className="flex items-center gap-1">
          {OFFER_TYPE_OPTIONS.map((opt) => (
            <RhineButton
              key={opt.key}
              size="compact"
              variant={offerType === opt.key ? "primary" : "default"}
              onClick={() => setOfferType(opt.key)}
            >
              {opt.label}
            </RhineButton>
          ))}
        </div>

        <span className="h-4 w-[1px] bg-[var(--border)]" />

        <div className="flex items-center gap-1">
          <RhineButton
            size="compact"
            variant={priceBasis === "sell" ? "primary" : "default"}
            onClick={() => setPriceBasis("sell")}
          >
            按吉他卖价
          </RhineButton>
          <RhineButton
            size="compact"
            variant={priceBasis === "buy" ? "primary" : "default"}
            onClick={() => setPriceBasis("buy")}
          >
            按吉他买价
          </RhineButton>
        </div>
      </div>

      {/* 筛选与参数条 第 2 行 */}
      <div
        className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <RhineSearchField
          value={searchInput}
          onChange={setSearchInput}
          onDebouncedChange={setSearchQuery}
          onSubmit={setSearchQuery}
          placeholder="搜物品或军团…"
          className="w-48"
        />

        <div className="flex items-center gap-1">
          <span className="text-[var(--text-secondary)]">日成交：</span>
          {DAILY_ISK_PRESETS.map((opt) => (
            <RhineButton
              key={opt.val}
              size="compact"
              variant={minDailyIsk === opt.val ? "primary" : "default"}
              onClick={() => setMinDailyIsk(opt.val)}
            >
              {opt.label}
            </RhineButton>
          ))}
        </div>

        <RhineInput
          label="最低流动性"
          type="number"
          min={0}
          value={minLiquidity}
          onChange={(e) => setMinLiquidity(e.target.value)}
          className="w-16 py-0.5 tabular-nums"
        />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>排序</span>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none"
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.key} value={opt.key}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>会计</span>
          <select
            value={accountingLevel}
            onChange={(e) => setAccountingLevel(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] outline-none"
          >
            {[0, 1, 2, 3, 4, 5].map((lv) => (
              <option key={lv} value={lv}>
                Lv{lv}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>中介</span>
          <select
            value={brokerLevel}
            onChange={(e) => setBrokerLevel(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] outline-none"
          >
            {[0, 1, 2, 3, 4, 5].map((lv) => (
              <option key={lv} value={lv}>
                Lv{lv}
              </option>
            ))}
          </select>
        </label>

        <div className="ml-auto flex items-center gap-1.5">
          {loading && <RhineBadge tone="cyan">加载中...</RhineBadge>}
          <RhineButton size="compact" onClick={() => void loadLp()}>
            刷新
          </RhineButton>
        </div>
      </div>

      {/* 12 列 LP 兑换率表格 */}
      <RhineCard title="LP 兑换排行（12 列核心指标）" className="flex-1 min-h-[200px]">
        <RhineDataTable
          data={rows}
          columns={columns}
          persistKey="pulse_lp_store_table"
          initialSorting={[{ id: "isk_per_lp", desc: true }]}
          emptyText={data?.hint || (data?.synced ? "无匹配的 LP 兑换项。" : "暂无 LP 商店数据，请先通过「数据同步」更新。")}
          getRowId={(row) => `${row.offer_id}-${row.corp_id}-${row.type_id}`}
          onRowClick={(row) => {
            if (String(row.offer_type || "").toLowerCase() === "bpc") {
              openBpcPanel(row);
            }
          }}
          onRowDoubleClick={(row) => onSelectItem?.(row.type_id, row.name)}
          getContextMenu={getContextMenu}
        />
      </RhineCard>

      {/* 可展开 BPC 缺口原料拆解面板 */}
      {selectedOffer && (
        <RhineCard
          title={`BPC 缺口原料拆解 · ${bpcGaps?.product_name || selectedOffer.name}`}
          className="shrink-0 h-[250px]"
          extra={
            <div className="flex items-center flex-wrap gap-2" style={{ fontSize: "var(--fs-sm)" }}>
              <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                <span>机库</span>
                <select
                  value={bpcHangarId}
                  onChange={(e) => setBpcHangarId(e.target.value)}
                  className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none max-w-[140px]"
                >
                  <option value="">全部机库</option>
                  {hangars.map((h) => (
                    <option key={h.id} value={String(h.id)}>
                      {h.name}
                    </option>
                  ))}
                </select>
              </label>

              <RhineInput
                label="轮数"
                type="number"
                min={1}
                max={1000}
                value={bpcRuns}
                onChange={(e) => setBpcRuns(Math.max(1, Math.min(1000, parseInt(e.target.value, 10) || 1)))}
                className="w-16 py-0.5 tabular-nums"
              />

              <RhineInput
                label="ME"
                type="number"
                min={0}
                max={10}
                value={bpcMe}
                onChange={(e) => setBpcMe(Math.max(0, Math.min(10, parseInt(e.target.value, 10) || 0)))}
                className="w-14 py-0.5 tabular-nums"
              />

              <span className="text-[var(--accent-orange)] font-semibold tabular-nums">
                缺口估值：{fmtIsk(bpcGaps?.total_missing_cost ?? 0)} ISK
              </span>

              {bpcGaps && bpcGaps.output_qty > 0 && (
                <RhineBadge tone="neutral">产出 ×{fmtNum(bpcGaps.output_qty)}</RhineBadge>
              )}

              <RhineButton
                size="compact"
                variant="primary"
                disabled={!cleanMultibuy || bpcLoading}
                onClick={() => {
                  if (!cleanMultibuy) return;
                  void copyToClipboard(cleanMultibuy);
                  pushToast("已复制缺口 Multibuy", `共 ${cleanMultibuy.split("\n").length} 项（无尾部 *）`, "success");
                }}
              >
                复制缺口 Multibuy
              </RhineButton>

              <RhineButton
                size="compact"
                onClick={() => {
                  setSelectedOffer(null);
                  setBpcGaps(null);
                }}
              >
                收起
              </RhineButton>
            </div>
          }
        >
          <RhineDataTable
            data={bpcGaps?.materials ?? []}
            columns={bpcColumns}
            persistKey="pulse_lp_bpc_gaps_table"
            initialSorting={[{ id: "missing_cost", desc: true }]}
            emptyText={bpcLoading ? "正在计算蓝图 BOM 缺口..." : "暂无蓝图 BOM 拆料数据。"}
            getRowId={(row) => String(row.type_id)}
          />
        </RhineCard>
      )}
    </div>
  );
};
