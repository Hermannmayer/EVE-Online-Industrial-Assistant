/** 内联排线条与内联蓝图托盘组件，供右侧工作台母项标题区与子项行内直接展开使用。 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../lib/api";
import { RhineBadge, RhineButton } from "../../components/ui/RhineControls";
import { ToolbarDivider } from "../../components/ui/ToolbarDivider";

interface BlueprintOption {
  id: number;
  is_bpo: boolean;
  type_label: string;
  me_level: number;
  te_level: number;
  available_runs: number | null;
  available_runs_text: string;
  runs_used?: number | null;
  is_tiny_scrap?: boolean;
  hangar_name: string;
  bound: boolean;
  occupied: boolean;
  occupied_by_plan_id?: number | null;
  occupied_by_name?: string;
  occupied_by_status?: string;
  can_reclaim?: boolean;
  disabled: boolean;
  runs_short: boolean;
  status: string;
}

interface BlueprintOptionsResp {
  plan_id: number;
  name: string;
  blueprint_type_id?: number | null;
  activity?: string;
  need: number;
  runs: number;
  max_production_limit?: number;
  total_runs_needed?: number;
  total_bound_runs?: number;
  missing_runs?: number;
  has_bpo?: boolean;
  bp_ready?: boolean;
  can_invent?: boolean;
  t1_blueprint_type_id?: number | null;
  t1_blueprint_name?: string;
  bound_ids: number[];
  empty_hint?: string;
  options: BlueprintOption[];
}

export function fmtShortDur(sec: number | null | undefined): string {
  if (!sec || sec <= 0) return "—";
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d > 0) return `${d}d${h}h`;
  if (h > 0) return `${h}h${m}m`;
  return `${Math.max(1, m)}m`;
}

export const InlineScheduleStrip: React.FC<{
  planId: number;
  currentParallels: number;
  currentRuns: number;
  currentCalcSec?: number;
  isMother?: boolean;
  onApplied: (msg: string) => void;
  onError: (msg: string) => void;
  onClose: () => void;
}> = ({ planId, currentParallels, currentRuns, currentCalcSec, isMother, onApplied, onError, onClose }) => {
  const { t } = useTranslation();
  const [parDraft, setParDraft] = useState(String(Math.max(1, currentParallels)));
  const [runsDraft, setRunsDraft] = useState(String(Math.max(1, currentRuns)));
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setParDraft(String(Math.max(1, currentParallels)));
    setRunsDraft(String(Math.max(1, currentRuns)));
  }, [planId, currentParallels, currentRuns]);

  const totalRuns = Math.max(1, currentParallels * currentRuns);
  const unitSec = currentCalcSec && currentCalcSec > 0 ? currentCalcSec / Math.max(1, currentRuns) : 0;
  const draftP = Math.max(1, Math.floor(Number(parDraft) || 1));
  const draftR = Math.max(1, Math.floor(Number(runsDraft) || 1));
  const draftTotal = draftP * draftR;
  const estSec = unitSec > 0 ? Math.round(unitSec * draftR) : 0;

  const apply = async (payload: Record<string, unknown>, label: string) => {
    setBusy(true);
    try {
      const res = await apiSend<{ parallels: number; runs: number; calculated_time: number }>(
        "POST",
        `/api/industry/plans/${planId}/schedule-lines`,
        { ...payload, auto_bind: true }
      );
      onApplied(
        t("industry.inline.scheduleApplied", {
          label,
          lines: res.parallels,
          runs: res.runs,
          duration: fmtShortDur(res.calculated_time),
        })
      );
      onClose();
    } catch (err) {
      onError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const applyManual = async () => {
    if (draftTotal === totalRuns) {
      await apply({ mode: "manual", parallels: draftP, runs: draftR }, t("industry.inline.manualAdjusted"));
      return;
    }
    setBusy(true);
    try {
      await apiSend("PATCH", `/api/industry/plans/${planId}`, { parallels: draftP, runs: draftR });
      onApplied(
        t("industry.inline.manualApplied", {
          lines: draftP,
          runs: draftR,
          duration: estSec > 0 ? ` (${fmtShortDur(estSec)})` : "",
        })
      );
      onClose();
    } catch (err) {
      onError(String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="px-2.5 py-2 bg-[var(--bg-dark)] border-b border-[var(--border)] text-[11px] space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[var(--text-secondary)]">
          {t("industry.inline.totalRuns")} <b className="text-[var(--text-primary)] tabular-nums">{draftTotal}</b>
          {draftTotal !== totalRuns ? ` ${t("industry.inline.original", { count: totalRuns })}` : ""} · {t("industry.inline.preview")}{" "}
          <b className="text-[var(--primary)] tabular-nums">
            {t("industry.common.linesRuns", { lines: draftP, runs: draftR })}
          </b>
          {estSec > 0 ? ` · ${t("industry.inline.approx", { duration: fmtShortDur(estSec) })}` : ""}
        </span>
        <button
          type="button"
          onClick={onClose}
          className="text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          {t("industry.common.collapse")}
        </button>
      </div>
      <div className="flex items-center gap-1 flex-wrap">
        <RhineButton
          size="compact"
          disabled={busy}
          onClick={() => void apply({ mode: "by_blueprints" }, t("industry.inline.byBlueprints"))}
        >
          {t("industry.inline.byBlueprints")}
        </RhineButton>
        {(isMother ? [24, 72, 168, 720] : [12, 24, 72, 168]).map((hrs) => (
          <RhineButton
            key={hrs}
            size="compact"
            disabled={busy}
            onClick={() =>
              void apply(
                { mode: "by_hours", target_hours: hrs },
                hrs >= 24
                  ? t("industry.inline.byDays", { days: hrs / 24 })
                  : t("industry.inline.byHours", { hours: hrs })
              )
            }
          >
            {hrs >= 24
              ? t("industry.inline.leDays", { days: hrs / 24 })
              : t("industry.inline.leHours", { hours: hrs })}
          </RhineButton>
        ))}
        <ToolbarDivider className="mx-1" />
        <div className="flex items-center gap-1 ml-auto">
          <input
            type="number"
            min={1}
            title={t("industry.inline.parallelLinesTip")}
            value={parDraft}
            onChange={(e) => setParDraft(e.target.value)}
            className="w-14 h-6 px-1 text-[11px] tabular-nums bg-[var(--bg-surface)] border border-[var(--border)] rounded-[var(--radius-control)] text-[var(--text-primary)]"
          />
          <span className="text-[var(--text-secondary)]">{t("industry.inline.linesTimes")}</span>
          <input
            type="number"
            min={1}
            title={t("industry.inline.runsPerLineTip")}
            value={runsDraft}
            onChange={(e) => setRunsDraft(e.target.value)}
            className="w-20 h-6 px-1 text-[11px] tabular-nums bg-[var(--bg-surface)] border border-[var(--border)] rounded-[var(--radius-control)] text-[var(--text-primary)]"
          />
          <span className="text-[var(--text-secondary)]">{t("industry.inline.runsUnit")}</span>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={busy}
            onClick={() => void applyManual()}
          >
            {busy ? "..." : t("industry.common.apply")}
          </RhineButton>
        </div>
      </div>
    </div>
  );
};

export const InlineBlueprintTray: React.FC<{
  planId: number;
  onSaved: (msg: string) => void;
  onError: (msg: string) => void;
  onClose: () => void;
  onCreatePrereq?: (req: {
    mode: "copying" | "invention";
    typeId: number;
    name: string;
    runs: number;
    parallels: number;
  }) => void;
}> = ({ planId, onSaved, onError, onClose, onCreatePrereq }) => {
  const { t } = useTranslation();
  const [data, setData] = useState<BlueprintOptionsResp | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await apiGet<BlueprintOptionsResp>(`/api/industry/plans/${planId}/blueprints`);
      setData(resp);
      setSelected(new Set(resp.bound_ids || []));
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  }, [planId, onError]);

  useEffect(() => {
    void load();
  }, [load]);

  const toggle = (id: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const saveIds = async (ids: number[], forceReclaim: boolean, msg: string) => {
    setSaving(true);
    try {
      await apiSend("PUT", `/api/industry/plans/${planId}/blueprints`, {
        blueprint_ids: ids,
        force_reclaim: forceReclaim,
        sync_parallels: ids.length > 0 && ids.length !== need,
      });
      await load();
      onSaved(msg);
    } catch (err) {
      onError(String(err));
    } finally {
      setSaving(false);
    }
  };

  const options = data?.options ?? [];
  const boundList = options.filter((o) => o.bound);
  const freeList = options.filter((o) => !o.bound && !o.occupied);
  const occList = options.filter((o) => !o.bound && o.occupied);
  const need = data?.need ?? 1;
  const totalNeeded = data?.total_runs_needed ?? data?.runs ?? 1;
  const maxLim = data?.max_production_limit ?? 0;
  const targetLines = selected.size > 0 ? selected.size : need;
  const estPerLine = Math.max(1, Math.ceil(totalNeeded / Math.max(1, targetLines)));
  const selectedOpts = options.filter((o) => selected.has(o.id));
  const selectedHasBpo = selectedOpts.some((o) => o.is_bpo);
  const selectedTotalRuns = selectedHasBpo
    ? totalNeeded
    : selectedOpts.reduce(
        (sum, o) => sum + Math.max(0, Number(o.available_runs ?? 0)),
        0
      );
  const selectedMissingRuns = selectedHasBpo ? 0 : Math.max(0, totalNeeded - selectedTotalRuns);
  const hasRunsShort = selected.size > 0 && selectedMissingRuns > 0;

  const autoFillFree = () => {
    const picked = new Set(selected);
    for (const o of freeList) {
      if (picked.size >= need) break;
      if (o.is_tiny_scrap && !o.is_bpo) continue;
      if (!o.runs_short || o.is_bpo) picked.add(o.id);
    }
    if (picked.size < need) {
      for (const o of freeList) {
        if (picked.size >= need) break;
        if (o.is_tiny_scrap && !o.is_bpo) continue;
        picked.add(o.id);
      }
    }
    setSelected(picked);
  };

  const renderOpt = (o: BlueprintOption) => {
    const checked = selected.has(o.id);
    return (
      <div
        key={o.id}
        className="flex items-center justify-between gap-2 px-2 py-1 text-[11px] hover:bg-[var(--bg-surface-light)]/60 border-b border-[var(--border)]/30 last:border-b-0"
      >
        <label className="flex items-center gap-1.5 min-w-0 flex-1 cursor-pointer">
          <input
            type="checkbox"
            checked={checked}
            disabled={o.occupied && !o.can_reclaim}
            onChange={() => toggle(o.id)}
          />
          <RhineBadge tone={o.is_bpo ? "green" : "cyan"}>
            {o.is_bpo ? t("industry.inline.typeOriginal") : t("industry.inline.typeCopy")}
          </RhineBadge>
          <span className="tabular-nums text-[var(--text-primary)]">
            ME{o.me_level}/TE{o.te_level}
          </span>
          <span className="tabular-nums text-[var(--text-secondary)]">
            {o.is_bpo
              ? t("industry.inline.unlimited")
              : o.bound && o.runs_used
              ? t("industry.inline.usedRuns", { used: o.runs_used, total: o.available_runs_text })
              : t("industry.inline.remainingRuns", { remaining: o.available_runs_text })}
          </span>
          {o.is_tiny_scrap && !o.bound && (
            <span className="text-[var(--text-secondary)] text-[10px] px-1 rounded-[2px] border border-[var(--border)]">
              {t("industry.inline.tinyScrap")}
            </span>
          )}
          {!o.is_bpo && !o.bound && !o.is_tiny_scrap && o.available_runs !== null && o.available_runs < estPerLine && (
            <span className="text-[var(--accent-orange)] text-[10px]">
              {t("industry.inline.insufficient", { count: estPerLine })}
            </span>
          )}
        </label>
        <div className="flex items-center gap-1 shrink-0">
          {o.occupied && o.occupied_by_plan_id ? (
            <>
              <span
                className="text-[10px] text-[var(--text-secondary)] truncate max-w-[120px]"
                title={t("industry.inline.occupiedTip", {
                  id: o.occupied_by_plan_id,
                  name: o.occupied_by_name,
                  status: o.occupied_by_status,
                })}
              >
                {t("industry.inline.occupiedBy", { id: o.occupied_by_plan_id })}
              </span>
              {o.can_reclaim && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => {
                    const nextIds = Array.from(new Set([...selected, o.id]));
                    void saveIds(nextIds, true, t("industry.inline.rebound", { id: o.occupied_by_plan_id }));
                  }}
                  className="px-1 py-0.5 text-[10px] rounded-[2px] border border-[var(--accent-orange)]/60 text-[var(--accent-orange)] hover:bg-[var(--accent-orange)]/10 cursor-pointer"
                  >
                  {t("industry.inline.rebindHere")}
                  </button>
              )}
            </>
          ) : o.hangar_name ? (
            <span
              className="text-[10px] text-[var(--text-secondary)] truncate max-w-[80px]"
              title={o.hangar_name}
            >
              {o.hangar_name}
            </span>
          ) : null}
        </div>
      </div>
    );
  };

  return (
    <div className="bg-[var(--bg-dark)] border-b border-[var(--border)] px-2.5 py-2 space-y-1.5 text-[11px]">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[var(--text-secondary)]">
          {hasRunsShort ? (
            <>
              {t("industry.inline.collectedPrefix")}{" "}
              <b className="text-[var(--accent-red)] tabular-nums">{selectedTotalRuns}/{totalNeeded}</b>{" "}
              {t("industry.inline.runsSuffix")} ·{" "}
              <b className="text-[var(--accent-red)] tabular-nums">
                {t("industry.inline.missingRuns", { count: selectedMissingRuns })}
              </b>
            </>
          ) : selected.size > 0 && selected.size !== need ? (
            <>
              {t("industry.inline.selectedPrefix")}{" "}
              <b className="text-[var(--primary)] tabular-nums">{selected.size}</b>{" "}
              {t("industry.inline.blueprintsUnit")} {t("industry.inline.autoSplit")}{" "}
              <b className="text-[var(--accent-green)] tabular-nums">
                {t("industry.inline.linesApprox", { lines: selected.size, runs: estPerLine })}
              </b>
            </>
          ) : (
            <>
              {t("industry.inline.blueprintsLabel")}{" "}
              <b className={selected.size >= need && !hasRunsShort ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{selected.size}/{need}</b>
              {data?.total_runs_needed ? ` · ${t("industry.inline.needsRuns", { count: data.total_runs_needed })}` : ""}
            </>
          )}
          {data?.max_production_limit && data.max_production_limit > 0
            ? ` · ${t("industry.inline.maxLimit", { count: data.max_production_limit })}`
            : ""}
        </span>
        <div className="flex items-center gap-1">
          {freeList.length > 0 && selected.size < need && (
            <RhineButton size="compact" onClick={autoFillFree}>
              {t("industry.inline.autoFill")}
            </RhineButton>
          )}
          <RhineButton
            size="compact"
            variant="primary"
            disabled={saving}
            onClick={() =>
              void saveIds(
                Array.from(selected),
                true,
                selected.size > 0 && selected.size !== need
                  ? t("industry.inline.boundAndSplit", { count: selected.size })
                  : t("industry.inline.boundUpdated", { count: selected.size, need })
              )
            }
          >
            {saving
              ? t("industry.common.saving")
              : selected.size > 0 && selected.size !== need
              ? t("industry.inline.saveAndSplit", { count: selected.size })
              : t("industry.inline.saveBindings")}
          </RhineButton>
          <button
            type="button"
            onClick={onClose}
            className="ml-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            {t("industry.common.collapse")}
          </button>
        </div>
      </div>

      {hasRunsShort && onCreatePrereq && (data?.can_invent || data?.blueprint_type_id) && (
        <div className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] border border-[var(--accent-red)]/40 bg-[var(--accent-red)]/10 text-[10px]">
          <span className="text-[var(--accent-red)]">
            {t("industry.inline.notEnoughRuns", {
              needed: totalNeeded,
              missing: selectedMissingRuns,
            })}
          </span>
          <RhineButton
            size="compact"
            onClick={() => {
              if (data.can_invent && data.t1_blueprint_type_id) {
                onCreatePrereq({
                  mode: "invention",
                  typeId: data.t1_blueprint_type_id,
                  name: data.t1_blueprint_name || data.name,
                  runs: selectedMissingRuns,
                  parallels: 1,
                });
              } else if (data.blueprint_type_id) {
                onCreatePrereq({
                  mode: "copying",
                  typeId: data.blueprint_type_id,
                  name: data.name,
                  runs: Math.min(selectedMissingRuns, maxLim > 0 ? maxLim : selectedMissingRuns),
                  parallels: Math.max(1, Math.ceil(selectedMissingRuns / (maxLim > 0 ? maxLim : selectedMissingRuns))),
                });
              }
            }}
          >
            {data.can_invent ? t("industry.inline.createInvention") : t("industry.inline.createCopy")}
          </RhineButton>
        </div>
      )}
      {loading && !data ? (
        <div className="py-2 text-[var(--text-secondary)]">{t("industry.inline.loadingBlueprints")}</div>
      ) : options.length === 0 ? (
        <div className="py-1.5 text-[var(--accent-orange)]">{data?.empty_hint || t("industry.inline.noBlueprints")}</div>
      ) : (
        <div className="max-h-44 overflow-auto border border-[var(--border)]/60 rounded-[2px] bg-[var(--bg-surface)]">
          {boundList.length > 0 && (
            <div>
              <div className="px-2 py-0.5 text-[10px] bg-[var(--accent-green)]/10 text-[var(--accent-green)]">
                {t("industry.inline.groupBound", { count: boundList.length })}
              </div>
              {boundList.map(renderOpt)}
            </div>
          )}
          {freeList.length > 0 && (
            <div>
              <div className="px-2 py-0.5 text-[10px] bg-[var(--bg-surface-light)] text-[var(--text-secondary)]">
                {t("industry.inline.groupFree", { count: freeList.length })}
              </div>
              {freeList.map(renderOpt)}
            </div>
          )}
          {occList.length > 0 && (
            <div>
              <div className="px-2 py-0.5 text-[10px] bg-[var(--accent-orange)]/10 text-[var(--accent-orange)]">
                {t("industry.inline.groupOccupied", { count: occList.length })}
              </div>
              {occList.map(renderOpt)}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
