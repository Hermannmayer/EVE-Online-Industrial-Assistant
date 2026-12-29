/**
 * 宏观经济板块矩阵子面板（1:1 复刻 QML MacroMatrixPane.qml）：
 * 对接 GET /api/pulse/macro，展示 6 大 EVE 经济板块 8 列可排序收益矩阵与代表/全部成分物品明细表。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineDataTable, type TableContextItem } from "../../components/table/RhineDataTable";
import { RhineBadge, RhineButton, RhineCard } from "../../components/ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";

import { MacroSectorTable } from "./MacroSectorTable";
import {
  type MacroBenchmarkItem,
  type MacroResponse,
  type MacroSectorRow,
  type SectorSortKey,
  chgToneClass,
  cleanItemName,
  fmtPct,
  itemTypeId,
} from "./macroMatrixUtils";

export type { MacroBenchmarkItem, MacroSectorRow };

export const MacroMatrixPane: React.FC<{
  regionId: number;
  refreshToken?: number;
  onSelectItem?: (typeId: number, name: string) => void;
  onJumpToChain?: (chainKey: string) => void;
}> = ({ regionId, refreshToken = 0, onSelectItem, onJumpToChain }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  const [includeComponents, setIncludeComponents] = useState(false);
  const [sortBy, setSortBy] = useState<SectorSortKey>("chg_7d");
  const [sortDesc, setSortDesc] = useState(true);
  const [loading, setLoading] = useState(false);
  const [updatedDate, setUpdatedDate] = useState<string | null>(null);
  const [sectors, setSectors] = useState<MacroSectorRow[]>([]);
  const sectorScrollRef = useRef<HTMLDivElement>(null);
  const sectorVirtualizer = useVirtualizer({
    count: sectors.length,
    getScrollElement: () => sectorScrollRef.current,
    estimateSize: () => 30,
    overscan: 8,
    initialRect: { width: 1000, height: 320 },
  });
  const virtualSectors = sectorVirtualizer.getVirtualItems();
  const sectorFallback = sectors.length > 0 && virtualSectors.length === 0;
  const sectorIndices = sectorFallback
    ? sectors.slice(0, 50).map((_, idx) => idx)
    : virtualSectors.map((vRow) => vRow.index);
  const sectorPadTop = !sectorFallback && virtualSectors.length > 0 ? virtualSectors[0]!.start : 0;
  const sectorPadBottom =
    !sectorFallback && virtualSectors.length > 0
      ? Math.max(0, sectorVirtualizer.getTotalSize() - virtualSectors[virtualSectors.length - 1]!.end)
      : 0;
  const [selectedSectorKey, setSelectedSectorKey] = useState<string>("");
  const [watchedIds, setWatchedIds] = useState<Set<number>>(new Set());
  const [merSummary, setMerSummary] = useState<{
    cards: Array<{ key?: string; label?: string; value?: number | null; chg_7d?: number | null; chg_30d?: number | null }>;
    advancers?: number | null;
    decliners?: number | null;
    verdictTitle?: string;
    verdictText?: string;
  } | null>(null);

  const loadWatchlist = useCallback(async () => {
    try {
      const res = await apiGet<{ items?: Array<{ type_id?: number }> }>("/api/pulse/watchlist");
      const ids = new Set<number>();
      for (const it of res.items ?? []) {
        const tid = Number(it.type_id ?? 0);
        if (tid > 0) ids.add(tid);
      }
      setWatchedIds(ids);
    } catch {
      // ignore watchlist fetch error
    }
  }, []);

  const macroReqRef = useRef(0);

  const loadMacro = useCallback(async () => {
    const reqId = ++macroReqRef.current;
    setLoading(true);
    try {
      const qs = new URLSearchParams({
        region_id: String(regionId || 10000002),
        include_components: String(includeComponents),
        sort_by: sortBy,
        sort_desc: String(sortDesc),
      });
      const res = await apiGet<MacroResponse>(`/api/pulse/macro?${qs.toString()}`);
      if (reqId !== macroReqRef.current) return;
      setSectors(res.sectors ?? []);
      setUpdatedDate(res.updated_date ?? null);
      setSelectedSectorKey((prev) => {
        if (prev && (res.sectors ?? []).some((s) => s.key === prev)) return prev;
        return res.sectors?.[0]?.key ?? "";
      });
    } catch (err) {
      if (reqId !== macroReqRef.current) return;
      pushToast(t("monitor.page.tabMacro"), t("monitor.common.loadFailed", { error: String(err) }), "error");
    } finally {
      if (reqId === macroReqRef.current) setLoading(false);
    }
  }, [regionId, includeComponents, sortBy, sortDesc, pushToast, t]);

  useEffect(() => {
    void loadMacro();
  }, [loadMacro, refreshToken]);

  useEffect(() => {
    void loadWatchlist();
  }, [loadWatchlist, refreshToken]);

  useEffect(() => {
    let cancelled = false;
    void apiGet<{
      cards?: Array<{ key?: string; label?: string; value?: number | null; chg_7d?: number | null; chg_30d?: number | null }>;
      breadth?: { advancers?: number | null; decliners?: number | null };
      diagnosis?: Array<{ title?: string; text?: string }>;
    }>(`/api/pulse/mer?region_id=${regionId || 10000002}&days=90`)
      .then((res) => {
        if (cancelled) return;
        const diagnosis = Array.isArray(res.diagnosis) && res.diagnosis[0] ? res.diagnosis[0] : null;
        setMerSummary({
          cards: Array.isArray(res.cards) ? res.cards : [],
          advancers: res.breadth?.advancers ?? null,
          decliners: res.breadth?.decliners ?? null,
          verdictTitle: diagnosis?.title ?? "",
          verdictText: diagnosis?.text ?? "",
        });
      })
      .catch(() => {
        if (!cancelled) setMerSummary(null);
      });
    return () => {
      cancelled = true;
    };
  }, [regionId, refreshToken]);

  const toggleSort = (key: SectorSortKey) => {
    if (sortBy === key) {
      setSortDesc((d) => !d);
    } else {
      setSortBy(key);
      setSortDesc(key !== "name");
    }
  };

  const sortArrow = (key: SectorSortKey) => (sortBy === key ? (sortDesc ? " ▼" : " ▲") : "");

  const activeSector = useMemo(() => {
    if (!sectors.length) return null;
    return sectors.find((s) => s.key === selectedSectorKey) ?? sectors[0];
  }, [sectors, selectedSectorKey]);

  const displayedItems = useMemo<MacroBenchmarkItem[]>(() => {
    if (!activeSector) return [];
    if (includeComponents && activeSector.all_items && activeSector.all_items.length > 0) {
      return activeSector.all_items;
    }
    return activeSector.benchmarks ?? [];
  }, [activeSector, includeComponents]);

  const totalTurnover = useMemo(
    () => sectors.reduce((acc, s) => acc + Number(s.daily_isk_30d || 0), 0),
    [sectors]
  );

  const toggleWatch = useCallback(
    async (tid: number, name: string) => {
      if (tid <= 0) return;
      const exists = watchedIds.has(tid);
      try {
        if (exists) {
          await apiSend("DELETE", `/api/pulse/watchlist/${tid}`);
          setWatchedIds((prev) => {
            const next = new Set(prev);
            next.delete(tid);
            return next;
          });
          pushToast(t("monitor.common.watchlist"), t("monitor.common.unfollowed", { name }), "info");
        } else {
          await apiSend("POST", "/api/pulse/watchlist", {
            type_id: tid,
            region_id: regionId || 10000002,
          });
          setWatchedIds((prev) => new Set(prev).add(tid));
          pushToast(t("monitor.common.watchlist"), t("monitor.common.followed", { name }), "success");
        }
      } catch (err) {
        pushToast(t("monitor.common.watchlist"), t("monitor.common.actionFailed", { error: String(err) }), "error");
      }
    },
    [watchedIds, regionId, pushToast, t]
  );

  const copyMultibuy = useCallback(
    (name: string) => {
      const clean = cleanItemName(name);
      if (!clean) return;
      void copyToClipboard(clean);
      pushToast(t("monitor.common.copiedMultibuy"), clean, "success");
    },
    [pushToast, t]
  );

  const addToPlan = useCallback(
    async (tid: number, name: string) => {
      if (tid <= 0) return;
      try {
        await apiSend("POST", "/api/industry/plans", {
          product_type_id: tid,
          product_name: name,
          runs: 1,
          parallels: 1,
        });
        pushToast(t("monitor.common.addedToIndustryList"), name, "success");
      } catch (err) {
        pushToast(t("monitor.common.addToIndustryListFailed"), String(err), "error");
      }
    },
    [pushToast, t]
  );

  const askAiForItem = useCallback(
    (row: MacroBenchmarkItem) => {
      const tid = itemTypeId(row);
      const nm = String(row.name || tid);
      if (tid > 0) {
        addAiContextPill({ id: `item:${tid}`, label: nm, type: "item" });
      }
      askAi(
        t("monitor.macro.aiPrompt", {
          name: nm,
          typeId: tid,
          price: fmtIsk(row.price, 2),
          chg1d: fmtPct(row.chg_1d),
          chg7d: fmtPct(row.chg_7d),
          chg30d: fmtPct(row.chg_30d),
        })
      );
    },
    [addAiContextPill, askAi, t]
  );

  const itemColumns = useMemo<ColumnDef<MacroBenchmarkItem, unknown>[]>(
    () => [
      {
        header: t("monitor.macro.colItemName"),
        accessorKey: "name",
        size: 240,
        meta: { stretch: true },
        cell: (c) => {
          const row = c.row.original;
          const tid = itemTypeId(row);
          const nm = String(row.name || tid);
          return (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                if (tid > 0) onSelectItem?.(tid, nm);
              }}
              className="text-left truncate text-[var(--text-bright)] hover:text-[var(--primary)] cursor-pointer max-w-full"
              title={nm}
            >
              {nm}
            </button>
          );
        },
      },
      {
        header: t("monitor.common.priceNow"),
        accessorKey: "price",
        size: 110,
        meta: { numeric: true, align: "right" },
        cell: (c) => fmtIsk(c.getValue() as number | null, 2),
      },
      {
        header: t("monitor.macro.colChg1dPct"),
        accessorKey: "chg_1d",
        size: 86,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null;
          return <span className={chgToneClass(v)}>{fmtPct(v)}</span>;
        },
      },
      {
        header: t("monitor.common.chg7dPct"),
        accessorKey: "chg_7d",
        size: 86,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null;
          return <span className={`font-semibold ${chgToneClass(v)}`}>{fmtPct(v)}</span>;
        },
      },
      {
        header: t("monitor.macro.colChg30dPct"),
        accessorKey: "chg_30d",
        size: 86,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null;
          return <span className={chgToneClass(v)}>{fmtPct(v)}</span>;
        },
      },
      {
        header: t("monitor.macro.colAvgDailyValue"),
        accessorKey: "daily_isk",
        size: 115,
        meta: { numeric: true, align: "right" },
        cell: (c) => <span className="text-[var(--text-secondary)]">{fmtIsk(c.getValue() as number | null, 1)}</span>,
      },
      {
        header: t("monitor.common.weight"),
        accessorKey: "weight_pct",
        size: 76,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null;
          return v !== null && v !== undefined && Number.isFinite(v) ? `${v.toFixed(1)}%` : "—";
        },
      },
      {
        id: "actions",
        header: t("monitor.common.actions"),
        size: 230,
        enableSorting: false,
        meta: { align: "right" },
        cell: (c) => {
          const row = c.row.original;
          const tid = itemTypeId(row);
          const nm = String(row.name || tid);
          const watched = tid > 0 && watchedIds.has(tid);
          return (
            <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
              <RhineButton
                size="compact"
                onClick={() => {
                  if (tid > 0) onSelectItem?.(tid, nm);
                }}
              >
                {t("monitor.common.kline")}
              </RhineButton>
              <RhineButton
                size="compact"
                variant={watched ? "primary" : "default"}
                onClick={() => void toggleWatch(tid, nm)}
              >
                {watched ? "✓" : t("monitor.common.follow")}
              </RhineButton>
              <RhineButton size="compact" onClick={() => void addToPlan(tid, nm)}>
                {t("monitor.macro.addPlan")}
              </RhineButton>
              <RhineButton size="compact" onClick={() => copyMultibuy(nm)}>
                Multibuy
              </RhineButton>
            </div>
          );
        },
      },
    ],
    [watchedIds, onSelectItem, toggleWatch, addToPlan, copyMultibuy, t]
  );

  const getItemContextMenu = useCallback(
    (row: MacroBenchmarkItem): TableContextItem<MacroBenchmarkItem>[] => {
      const tid = itemTypeId(row);
      const nm = String(row.name || tid);
      const watched = tid > 0 && watchedIds.has(tid);
      return [
        {
          label: t("monitor.common.viewKlineDetail"),
          disabled: tid <= 0,
          onClick: () => onSelectItem?.(tid, nm),
        },
        {
          label: watched ? t("monitor.macro.unwatch") : t("monitor.macro.watch"),
          disabled: tid <= 0,
          onClick: () => void toggleWatch(tid, nm),
        },
        {
          label: t("monitor.common.addToIndustryList"),
          disabled: tid <= 0,
          onClick: () => void addToPlan(tid, nm),
        },
        {
          label: t("monitor.common.askAi"),
          onClick: () => askAiForItem(row),
        },
        {
          label: t("monitor.common.copyMultibuy"),
          onClick: () => copyMultibuy(nm),
        },
      ];
    },
    [watchedIds, onSelectItem, toggleWatch, addToPlan, askAiForItem, copyMultibuy, t]
  );

  const verdict = merSummary
    ? `${merSummary.verdictTitle ?? ""}${
        merSummary.verdictTitle ? t("monitor.macro.diagnosisSeparator") : ""
      }${merSummary.verdictText ?? ""}`
    : "";

  return (
    <div className="flex flex-col gap-2.5 h-full min-h-0 overflow-hidden">
      {/* 4 张大白话风向卡（合并自原经典 MER 指数） */}
      {merSummary && merSummary.cards.length > 0 && (
        <div className="shrink-0 grid grid-cols-2 lg:grid-cols-4 gap-2">
          {([
            ["mpi", "monitor.macro.cardMpiLabel", "monitor.macro.cardMpiDesc"],
            ["sppi", "monitor.macro.cardSppiLabel", "monitor.macro.cardSppiDesc"],
            ["plex", "monitor.macro.cardPlexLabel", "monitor.macro.cardPlexDesc"],
          ] as const).map(([key, labelKey, descKey]) => {
            const c = merSummary.cards.find((x) => String(x.key || "").toLowerCase() === key);
            const chg7 = c?.chg_7d;
            const chg30 = c?.chg_30d;
            const label = t(labelKey);
            const desc = t(descKey);
            return (
              <div
                key={key}
                className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
                title={desc}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[11px] font-semibold text-[var(--text-bright)]">{label}</span>
                  <span className="text-[10px] text-[var(--text-secondary)]">{t("monitor.common.chg7d")}</span>
                </div>
                <div className="mt-1 flex items-baseline gap-2 font-mono">
                  <span
                    className={`text-[15px] font-semibold ${
                      chg7 == null ? "text-[var(--text-secondary)]" : chg7 >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                    }`}
                  >
                    {chg7 == null ? "—" : `${chg7 >= 0 ? "+" : ""}${chg7.toFixed(1)}%`}
                  </span>
                  {chg30 != null && (
                    <span className="text-[10px] text-[var(--text-secondary)]">
                      {t("monitor.common.chg30d")} {chg30 >= 0 ? "+" : ""}{chg30.toFixed(1)}%
                    </span>
                  )}
                </div>
                <div className="text-[10px] text-[var(--text-secondary)] mt-0.5 truncate">{desc}</div>
              </div>
            );
          })}
          <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
            <div className="text-[11px] font-semibold text-[var(--text-bright)]">{t("monitor.macro.marketBreadth")}</div>
            <div className="mt-1 flex items-baseline gap-2 font-mono text-[15px] font-semibold">
              <span className="text-[var(--accent-green)]">{merSummary.advancers ?? "—"}</span>
              <span className="text-[var(--text-secondary)] text-[11px]">/</span>
              <span className="text-[var(--accent-red)]">{merSummary.decliners ?? "—"}</span>
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] mt-0.5 truncate" title={verdict}>
              {verdict || t("monitor.macro.breadthHint")}
            </div>
          </div>
        </div>
      )}

      {/* 顶部引导与统计栏 */}
      <div
        className="shrink-0 flex items-center justify-between flex-wrap gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-[var(--text-secondary)]">
            {t("monitor.macro.overviewGuide")}
          </span>
          {updatedDate && <RhineBadge tone="neutral">{t("monitor.macro.snapshot", { date: updatedDate })}</RhineBadge>}
          <RhineBadge tone="cyan">{t("monitor.macro.sectorCount", { count: sectors.length })}</RhineBadge>
          {totalTurnover > 0 && (
            <RhineBadge tone="primary">{t("monitor.macro.totalTurnover", { value: fmtIsk(totalTurnover, 1) })}</RhineBadge>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <label className="inline-flex items-center gap-1.5 cursor-pointer select-none text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={includeComponents}
              onChange={(e) => setIncludeComponents(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{t("monitor.macro.showAllComponents")}</span>
          </label>
          <RhineButton size="compact" disabled={loading} onClick={() => void loadMacro()}>
            {loading ? t("monitor.common.loading") : t("monitor.common.refresh")}
          </RhineButton>
        </div>
      </div>

      <MacroSectorTable
        sectors={sectors}
        activeSectorKey={activeSector?.key ?? null}
        sortBy={sortBy}
        sortArrow={sortArrow}
        onToggleSort={toggleSort}
        onSelectSector={setSelectedSectorKey}
        sectorScrollRef={sectorScrollRef}
        sectorIndices={sectorIndices}
        sectorPadTop={sectorPadTop}
        sectorPadBottom={sectorPadBottom}
      />

      {/* 下半部：选中板块代表物品 / 全部成分展开 */}
      <RhineCard
        title={
          activeSector
            ? t("monitor.macro.sectorBenchmarksTitle", { name: activeSector.name })
            : t("monitor.macro.sectorBenchmarks")
        }
        extra={
          <div className="flex items-center gap-1.5">
            <RhineButton
              size="compact"
              variant={!includeComponents ? "primary" : "default"}
              onClick={() => setIncludeComponents(false)}
            >
              {t("monitor.macro.coreBenchmarkBasket", { count: activeSector?.benchmarks?.length ?? 0 })}
            </RhineButton>
            <RhineButton
              size="compact"
              variant={includeComponents ? "primary" : "default"}
              onClick={() => setIncludeComponents(true)}
            >
              {t("monitor.macro.allComponentsExpanded", { count: activeSector?.all_items?.length ?? 0 })}
            </RhineButton>
            {activeSector && (
              <>
                {onJumpToChain && (
                  <RhineButton size="compact" onClick={() => onJumpToChain(activeSector.key)}>
                    {t("monitor.macro.viewChain")}
                  </RhineButton>
                )}
                <span className="text-[var(--text-secondary)] ml-1" style={{ fontSize: "var(--fs-xs)" }}>
                  {t("monitor.macro.sectorTotal", { count: activeSector.item_count })}
                </span>
              </>
            )}
          </div>
        }
        className="flex-1 min-h-[240px]"
      >
        <RhineDataTable
          data={displayedItems}
          columns={itemColumns}
          persistKey="pulse.macro.benchmarks"
          showSearchBar
          searchPlaceholder={t("monitor.macro.searchPlaceholder")}
          initialSorting={[{ id: "daily_isk", desc: true }]}
          getRowId={(r, i) => String(itemTypeId(r) || i)}
          emptyText={t("monitor.macro.emptySector")}
          onRowDoubleClick={(row) => {
            const tid = itemTypeId(row);
            if (tid > 0) onSelectItem?.(tid, String(row.name || tid));
          }}
          getContextMenu={getItemContextMenu}
        />
      </RhineCard>
    </div>
  );
};
