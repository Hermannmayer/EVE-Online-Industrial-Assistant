/** 仓库管理 → 原图 NPC 采购三栏分类树浏览页（市场分类树 + 全量原图列表 + NPC 售卖军团与空间站跳数）。 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, fmtIsk } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type { components } from "../../../lib/api-types.generated";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import {
  RhineBadge,
  RhineButton,
  RhineCard,
  RhineSearchField,
  RhineSelect,
} from "../../../components/ui/RhineControls";
import { buildNpcStationColumns } from "../../../components/commerce/npcStationColumns";

type BpoNpcTreeNode = components["schemas"]["BpoNpcTreeNode"];
type BpoNpcTreeResponse = components["schemas"]["BpoNpcTreeResponse"];
type BpoNpcListItem = components["schemas"]["BpoNpcListItem"];
type BpoNpcStationItem = components["schemas"]["BpoNpcStationItem"];
type BpoNpcSellersResponse = components["schemas"]["BpoNpcSellersResponse"];

const ORIGIN_OPTIONS = [
  { value: "hangar", labelKey: "storage.bpoNpc.originHangar" },
  { value: "10000002", labelKey: "monitor.page.hubJita" },
  { value: "10000043", labelKey: "monitor.page.hubAmarr" },
  { value: "10000032", labelKey: "monitor.page.hubDodixie" },
  { value: "10000030", labelKey: "monitor.page.hubRens" },
  { value: "10000042", labelKey: "monitor.page.hubHek" },
];

const SORT_OPTIONS = [
  { value: "price_asc", labelKey: "storage.bpoNpc.sortPriceAsc" },
  { value: "price_desc", labelKey: "storage.bpoNpc.sortPriceDesc" },
  { value: "name", labelKey: "storage.bpoNpc.sortName" },
  { value: "corp_count", labelKey: "storage.bpoNpc.sortCorpCount" },
];

export interface BpoNpcSellersTabProps {
  hangarId: number | null;
  focusTypeId?: number | null;
  onConsumeFocusTypeId?: () => void;
}

export const BpoNpcSellersTab: React.FC<BpoNpcSellersTabProps> = ({
  hangarId,
  focusTypeId = null,
  onConsumeFocusTypeId,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const setNav = useShellStore((s) => s.setNav);

  const [treeData, setTreeData] = useState<BpoNpcTreeResponse | null>(null);
  const [expandedNodes, setExpandedNodes] = useState<Set<number>>(() => new Set());
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);

  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [sortBy, setSortBy] = useState("price_asc");
  const [originMode, setOriginMode] = useState<string>("hangar");
  const [onlyUnowned, setOnlyUnowned] = useState(false);
  const [highsecOnly, setHighsecOnly] = useState(false);
  const [selectedTypeId, setSelectedTypeId] = useState<number | null>(null);
  const [selectedCorpFilter, setSelectedCorpFilter] = useState<number | null>(null);

  const [data, setData] = useState<BpoNpcSellersResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const reqRef = useRef(0);

  useEffect(() => {
    let cancelled = false;
    void apiGet<BpoNpcTreeResponse>("/api/query/bpo-npc-tree")
      .then((res) => {
        if (!cancelled) setTreeData(res);
      })
      .catch(() => {
        if (!cancelled) setTreeData({ total_bpos: 0, uncategorized_count: 0, nodes: [] });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (focusTypeId && focusTypeId > 0) {
      setSelectedGroupId(null);
      setSearchInput("");
      setSearchQuery("");
      setSelectedCorpFilter(null);
      setSelectedTypeId(focusTypeId);
      onConsumeFocusTypeId?.();
    }
  }, [focusTypeId, onConsumeFocusTypeId]);

  const loadSellers = useCallback(
    async (opts: {
      q: string;
      groupId: number | null;
      typeId: number | null;
      sort: string;
      origin: string;
      hsOnly: boolean;
    }) => {
      const reqId = ++reqRef.current;
      setLoading(true);
      try {
        const params = new URLSearchParams({
          highsec_only: String(opts.hsOnly),
          sort_by: opts.sort,
          limit: "2000",
        });
        if (opts.q.trim()) params.set("q", opts.q.trim());
        if (opts.groupId !== null) params.set("market_group_id", String(opts.groupId));
        if (opts.typeId && opts.typeId > 0) params.set("type_id", String(opts.typeId));
        if (hangarId !== null && hangarId > 0) params.set("hangar_id", String(hangarId));
        if (opts.origin !== "hangar") {
          params.set("region_id", opts.origin);
        }
        const res = await apiGet<BpoNpcSellersResponse>(
          `/api/query/bpo-npc-sellers?${params.toString()}`
        );
        if (reqId !== reqRef.current) return;
        setData(res);
      } catch (err) {
        if (reqId !== reqRef.current) return;
        pushToast(
          t("storage.bpoNpc.title"),
          t("monitor.common.loadFailed", { error: String(err) }),
          "error"
        );
      } finally {
        if (reqId === reqRef.current) setLoading(false);
      }
    },
    [hangarId, pushToast, t]
  );

  useEffect(() => {
    void loadSellers({
      q: searchQuery,
      groupId: selectedGroupId,
      typeId: selectedTypeId,
      sort: sortBy,
      origin: originMode,
      hsOnly: highsecOnly,
    });
  }, [loadSellers, searchQuery, selectedGroupId, selectedTypeId, sortBy, originMode, highsecOnly]);

  const visibleTreeNodes = useMemo<BpoNpcTreeNode[]>(() => {
    const all = treeData?.nodes ?? [];
    const byId = new Map<number, BpoNpcTreeNode>();
    for (const n of all) byId.set(n.market_group_id, n);
    return all.filter((node) => {
      if (node.depth === 0) return true;
      let parentId = node.parent_group_id ?? null;
      while (parentId !== null) {
        if (!expandedNodes.has(parentId)) return false;
        parentId = byId.get(parentId)?.parent_group_id ?? null;
      }
      return true;
    });
  }, [treeData?.nodes, expandedNodes]);

  const toggleExpand = useCallback((mgId: number) => {
    setExpandedNodes((prev) => {
      const next = new Set(prev);
      if (next.has(mgId)) next.delete(mgId);
      else next.add(mgId);
      return next;
    });
  }, []);

  const handleSelectGroup = useCallback((mgId: number | null) => {
    setSelectedGroupId(mgId);
    setSelectedTypeId(null);
    setSelectedCorpFilter(null);
  }, []);

  const handleSearchChange = useCallback((val: string) => {
    setSelectedTypeId(null);
    setSelectedCorpFilter(null);
    setSearchQuery(val);
  }, []);

  const handleSelectBpo = useCallback((row: BpoNpcListItem) => {
    setSelectedTypeId(row.type_id);
    setSelectedCorpFilter(null);
  }, []);

  const handleCopyStation = useCallback(
    (stationName: string) => {
      void copyToClipboard(stationName);
      pushToast(t("monitor.lp.copiedStationTitle"), stationName, "success");
    },
    [pushToast, t]
  );

  const displayItems = useMemo(() => {
    const all = data?.items ?? [];
    if (!onlyUnowned) return all;
    return all.filter((it) => !it.owned_in_hangar);
  }, [data?.items, onlyUnowned]);

  const selected = data?.selected ?? null;

  const displayStations = useMemo<BpoNpcStationItem[]>(() => {
    const all = selected?.stations ?? [];
    if (!selectedCorpFilter) return all;
    return all.filter((s) => s.corp_id === selectedCorpFilter);
  }, [selected?.stations, selectedCorpFilter]);

  const bpoColumns = useMemo<ColumnDef<BpoNpcListItem, unknown>[]>(
    () => [
      {
        id: "name",
        header: t("storage.bpoNpc.colBpoName"),
        accessorKey: "name",
        size: 210,
        meta: { stretch: true },
        cell: (c) => {
          const row = c.row.original;
          const isSelected = selected?.type_id === row.type_id;
          return (
            <div className="flex items-center gap-1.5 min-w-0">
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
              <span className={isSelected ? "truncate text-[var(--primary)] font-semibold" : "truncate"}>
                {row.name}
              </span>
              {row.owned_in_hangar && (
                <RhineBadge tone="green" className="shrink-0 py-0 px-1 text-[10px]">
                  {t("storage.bpoNpc.ownedBadge")}
                </RhineBadge>
              )}
            </div>
          );
        },
      },
      {
        id: "base_price",
        header: t("storage.bpoNpc.colNpcBasePrice"),
        accessorKey: "base_price",
        size: 94,
        meta: { numeric: true, align: "right" },
        cell: (c) => (
          <span className="text-[var(--accent-yellow)] tabular-nums">
            {fmtIsk(Number(c.getValue() || 0))}
          </span>
        ),
      },
      {
        id: "corp_count",
        header: t("storage.bpoNpc.colNpcCorpCount"),
        accessorKey: "corp_count",
        size: 58,
        meta: { numeric: true, align: "right" },
        cell: (c) => <span className="text-[var(--text-secondary)] tabular-nums">{String(c.getValue() ?? 0)}</span>,
      },
    ],
    [selected?.type_id, t]
  );

  const stationColumns = useMemo<ColumnDef<BpoNpcStationItem, unknown>[]>(
    () => buildNpcStationColumns<BpoNpcStationItem>({ showCorpColumn: true, onCopyStation: handleCopyStation, t }),
    [handleCopyStation, t]
  );

  return (
    <div className="flex flex-col gap-2 flex-1 min-h-0 overflow-hidden">
      <div
        className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <RhineSearchField
          value={searchInput}
          onChange={setSearchInput}
          onDebouncedChange={handleSearchChange}
          onSubmit={handleSearchChange}
          placeholder={t("storage.bpoNpc.searchPlaceholder")}
          className="w-60"
        />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("storage.bpoNpc.sortLabel")}</span>
          <RhineSelect
            size="compact"
            value={sortBy}
            onChange={setSortBy}
            options={SORT_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
            className="min-w-[116px]"
          />
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("storage.bpoNpc.originLabel")}</span>
          <RhineSelect
            size="compact"
            value={originMode}
            onChange={setOriginMode}
            options={ORIGIN_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
            className="min-w-[118px]"
          />
        </label>

        <RhineButton
          size="compact"
          variant={onlyUnowned ? "primary" : "default"}
          onClick={() => setOnlyUnowned((v) => !v)}
        >
          {t("storage.bpoNpc.onlyUnowned")}
        </RhineButton>

        <RhineButton
          size="compact"
          variant={highsecOnly ? "primary" : "default"}
          onClick={() => setHighsecOnly((v) => !v)}
        >
          {t("monitor.lp.highsecOnly")}
        </RhineButton>

        {data && (
          <RhineBadge tone="neutral">
            {t("monitor.lp.originHubBadge", { system: data.origin_system_name })}
          </RhineBadge>
        )}

        <span className="text-[var(--text-secondary)] tabular-nums">
          {t("storage.bpoNpc.matchCount", { shown: displayItems.length, total: data?.total ?? 0 })}
        </span>

        <div className="ml-auto flex items-center gap-1.5">
          {loading && <RhineBadge tone="cyan">{t("monitor.common.loading")}</RhineBadge>}
          <RhineButton
            size="compact"
            onClick={() =>
              void loadSellers({
                q: searchQuery,
                groupId: selectedGroupId,
                typeId: selectedTypeId,
                sort: sortBy,
                origin: originMode,
                hsOnly: highsecOnly,
              })
            }
          >
            {t("monitor.common.refresh")}
          </RhineButton>
        </div>
      </div>

      <div className="flex-1 min-h-0 flex gap-2 overflow-hidden">
        {/* 左栏：EVE 蓝图市场分类树 */}
        <RhineCard title={t("storage.bpoNpc.treeTitle")} className="w-[225px] shrink-0 h-full min-h-0">
          <div className="h-full overflow-y-auto py-1 select-none" style={{ fontSize: "var(--fs-sm)" }}>
            <button
              type="button"
              onClick={() => handleSelectGroup(null)}
              className={`w-full flex items-center justify-between gap-1 px-2 py-1 text-left cursor-pointer transition-colors ${
                selectedGroupId === null
                  ? "bg-[var(--primary)]/15 text-[var(--primary)] font-semibold"
                  : "text-[var(--text-primary)] hover:bg-[var(--bg-surface-light)]"
              }`}
            >
              <span className="truncate">{t("storage.bpoNpc.allCategories")}</span>
              <span className="text-[11px] text-[var(--text-secondary)] tabular-nums shrink-0">
                {treeData?.total_bpos ?? 0}
              </span>
            </button>

            {visibleTreeNodes.map((node) => {
              const isSelected = selectedGroupId === node.market_group_id;
              const isExpanded = expandedNodes.has(node.market_group_id);
              return (
                <div
                  key={node.market_group_id}
                  className={`flex items-center gap-0.5 pr-2 py-0.5 transition-colors ${
                    isSelected
                      ? "bg-[var(--primary)]/15 text-[var(--primary)] font-semibold"
                      : "text-[var(--text-primary)] hover:bg-[var(--bg-surface-light)]"
                  }`}
                  style={{ paddingLeft: `${8 + node.depth * 14}px` }}
                >
                  {node.has_children ? (
                    <button
                      type="button"
                      aria-label={isExpanded ? "collapse" : "expand"}
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleExpand(node.market_group_id);
                      }}
                      className="w-4 h-4 inline-flex items-center justify-center text-[10px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer shrink-0"
                    >
                      {isExpanded ? "▾" : "▸"}
                    </button>
                  ) : (
                    <span className="w-4 shrink-0" />
                  )}
                  <button
                    type="button"
                    onClick={() => handleSelectGroup(node.market_group_id)}
                    className="flex-1 min-w-0 flex items-center justify-between gap-1 py-0.5 text-left cursor-pointer"
                  >
                    <span className="truncate" title={node.name}>
                      {node.name}
                    </span>
                    <span className="text-[11px] text-[var(--text-secondary)] tabular-nums shrink-0">
                      {node.count}
                    </span>
                  </button>
                </div>
              );
            })}
          </div>
        </RhineCard>

        {/* 中栏：全量原图列表 */}
        <RhineCard title={t("storage.bpoNpc.listTitle")} className="w-[38%] min-w-[300px] h-full min-h-0">
          <RhineDataTable
            data={displayItems}
            columns={bpoColumns}
            persistKey="storage_bpo_npc_list_table"
            emptyText={loading ? t("monitor.common.loading") : t("storage.bpoNpc.emptyNoMatch")}
            onRowClick={handleSelectBpo}
            onRowDoubleClick={(row) => {
              window.sessionStorage.setItem("eve_pending_query_type_id", String(row.type_id));
              setNav("query");
            }}
            getRowId={(row) => String(row.type_id)}
          />
        </RhineCard>

        {/* 右栏：NPC 军团筛选 + 售卖空间站跳数 */}
        <RhineCard
          title={
            selected
              ? t("storage.bpoNpc.stationsTitle", { name: selected.name })
              : t("storage.bpoNpc.title")
          }
          className="flex-1 min-w-[340px] h-full min-h-0"
          extra={
            selected ? (
              <div className="flex items-center flex-wrap gap-1.5" style={{ fontSize: "var(--fs-sm)" }}>
                <RhineBadge tone="yellow">
                  {t("storage.bpoNpc.npcPriceBadge", { price: fmtIsk(selected.base_price) })}
                </RhineBadge>
                <RhineBadge tone="green">
                  {t("monitor.lp.stationCountBadge", {
                    total: selected.total_stations,
                    highsec: selected.highsec_stations,
                  })}
                </RhineBadge>
              </div>
            ) : undefined
          }
        >
          <div className="flex flex-col gap-1.5 h-full min-h-0">
            {selected && selected.corps.length > 0 && (
              <div
                className="shrink-0 flex items-center flex-wrap gap-1 px-2 py-1 border-b border-[var(--border)] bg-[var(--bg-surface-light)]"
                style={{ fontSize: "var(--fs-xs)" }}
              >
                <span className="text-[var(--text-secondary)] mr-1">
                  {t("storage.bpoNpc.sellerCorpsLabel")}
                </span>
                {selectedCorpFilter !== null && (
                  <button
                    type="button"
                    onClick={() => setSelectedCorpFilter(null)}
                    className="px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
                  >
                    {t("storage.bpoNpc.allCorpsBtn")}
                  </button>
                )}
                {selected.corps.map((corp) => {
                  const active = selectedCorpFilter === corp.corp_id;
                  return (
                    <button
                      key={corp.corp_id}
                      type="button"
                      onClick={() =>
                        setSelectedCorpFilter((prev) => (prev === corp.corp_id ? null : corp.corp_id))
                      }
                      className={`px-1.5 py-0.5 rounded-[2px] border cursor-pointer transition-colors ${
                        active
                          ? "bg-[var(--primary)]/20 border-[var(--primary)] text-[var(--primary)] font-semibold"
                          : "bg-[var(--bg-surface)] border-[var(--border)] text-[var(--text-primary)] hover:border-[var(--primary)]"
                      }`}
                    >
                      {corp.corp_name} ({corp.station_count})
                    </button>
                  );
                })}
              </div>
            )}

            <div className="flex-1 min-h-0">
              <RhineDataTable
                data={displayStations}
                columns={stationColumns}
                persistKey="storage_bpo_npc_stations_table"
                emptyText={
                  loading
                    ? t("monitor.lp.stationsLoading")
                    : selected
                      ? t("monitor.lp.stationsEmpty")
                      : t("storage.bpoNpc.selectPrompt")
                }
                getRowId={(row) => String(row.station_id)}
              />
            </div>
          </div>
        </RhineCard>
      </div>
    </div>
  );
};
