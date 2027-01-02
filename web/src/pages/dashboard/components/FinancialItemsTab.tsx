/** 经营总览 Tab 2：单品与产线盈亏榜 + 右侧批次明细抽屉（支持忽略、采纳估算、改成本）。 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useVirtualizer } from "@tanstack/react-virtual";
import { apiGet, apiSend } from "../../../lib/api";
import { HelpPopover } from "../../../components/ui/HelpPopover";
import { RhineBadge, RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";
import type { FinancialItemLotsResp, FinancialItemRow, FinancialItemsResp } from "../types";

function fmtCompact(val: number): string {
  const abs = Math.abs(val);
  if (abs >= 1_000_000_000) return `${(val / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(val / 1_000).toFixed(0)}K`;
  return val.toFixed(0);
}

interface FinancialItemsTabProps {
  owner: string;
  rangeKey: string;
  excludeInternal: boolean;
  refreshToken: number;
  onMutated: () => void;
}

export const FinancialItemsTab: React.FC<FinancialItemsTabProps> = ({
  owner,
  rangeKey,
  excludeInternal,
  refreshToken,
  onMutated,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [mode, setMode] = useState<"all" | "trade" | "industrial" | "unmatched">("all");
  const [onlySold, setOnlySold] = useState(true);
  const [hideMaterials, setHideMaterials] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");
  const [items, setItems] = useState<FinancialItemRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<FinancialItemRow | null>(null);
  const [lotsData, setLotsData] = useState<FinancialItemLotsResp | null>(null);
  const [costDrafts, setCostDrafts] = useState<Record<number, string>>({});
  const [bulkCostDraft, setBulkCostDraft] = useState("");
  const [bulkBusy, setBulkBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const itemsReqRef = useRef(0);
  const lotsReqRef = useRef(0);

  useEffect(() => {
    return () => {
      itemsReqRef.current += 1;
      lotsReqRef.current += 1;
    };
  }, []);

  const fmtUnitCost = (val: number | null | undefined): string => {
    if (val === null || val === undefined || !Number.isFinite(Number(val))) return "";
    return String(Number(Number(val).toFixed(2)));
  };

  const formatSourceKind = (kind: string): string => {
    const key = `dashboard.items.sourceKind.${kind}`;
    const label = t(key);
    return label === key ? kind : label;
  };

  const loadItems = useCallback(async () => {
    const reqId = ++itemsReqRef.current;
    setLoading(true);
    try {
      const qs = new URLSearchParams({
        owner,
        range_key: rangeKey,
        exclude_internal: String(excludeInternal),
        mode,
        q: q.trim(),
        only_sold: String(onlySold),
        hide_materials: String(hideMaterials),
      });
      const res = await apiGet<FinancialItemsResp>(`/api/financial/items?${qs.toString()}`);
      if (reqId !== itemsReqRef.current) return;
      setItems(Array.isArray(res?.items) ? res.items : []);
    } catch (err) {
      if (reqId !== itemsReqRef.current) return;
      pushToast(t("dashboard.items.loadFailed"), String(err), "error");
    } finally {
      if (reqId === itemsReqRef.current) setLoading(false);
    }
  }, [owner, rangeKey, excludeInternal, mode, q, onlySold, hideMaterials, pushToast, t]);

  useEffect(() => {
    void loadItems();
  }, [loadItems, refreshToken]);

  const loadLots = useCallback(
    async (typeId: number) => {
      const reqId = ++lotsReqRef.current;
      try {
        const res = await apiGet<FinancialItemLotsResp>(
          `/api/financial/items/${typeId}/lots?owner=${encodeURIComponent(owner)}`
        );
        if (reqId !== lotsReqRef.current) return;
        setLotsData(res);
      } catch (err) {
        if (reqId !== lotsReqRef.current) return;
        pushToast(t("dashboard.items.loadFailed"), String(err), "error");
      }
    },
    [owner, pushToast, t]
  );

  const selectedTypeId = selected?.type_id ?? null;

  useEffect(() => {
    lotsReqRef.current += 1;
    setLotsData(null);
    setCostDrafts({});
    setBulkCostDraft("");
    if (selectedTypeId !== null) {
      void loadLots(selectedTypeId);
    }
  }, [selectedTypeId, owner, loadLots]);

  const handleSelectRow = (row: FinancialItemRow) => {
    if (selected?.type_id === row.type_id) return;
    lotsReqRef.current += 1;
    setLotsData(null);
    setCostDrafts({});
    setBulkCostDraft("");
    setSelected(row);
  };

  const patchEntry = async (
    kind: "lot" | "transaction",
    id: number,
    payload: { is_ignored?: boolean; manual_unit_cost?: number; adopt_estimated?: boolean; type_id?: number }
  ) => {
    try {
      await apiSend("PATCH", `/api/financial/entries/${kind}/${id}`, payload);
      pushToast(t("dashboard.items.entryUpdated"), "", "success");
      if (selected) void loadLots(selected.type_id);
      void loadItems();
      onMutated();
    } catch (err) {
      pushToast(t("dashboard.items.entryUpdateFailed"), String(err), "error");
    }
  };

  const applyBulkCost = async (useMarketRef: boolean) => {
    const lots = lotsData?.lots ?? [];
    if (!selected || lots.length === 0 || bulkBusy) return;
    const manualVal = Number(bulkCostDraft);
    if (!useMarketRef && (!Number.isFinite(manualVal) || manualVal <= 0)) {
      pushToast(t("dashboard.items.bulkInvalid"), "", "warning");
      return;
    }
    setBulkBusy(true);
    let appliedCount = 0;
    try {
      for (const lot of lots) {
        const payload = useMarketRef
          ? { adopt_estimated: true, type_id: lot.type_id }
          : { manual_unit_cost: manualVal };
        await apiSend("PATCH", `/api/financial/entries/lot/${lot.id}`, payload);
        appliedCount += 1;
      }
      pushToast(t("dashboard.items.bulkApplied", { count: lots.length }), "", "success");
      setBulkCostDraft("");
      void loadLots(selected.type_id);
      void loadItems();
      onMutated();
    } catch (err) {
      pushToast(t("dashboard.items.entryUpdateFailed"), String(err), "error");
      if (appliedCount > 0) {
        void loadLots(selected.type_id);
        void loadItems();
        onMutated();
      }
    } finally {
      setBulkBusy(false);
    }
  };

  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 36,
    overscan: 12,
  });

  return (
    <div className="@container relative flex gap-2 h-full min-h-0">
      <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[var(--radius-panel)] bg-[var(--bg-surface)] overflow-hidden">
        <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 border-b border-[var(--border)] flex-wrap shrink-0">
          <div className="flex items-center gap-1">
            {(["all", "trade", "industrial", "unmatched"] as const).map((m) => (
              <RhineButton
                key={m}
                size="compact"
                variant={mode === m ? "primary" : "ghost"}
                onClick={() => setMode(m)}
              >
                {t(`dashboard.items.filter.${m}`)}
              </RhineButton>
            ))}
            <HelpPopover label={t("dashboard.help.itemsFixTitle")}>
              {t("dashboard.help.itemsFixBody")}
            </HelpPopover>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none whitespace-nowrap">
              <input
                type="checkbox"
                checked={onlySold}
                onChange={(e) => setOnlySold(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>{t("dashboard.items.onlySold")}</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none whitespace-nowrap">
              <input
                type="checkbox"
                checked={hideMaterials}
                onChange={(e) => setHideMaterials(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>{t("dashboard.items.hideMaterials")}</span>
            </label>
            <RhineSearchField
              value={searchInput}
              onChange={setSearchInput}
              onDebouncedChange={setQ}
              onSubmit={(val) => {
                if (val === q) {
                  void loadItems();
                } else {
                  setQ(val);
                }
              }}
              placeholder={t("dashboard.items.searchPlaceholder")}
              className="w-[180px]"
            />
          </div>
        </div>

        <div className="flex-1 min-h-0 overflow-x-auto overflow-y-hidden flex flex-col">
        <div className="grid grid-cols-[minmax(160px,2fr)_0.9fr_1fr_1fr_1fr_0.8fr_0.9fr] min-w-[680px] px-3 py-1 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
          <div>{t("dashboard.items.colItem")}</div>
          <div className="text-right">{t("dashboard.items.colSoldQty")}</div>
          <div className="text-right">{t("dashboard.items.colRevenue")}</div>
          <div className="flex items-center justify-end gap-1">
            <span>{t("dashboard.items.colCogs")}</span>
            <HelpPopover label={t("dashboard.items.cogsHelpTitle")}>
              {t("dashboard.items.cogsHelpBody")}
            </HelpPopover>
          </div>
          <div className="text-right">{t("dashboard.items.colProfit")}</div>
          <div className="text-right">{t("dashboard.items.colRoi")}</div>
          <div className="text-right">{t("dashboard.items.colPool")}</div>
        </div>

        <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto min-w-[680px]">
          {items.length === 0 ? (
            <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">
              {loading ? t("dashboard.items.loading") : t("dashboard.items.empty")}
            </div>
          ) : (
            <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative" }}>
              {virtualizer.getVirtualItems().map((vi) => {
                const row = items[vi.index]!;
                const active = selected?.type_id === row.type_id;
                return (
                  <div
                    key={row.type_id}
                    style={{
                      position: "absolute",
                      top: 0,
                      left: 0,
                      width: "100%",
                      height: `${vi.size}px`,
                      transform: `translateY(${vi.start}px)`,
                    }}
                    onClick={() => handleSelectRow(row)}
                    className={`grid grid-cols-[minmax(160px,2fr)_0.9fr_1fr_1fr_1fr_0.8fr_0.9fr] items-center px-3 text-[12px] border-b border-[var(--border)]/30 cursor-pointer tabular-nums ${
                      active ? "bg-[var(--row-selected-bg)]" : "hover:bg-[var(--row-hover-bg)]"
                    }`}
                  >
                    <div className="flex items-center gap-1 min-w-0 pr-2">
                      <span className="truncate font-medium">{row.name}</span>
                      {row.cost_basis === "bom_estimated" && (
                        <RhineBadge tone="yellow">{t("dashboard.items.badgeBom")}</RhineBadge>
                      )}
                      {row.has_estimated && (
                        <RhineBadge tone="yellow">{t("dashboard.items.badgeEst")}</RhineBadge>
                      )}
                    </div>
                    <div className="text-right">{Math.round(row.sold_qty)}</div>
                    <div className="text-right">{fmtCompact(row.revenue)}</div>
                    <div className="text-right">{fmtCompact(row.cogs)}</div>
                    <div
                      className={`text-right font-semibold ${
                        row.realized_profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                      }`}
                    >
                      {fmtCompact(row.realized_profit)}
                    </div>
                    <div className="text-right">{row.roi_pct.toFixed(1)}%</div>
                    <div className="text-right text-[var(--text-secondary)]">{Math.round(row.on_pool_qty)}</div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
        </div>
      </div>

      {selected && (
        <div className="w-[340px] max-w-full @max-[980px]:absolute @max-[980px]:inset-y-0 @max-[980px]:right-0 @max-[980px]:z-20 @max-[980px]:shadow-2xl shrink-0 flex flex-col border border-[var(--border)] rounded-[var(--radius-panel)] bg-[var(--bg-surface)] overflow-hidden">
          <div className="flex items-center justify-between gap-2 px-2.5 py-2 border-b border-[var(--border)] shrink-0">
            <span className="font-semibold text-[12px] truncate">{selected.name}</span>
            <RhineButton size="compact" variant="ghost" onClick={() => setSelected(null)}>
              ×
            </RhineButton>
          </div>
          <div className="flex-1 min-h-0 overflow-auto p-2 space-y-2 text-[11px]">
            <div className="p-1.5 rounded-[2px] border border-[var(--border)]/60 bg-[var(--bg-dark)]/70 space-y-1">
              <div className="flex justify-between gap-2 tabular-nums">
                <span className="text-[var(--text-secondary)]">{t("dashboard.items.matchedSummary")}</span>
                <span className="font-semibold">
                  {Math.round(selected.matched_qty)} / {Math.round(selected.sold_qty)}
                </span>
              </div>
              {(lotsData?.market_ref_price ?? 0) > 0 && (
                <div className="flex justify-between gap-2 tabular-nums">
                  <span className="text-[var(--text-secondary)]">{t("dashboard.items.marketRef")}</span>
                  <span className="text-[var(--accent-cyan)]">{fmtCompact(lotsData!.market_ref_price)} ISK</span>
                </div>
              )}
              <div className="text-[10px] text-[var(--text-secondary)]">{t("dashboard.help.itemsFixBody")}</div>
            </div>

            {(lotsData?.lots ?? []).length > 1 && (
              <div className="p-1.5 rounded-[2px] border border-[var(--primary)]/35 bg-[var(--primary)]/5 space-y-1">
                <div className="text-[10px] font-semibold text-[var(--text-bright)]">
                  {t("dashboard.items.bulkTitle", { count: lotsData!.lots.length })}
                </div>
                <div className="flex items-center gap-1">
                  <input
                    type="number"
                    placeholder={t("dashboard.items.bulkPlaceholder")}
                    value={bulkCostDraft}
                    onChange={(e) => setBulkCostDraft(e.target.value)}
                    className="flex-1 min-w-0 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] tabular-nums"
                  />
                  <RhineButton
                    size="compact"
                    variant="primary"
                    disabled={bulkBusy}
                    onClick={() => void applyBulkCost(false)}
                  >
                    {t("dashboard.items.bulkApply")}
                  </RhineButton>
                </div>
                {(lotsData?.market_ref_price ?? 0) > 0 && (
                  <RhineButton
                    size="compact"
                    disabled={bulkBusy}
                    onClick={() => void applyBulkCost(true)}
                  >
                    {t("dashboard.items.bulkAdoptEst", { price: fmtCompact(lotsData!.market_ref_price) })}
                  </RhineButton>
                )}
              </div>
            )}

            <div className="font-semibold text-[var(--text-bright)]">{t("dashboard.items.lotsTitle")}</div>
            {(lotsData?.lots ?? []).length === 0 ? (
              <div className="text-[var(--text-secondary)]">{t("dashboard.items.noLots")}</div>
            ) : (
              (lotsData?.lots ?? []).map((lot) => (
                <div
                  key={lot.id}
                  className={`p-1.5 rounded-[2px] border border-[var(--border)]/70 space-y-1 ${
                    lot.is_ignored ? "opacity-50" : ""
                  }`}
                >
                  <div className="flex justify-between gap-1 tabular-nums">
                    <span className="truncate" title={lot.source_kind}>
                      {lot.occurred_at.slice(0, 10)} · {formatSourceKind(lot.source_kind)}
                    </span>
                    <span className="shrink-0">×{Math.round(lot.quantity)}</span>
                  </div>
                  <div className="flex items-center gap-1">
                    <input
                      type="number"
                      step="0.01"
                      value={costDrafts[lot.id] ?? fmtUnitCost(lot.manual_unit_cost ?? lot.unit_cost)}
                      onChange={(e) => setCostDrafts((prev) => ({ ...prev, [lot.id]: e.target.value }))}
                      className="flex-1 min-w-0 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] tabular-nums"
                    />
                    <RhineButton
                      size="compact"
                      onClick={() =>
                        void patchEntry("lot", lot.id, {
                          manual_unit_cost: Number(costDrafts[lot.id] ?? lot.unit_cost) || 0,
                        })
                      }
                    >
                      {t("dashboard.items.saveCost")}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      variant="ghost"
                      onClick={() => void patchEntry("lot", lot.id, { is_ignored: !lot.is_ignored })}
                    >
                      {lot.is_ignored ? t("dashboard.items.restore") : t("dashboard.items.ignore")}
                    </RhineButton>
                  </div>
                  {(lotsData?.market_ref_price ?? 0) > 0 && (
                    <RhineButton
                      size="compact"
                      variant="ghost"
                      onClick={() =>
                        void patchEntry("lot", lot.id, { adopt_estimated: true, type_id: lot.type_id })
                      }
                    >
                      {t("dashboard.items.adoptEst", { price: fmtCompact(lotsData!.market_ref_price) })}
                    </RhineButton>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
