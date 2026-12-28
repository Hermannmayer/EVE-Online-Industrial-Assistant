/** 母项递归拆解预览与落库弹窗。 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../../lib/api";
import { RhineButton, RhineSearchField } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import { fmtDurShort } from "./shared";
import type { SimplePlanRow } from "./shared";
import type { DecomposeApplyResp, DecomposePreviewItem, DecomposePreviewResp } from "./decomposeTypes";
import { useDecomposeItems } from "./useDecomposeItems";
export const DecomposeDialog: React.FC<{
  open: boolean;
  plan?: SimplePlanRow | null;
  plans?: SimplePlanRow[];
  onOpenChange: (o: boolean) => void;
  onApplied: (summary: string) => void;
  onError: (msg: string) => void;
}> = ({ open, plan, plans, onOpenChange, onApplied, onError }) => {
  const { t } = useTranslation();
  const effectivePlans = useMemo(() => {
    if (plans && plans.length > 0) return plans;
    return plan ? [plan] : [];
  }, [plans, plan]);
  const isBatch = effectivePlans.length > 1;
  const primaryPlan = effectivePlans[0] ?? null;
  const planIdsKey = effectivePlans.map((p) => p.id).join(",");

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const effectivePlansRef = useRef(effectivePlans);
  effectivePlansRef.current = effectivePlans;

  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [groupNumber, setGroupNumber] = useState<number>(0);
  const [items, setItems] = useState<DecomposePreviewItem[]>([]);
  const [removedIds, setRemovedIds] = useState<Set<number>>(new Set());
  const [selectedRows, setSelectedRows] = useState<Set<number>>(new Set());
  const [blacklistIds, setBlacklistIds] = useState<number[]>([]);
  const [autoExcludedCount, setAutoExcludedCount] = useState(0);
  const [savingBlacklist, setSavingBlacklist] = useState(false);

  useEffect(() => {
    if (!open || !planIdsKey) return;
    let cancelled = false;
    const currentPlans = effectivePlansRef.current;
    const batchMode = currentPlans.length > 1;
    const first = currentPlans[0];
    if (!first) return;
    setLoading(true);
    setRemovedIds(new Set());
    setSelectedRows(new Set());
    setAutoExcludedCount(0);
    setSearchText("");
    const previewReq = batchMode
      ? apiSend<DecomposePreviewResp>("POST", "/api/industry/plans/decompose-batch/preview", {
          plan_ids: currentPlans.map((p) => p.id),
        })
      : apiSend<DecomposePreviewResp>("POST", `/api/industry/plans/${first.id}/decompose/preview`, {});
    const settingsReq = apiGet<Record<string, unknown>>("/api/system/settings").catch(
      () => ({} as Record<string, unknown>)
    );
    void Promise.all([previewReq, settingsReq])
      .then(([res, settings]) => {
        if (cancelled) return;
        const list = Array.isArray(res.items) ? res.items : [];
        const rawBl = settings?.decompose_outsource_blacklist;
        const bl = Array.isArray(rawBl)
          ? Array.from(new Set(rawBl.map((x) => Number(x)).filter((n) => Number.isInteger(n) && n > 0)))
          : [];
        const blSet = new Set(bl);
        const autoRemoved = new Set<number>();
        for (const it of list) {
          if (blSet.has(it.product_type_id)) autoRemoved.add(it.product_type_id);
        }
        setBlacklistIds(bl);
        setGroupNumber(Number(res.group_number ?? 0));
        setItems(list);
        setRemovedIds(autoRemoved);
        setAutoExcludedCount(autoRemoved.size);
      })
      .catch((err) => {
        if (cancelled) return;
        setItems([]);
        onErrorRef.current(String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, planIdsKey]);

  const blacklistSet = useMemo(() => new Set(blacklistIds), [blacklistIds]);
  const newBlacklistCandidates = useMemo(
    () => Array.from(removedIds).filter((id) => !blacklistSet.has(id)),
    [removedIds, blacklistSet]
  );

  const persistBlacklist = async (nextIds: number[], restoreFromRemoved?: Set<number>) => {
    setSavingBlacklist(true);
    try {
      const normalized = Array.from(new Set(nextIds.filter((n) => Number.isInteger(n) && n > 0)));
      await apiSend("PATCH", "/api/system/settings", {
        decompose_outsource_blacklist: normalized,
      });
      setBlacklistIds(normalized);
      if (restoreFromRemoved && restoreFromRemoved.size > 0) {
        setRemovedIds((prev) => {
          const next = new Set(prev);
          restoreFromRemoved.forEach((id) => next.delete(id));
          return next;
        });
        setAutoExcludedCount(0);
      }
    } catch (err) {
      onErrorRef.current(
        t("dialogs.advanced.decompose.blacklistSaveFailed", { error: String(err) })
      );
    } finally {
      setSavingBlacklist(false);
    }
  };

  const visibleItems = useMemo(
    () => items.filter((it) => !removedIds.has(it.product_type_id)),
    [items, removedIds]
  );
  const { searchText, setSearchText, displayItems, toggleSort, sortIndicator } = useDecomposeItems(visibleItems);

  const losingIds = useMemo(
    () =>
      visibleItems
        .filter((it) => (it.save_amount != null && it.save_amount < 0) || (it.profit != null && it.profit < 0))
        .map((it) => it.product_type_id),
    [visibleItems]
  );

  const nonPositiveSaveIds = useMemo(
    () =>
      visibleItems
        .filter((it) => it.save_amount == null || it.save_amount <= 0)
        .map((it) => it.product_type_id),
    [visibleItems]
  );

  const totalSaveAmount = useMemo(() => {
    let sum = 0;
    let hasAny = false;
    for (const it of visibleItems) {
      if (it.save_amount != null && Number.isFinite(it.save_amount)) {
        sum += it.save_amount;
        hasAny = true;
      }
    }
    return hasAny ? sum : null;
  }, [visibleItems]);

  const allDisplayedSelected =
    displayItems.length > 0 && displayItems.every((it) => selectedRows.has(it.product_type_id));

  const removeTypes = (typeIds: number[]) => {
    if (typeIds.length === 0) return;
    setRemovedIds((prev) => {
      const next = new Set(prev);
      typeIds.forEach((t) => next.add(t));
      return next;
    });
    setSelectedRows((prev) => {
      const next = new Set(prev);
      typeIds.forEach((t) => next.delete(t));
      return next;
    });
  };

  const handleApply = async () => {
    if (effectivePlans.length === 0) return;
    setApplying(true);
    try {
      const res = isBatch
        ? await apiSend<DecomposeApplyResp>("POST", "/api/industry/plans/decompose-batch/apply", {
            plan_ids: effectivePlans.map((p) => p.id),
            removed_type_ids: Array.from(removedIds),
          })
        : await apiSend<DecomposeApplyResp>("POST", `/api/industry/plans/${primaryPlan!.id}/decompose/apply`, {
            group_number: groupNumber > 0 ? groupNumber : undefined,
            removed_type_ids: Array.from(removedIds),
          });
      const summary = isBatch
        ? t("dialogs.advanced.decompose.batchApplied", {
            count: effectivePlans.length,
            created: res.created ?? 0,
            updated: res.updated ?? 0,
            deleted: res.deleted ?? 0,
            removed: res.removed ?? 0,
          })
        : t("dialogs.advanced.decompose.applied", {
            group: res.group_number ?? groupNumber,
            created: res.created ?? 0,
            updated: res.updated ?? 0,
            deleted: res.deleted ?? 0,
            removed: res.removed ?? 0,
          });
      onApplied(summary);
      onOpenChange(false);
    } catch (err) {
      onErrorRef.current(String(err));
    } finally {
      setApplying(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={
        isBatch
          ? t("dialogs.advanced.decompose.titleBatch", { count: effectivePlans.length })
          : t("dialogs.advanced.decompose.title")
      }
      subtitle={
        isBatch
          ? effectivePlans
              .map((p) => p.product_name || `#${p.id}`)
              .slice(0, 4)
              .join(t("dialogs.advanced.decompose.listSeparator")) +
            (effectivePlans.length > 4
              ? t("dialogs.advanced.decompose.moreItems", { count: effectivePlans.length })
              : "")
          : primaryPlan
          ? t("dialogs.advanced.decompose.subtitleSingle", {
              id: primaryPlan.id,
              name: primaryPlan.product_name ?? "",
              group: groupNumber || t("dialogs.advanced.decompose.groupAuto"),
            })
          : undefined
      }
      width={1060}
      height="78vh"
      minWidth={680}
      minHeight={360}
      bodyClassName="flex-1 min-h-0 flex flex-col p-4 overflow-hidden"
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <div className="flex items-center gap-2 flex-wrap">
            {removedIds.size > 0 && (
              <RhineButton size="compact" onClick={() => setRemovedIds(new Set())}>
                {t("dialogs.advanced.decompose.restoreRemoved", { count: removedIds.size })}
              </RhineButton>
            )}
            {newBlacklistCandidates.length > 0 && (
              <RhineButton
                size="compact"
                disabled={savingBlacklist}
                onClick={() => void persistBlacklist([...blacklistIds, ...newBlacklistCandidates])}
              >
                {t("dialogs.advanced.decompose.addToBlacklist", {
                  count: newBlacklistCandidates.length,
                })}
              </RhineButton>
            )}
            {blacklistIds.length > 0 && (
              <RhineButton
                size="compact"
                disabled={savingBlacklist}
                onClick={() => void persistBlacklist([], blacklistSet)}
              >
                {t("dialogs.advanced.decompose.clearBlacklist", { count: blacklistIds.length })}
              </RhineButton>
            )}
            {selectedRows.size > 0 && (
              <RhineButton
                size="compact"
                variant="danger"
                onClick={() => removeTypes(Array.from(selectedRows))}
              >
                {t("dialogs.advanced.decompose.removeSelected", { count: selectedRows.size })}
              </RhineButton>
            )}
          </div>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)}>
              {visibleItems.length === 0
                ? t("dialogs.advanced.decompose.close")
                : t("dialogs.advanced.decompose.cancel")}
            </RhineButton>
            {items.length > 0 && (
              <RhineButton variant="primary" disabled={applying || effectivePlans.length === 0} onClick={() => void handleApply()}>
                {applying
                  ? t("dialogs.advanced.decompose.applying")
                  : t("dialogs.advanced.decompose.confirmApply")}
              </RhineButton>
            )}
          </div>
        </div>
      }
    >
      <div className="h-full flex flex-col gap-2.5 text-[12px]">
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            {t("dialogs.advanced.decompose.loading")}
          </div>
        ) : items.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            {t("dialogs.advanced.decompose.empty")}
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between gap-2 text-[var(--text-secondary)] flex-wrap shrink-0">
              <div className="flex items-center gap-3 flex-wrap">
                <span>
                  <Trans
                    i18nKey="dialogs.advanced.decompose.keepInHouse"
                    values={{ count: visibleItems.length }}
                    components={{ bold: <b className="text-[var(--text-bright)]" /> }}
                  />
                  {removedIds.size > 0 && (
                    <Trans
                      i18nKey="dialogs.advanced.decompose.removedThisRound"
                      values={{ count: removedIds.size }}
                      components={{ bold: <b className="text-[var(--accent-yellow)]" /> }}
                    />
                  )}
                  {autoExcludedCount > 0 && (
                    t("dialogs.advanced.decompose.autoExcluded", { count: autoExcludedCount })
                  )}
                </span>
                {totalSaveAmount != null && (
                  <span>
                    {t("dialogs.advanced.decompose.estimatedSavingsLabel")}{" "}
                    <b
                      className={`font-mono ${
                        totalSaveAmount >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                      }`}
                    >
                      {totalSaveAmount > 0 ? `+${fmtIsk(totalSaveAmount)}` : fmtIsk(totalSaveAmount)}
                    </b>
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <div className="w-44">
                  <RhineSearchField
                    value={searchText}
                    onChange={setSearchText}
                    placeholder={t("dialogs.advanced.decompose.filterPlaceholder")}
                  />
                </div>
                {losingIds.length > 0 && (
                  <RhineButton
                    size="compact"
                    variant="danger"
                    onClick={() => removeTypes(losingIds)}
                  >
                    {t("dialogs.advanced.decompose.removeLosing", { count: losingIds.length })}
                  </RhineButton>
                )}
                {nonPositiveSaveIds.length > 0 && (
                  <RhineButton
                    size="compact"
                    onClick={() => removeTypes(nonPositiveSaveIds)}
                  >
                    {t("dialogs.advanced.decompose.keepProfitable")}
                  </RhineButton>
                )}
              </div>
            </div>
            <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead className="sticky top-0 z-10 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                  <tr>
                    <th className="px-2 py-1.5 w-9 text-center">
                      <input
                        type="checkbox"
                        checked={allDisplayedSelected}
                        onChange={(e) => {
                          setSelectedRows((prev) => {
                            const next = new Set(prev);
                            if (e.target.checked) {
                              displayItems.forEach((it) => next.add(it.product_type_id));
                            } else {
                              displayItems.forEach((it) => next.delete(it.product_type_id));
                            }
                            return next;
                          });
                        }}
                        className="accent-[var(--primary)]"
                        title={t("dialogs.advanced.decompose.selectAllTitle")}
                      />
                    </th>
                    <th
                      className="px-2 py-1.5 cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap"
                      onClick={() => toggleSort("name")}
                    >
                      {t("dialogs.advanced.decompose.colComponent")}
                      {sortIndicator("name")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-center cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-14"
                      onClick={() => toggleSort("sub_level")}
                    >
                      {t("dialogs.advanced.decompose.colLevel")}
                      {sortIndicator("sub_level")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-22"
                      onClick={() => toggleSort("demand")}
                    >
                      {t("dialogs.advanced.decompose.colDemand")}
                      {sortIndicator("demand")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-28"
                      onClick={() => toggleSort("runs")}
                    >
                      {t("dialogs.advanced.decompose.colRunsParallel")}
                      {sortIndicator("runs")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-center cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-18"
                      onClick={() => toggleSort("me_level")}
                    >
                      ME/TE{sortIndicator("me_level")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-26"
                      onClick={() => toggleSort("duration_sec")}
                    >
                      {t("dialogs.advanced.decompose.colDuration")}
                      {sortIndicator("duration_sec")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-28"
                      onClick={() => toggleSort("save_amount")}
                    >
                      {t("dialogs.advanced.decompose.colSavings")}
                      {sortIndicator("save_amount")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-28"
                      onClick={() => toggleSort("profit")}
                    >
                      {t("dialogs.advanced.decompose.colProfit")}
                      {sortIndicator("profit")}
                    </th>
                    <th className="px-2 py-1.5 text-center whitespace-nowrap w-18">
                      {t("dialogs.advanced.decompose.colActions")}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {displayItems.map((it) => {
                    const tid = it.product_type_id;
                    const profit = it.profit;
                    const save = it.save_amount;
                    const isLoss = (save != null && save < 0) || (profit != null && profit < 0);
                    return (
                      <tr
                        key={tid}
                        className={`hover:bg-[var(--bg-hover)]/40 ${isLoss ? "bg-[var(--accent-red)]/[0.04]" : ""}`}
                      >
                        <td className="px-2 py-1.5 text-center">
                          <input
                            type="checkbox"
                            checked={selectedRows.has(tid)}
                            onChange={(e) =>
                              setSelectedRows((prev) => {
                                const next = new Set(prev);
                                if (e.target.checked) next.add(tid);
                                else next.delete(tid);
                                return next;
                              })
                            }
                            className="accent-[var(--primary)]"
                          />
                        </td>
                        <td className="px-2 py-1.5 text-[var(--text-bright)]">{it.name || `#${tid}`}</td>
                        <td className="px-2 py-1.5 text-center font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                          L{it.sub_level ?? 1}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                          {fmtNum(Number(it.demand ?? 0))}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                          {fmtNum(Number(it.runs ?? 1))} × {fmtNum(Number(it.parallels ?? 1))}
                        </td>
                        <td className="px-2 py-1.5 text-center font-mono text-[var(--text-secondary)] whitespace-nowrap">
                          {it.me_level ?? 0}/{it.te_level ?? 0}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] whitespace-nowrap">
                          {it.duration_sec ? fmtDurShort(it.duration_sec) : "—"}
                        </td>
                        <td
                          title={
                            it.market_unit_price != null && it.self_unit_cost != null
                              ? t("dialogs.advanced.decompose.unitPriceCompare", {
                                  market: fmtIsk(it.market_unit_price),
                                  self: fmtIsk(it.self_unit_cost),
                                })
                              : ""
                          }
                          className={`px-2 py-1.5 text-right font-mono whitespace-nowrap ${
                            save == null
                              ? "text-[var(--text-secondary)]"
                              : save > 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {save == null ? "—" : save > 0 ? `+${fmtIsk(save)}` : fmtIsk(save)}
                        </td>
                        <td
                          className={`px-2 py-1.5 text-right font-mono whitespace-nowrap ${
                            profit == null
                              ? "text-[var(--text-secondary)]"
                              : profit >= 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {profit == null ? "—" : fmtIsk(profit)}
                        </td>
                        <td className="px-2 py-1.5 text-center whitespace-nowrap">
                          <RhineButton size="compact" onClick={() => removeTypes([tid])}>
                            {t("dialogs.advanced.decompose.remove")}
                          </RhineButton>
                        </td>
                      </tr>
                    );
                  })}
                  {displayItems.length === 0 && (
                    <tr>
                      <td colSpan={10} className="py-8 text-center text-[var(--text-secondary)]">
                        {t("dialogs.advanced.decompose.noMatch")}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </RhineDialog>
  );
};
