/** 批量大规模产线并行排程弹窗。 */
import React, { useEffect, useRef, useState } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { apiSend, fmtNum } from "../../../lib/api";
import { RhineBadge, RhineButton, RhineInput } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
interface MassParallelRow {
  plan_id: number;
  product_type_id: number;
  name: string;
  is_child?: boolean;
  demand: number;
  available: number;
  net_demand: number;
  current_parallels: number;
  current_runs: number;
  current_output: number;
  before_sec?: number;
  after_sec?: number;
  parallels: number;
  runs: number;
  output: number;
  bp_avail?: number;
  bp_short?: boolean;
  max_production_limit?: number;
  char_name?: string;
  locked: boolean;
  short: boolean;
  check: string;
  check_token: string;
}

interface MassParallelResp {
  ok?: boolean;
  mode?: "lines" | "days" | "duration";
  param?: number;
  scope?: "all" | "children" | "mothers";
  any_short?: boolean;
  locked_ids?: number[];
  before_max_sec?: number;
  after_max_sec?: number;
  total_lines_used?: number;
  char_total_slots?: number;
  char_running_slots?: number;
  char_free_slots?: number;
  bp_short_count?: number;
  rows?: MassParallelRow[];
  updated?: number;
  skipped_locked?: number[];
}

function fmtMassDur(sec: number | undefined, t: TFunction): string {
  if (!sec || sec <= 0) return "—";
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d >= 365) {
    return t("dialogs.advanced.massParallel.durationMonths", { value: (d / 30).toFixed(1) });
  }
  if (d > 0) return `${d}d${h}h`;
  if (h > 0) return `${h}h${m}m`;
  return `${Math.max(1, m)}m`;
}

export const MassParallelDialog: React.FC<{
  open: boolean;
  planIds: number[];
  onOpenChange: (o: boolean) => void;
  onApplied: (summary: string) => void;
  onError: (msg: string) => void;
}> = ({ open, planIds, onOpenChange, onApplied, onError }) => {
  const { t } = useTranslation();
  const [scope, setScope] = useState<"all" | "children" | "mothers">("all");
  const [mode, setMode] = useState<"lines" | "days">("lines");
  const [param, setParam] = useState<number>(20);
  const [respectBlueprints, setRespectBlueprints] = useState<boolean>(false);
  const [autoBind, setAutoBind] = useState<boolean>(true);
  const [autoAssignChars, setAutoAssignChars] = useState<boolean>(true);
  const [overrides, setOverrides] = useState<Record<string, number>>({});
  const [rows, setRows] = useState<MassParallelRow[]>([]);
  const [hasPreview, setHasPreview] = useState(false);
  const [anyShort, setAnyShort] = useState(false);
  const [lockedIds, setLockedIds] = useState<number[]>([]);
  const [summary, setSummary] = useState<{
    beforeMax: number;
    afterMax: number;
    totalLines: number;
    charSlots: number;
    charFreeSlots: number;
    bpShort: number;
  }>({ beforeMax: 0, afterMax: 0, totalLines: 0, charSlots: 11, charFreeSlots: 11, bpShort: 0 });
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);

  const previewReqRef = useRef(0);

  useEffect(() => {
    if (!open) return;
    previewReqRef.current += 1;
    setRows([]);
    setOverrides({});
    setHasPreview(false);
    setAnyShort(false);
    setLockedIds([]);
    return () => {
      previewReqRef.current += 1;
    };
  }, [open, planIds]);

  const computePreview = async (nextOverrides?: Record<string, number>, nextMode?: "lines" | "days", nextParam?: number) => {
    const reqId = ++previewReqRef.current;
    const effMode = nextMode ?? mode;
    const effParam = nextParam ?? param;
    const effOverrides = nextOverrides ?? overrides;
    setLoading(true);
    try {
      const res = await apiSend<MassParallelResp>("POST", "/api/industry/plans/mass-parallel/preview", {
        plan_ids: planIds,
        scope,
        mode: effMode,
        param: Math.max(1, Math.min(effMode === "lines" ? 1000 : 3650, Math.floor(effParam) || 1)),
        respect_blueprints: respectBlueprints,
        auto_bind: autoBind,
        overrides: effOverrides,
      });
      if (reqId !== previewReqRef.current) return;
      setRows(Array.isArray(res.rows) ? res.rows : []);
      setAnyShort(Boolean(res.any_short));
      setLockedIds(Array.isArray(res.locked_ids) ? res.locked_ids : []);
      setSummary({
        beforeMax: Number(res.before_max_sec ?? 0),
        afterMax: Number(res.after_max_sec ?? 0),
        totalLines: Number(res.total_lines_used ?? 0),
        charSlots: Number(res.char_total_slots ?? 11),
        charFreeSlots: Number(res.char_free_slots ?? res.char_total_slots ?? 11),
        bpShort: Number(res.bp_short_count ?? 0),
      });
      setHasPreview(true);
    } catch (err) {
      if (reqId !== previewReqRef.current) return;
      onError(String(err));
    } finally {
      if (reqId === previewReqRef.current) setLoading(false);
    }
  };

  const handleModeChange = (next: "lines" | "days") => {
    setMode(next);
    setParam(next === "lines" ? Math.max(10, summary.charSlots) : 7);
    setOverrides({});
    setHasPreview(false);
  };

  const handleApply = async () => {
    if (!hasPreview) return;
    setApplying(true);
    try {
      const res = await apiSend<MassParallelResp>("POST", "/api/industry/plans/mass-parallel/apply", {
        plan_ids: planIds,
        scope,
        mode,
        param: Math.max(1, Math.min(mode === "lines" ? 1000 : 3650, Math.floor(param) || 1)),
        respect_blueprints: respectBlueprints,
        auto_bind: autoBind,
        auto_assign_chars: autoAssignChars,
        overrides,
      });
      const skipped = Array.isArray(res.skipped_locked) ? res.skipped_locked.length : 0;
      const msg = skipped > 0
        ? t("dialogs.advanced.massParallel.scheduledWithSkipped", {
            count: res.updated ?? 0,
            skipped,
          })
        : t("dialogs.advanced.massParallel.scheduled", {
            count: res.updated ?? 0,
            duration: fmtMassDur(res.after_max_sec, t),
          });
      onApplied(msg);
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setApplying(false);
    }
  };

  const handleOverrideRow = (r: MassParallelRow, nextP: number) => {
    const safeP = Math.max(1, Math.min(1000, Math.floor(nextP) || 1));
    const totalRuns = Math.max(1, r.current_parallels * r.current_runs);
    const unitSec = r.before_sec && r.current_runs > 0 ? r.before_sec / r.current_runs : 60;
    const nextRuns = Math.max(1, Math.ceil(totalRuns / safeP));
    const nextAfterSec = Math.max(1, Math.round(nextRuns * unitSec));
    setOverrides((prev) => ({ ...prev, [String(r.plan_id)]: safeP }));
    setRows((prev) => {
      const updated = prev.map((item) => {
        if (item.plan_id !== r.plan_id) return item;
        const bpAvail = item.bp_avail ?? 0;
        const bpShort = bpAvail >= 0 && bpAvail < safeP;
        return {
          ...item,
          parallels: safeP,
          runs: nextRuns,
          after_sec: nextAfterSec,
          bp_short: bpShort,
          check: bpShort
            ? t("dialogs.advanced.massParallel.missingBlueprints", { count: safeP - bpAvail })
            : t("dialogs.advanced.massParallel.adjusted"),
          check_token: bpShort ? "ACCENT_YELLOW" : "ACCENT_GREEN",
        };
      });
      setSummary((s) => ({
        ...s,
        afterMax: updated.reduce((m, x) => Math.max(m, x.after_sec ?? 0), 0),
        totalLines: updated.reduce((sum, x) => sum + x.parallels, 0),
        bpShort: updated.filter((x) => x.bp_short).length,
      }));
      return updated;
    });
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.advanced.massParallel.title")}
      subtitle={t("dialogs.advanced.massParallel.subtitle", { count: planIds.length })}
      width={980}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.advanced.massParallel.cancel")}
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={applying || !hasPreview || rows.length === 0}
            onClick={() => void handleApply()}
          >
            {applying
              ? t("dialogs.advanced.massParallel.applying")
              : autoBind
              ? t("dialogs.advanced.massParallel.confirmApplyBind")
              : t("dialogs.advanced.massParallel.confirmApply")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center gap-2.5 flex-wrap">
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">{t("dialogs.advanced.massParallel.scopeLabel")}</span>
            <select
              value={scope}
              onChange={(e) => {
                setScope(e.target.value as "all" | "children" | "mothers");
                setHasPreview(false);
              }}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="all">{t("dialogs.advanced.massParallel.scopeAll")}</option>
              <option value="children">{t("dialogs.advanced.massParallel.scopeChildren")}</option>
              <option value="mothers">{t("dialogs.advanced.massParallel.scopeMothers")}</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">{t("dialogs.advanced.massParallel.modeLabel")}</span>
            <select
              value={mode}
              onChange={(e) => handleModeChange(e.target.value as "lines" | "days")}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="lines">{t("dialogs.advanced.massParallel.modeLines")}</option>
              <option value="days">{t("dialogs.advanced.massParallel.modeDays")}</option>
            </select>
          </label>
          <RhineInput
            label={t("dialogs.advanced.massParallel.paramLabel")}
            type="number"
            min={1}
            max={mode === "lines" ? 1000 : 3650}
            value={param}
            onChange={(e) => {
              setParam(Math.max(1, Number(e.target.value) || 1));
              setOverrides({});
              setHasPreview(false);
            }}
            className="w-20"
          />
          <span className="text-[var(--text-secondary)]">
            {mode === "lines"
              ? t("dialogs.advanced.massParallel.slotUnit")
              : t("dialogs.advanced.massParallel.dayUnit")}
          </span>
          <RhineButton variant="primary" disabled={loading} onClick={() => void computePreview()}>
            {loading
              ? t("dialogs.advanced.massParallel.calculating")
              : t("dialogs.advanced.massParallel.computeOptimal")}
          </RhineButton>
        </div>

        <div className="flex items-center justify-between gap-2 flex-wrap text-[11px]">
          <div className="flex items-center gap-1 flex-wrap">
            <span className="text-[var(--text-secondary)]">{t("dialogs.advanced.massParallel.presets")}</span>
            {mode === "lines" ? (
              <>
                {[summary.charFreeSlots, summary.charSlots, 10, 20, 30, 50]
                  .filter((v, i, arr) => v > 0 && arr.indexOf(v) === i)
                  .map((n) => (
                    <RhineButton
                      key={n}
                      size="compact"
                      onClick={() => {
                        setParam(n);
                        setOverrides({});
                        void computePreview({}, "lines", n);
                      }}
                    >
                      {n === summary.charFreeSlots && summary.charFreeSlots !== summary.charSlots
                        ? t("dialogs.advanced.massParallel.presetFreeSlots", { count: n })
                        : n === summary.charSlots
                        ? t("dialogs.advanced.massParallel.presetCharSlots", { count: n })
                        : t("dialogs.advanced.massParallel.presetLines", { count: n })}
                    </RhineButton>
                  ))}
              </>
            ) : (
              [1, 3, 7, 14, 30, 90].map((d) => (
                <RhineButton
                  key={d}
                  size="compact"
                  onClick={() => {
                    setParam(d);
                    setOverrides({});
                    void computePreview({}, "days", d);
                  }}
                >
                  {t("dialogs.advanced.massParallel.presetDays", { count: d })}
                </RhineButton>
              ))
            )}
          </div>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={respectBlueprints}
                onChange={(e) => {
                  setRespectBlueprints(e.target.checked);
                  setHasPreview(false);
                }}
              />
              <span>{t("dialogs.advanced.massParallel.respectBlueprints")}</span>
            </label>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={autoBind}
                onChange={(e) => setAutoBind(e.target.checked)}
              />
              <span>{t("dialogs.advanced.massParallel.autoBind")}</span>
            </label>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={autoAssignChars}
                onChange={(e) => setAutoAssignChars(e.target.checked)}
              />
              <span>{t("dialogs.advanced.massParallel.autoAssignChars")}</span>
            </label>
          </div>
        </div>

        {hasPreview && (
          <div className="grid grid-cols-3 gap-2">
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.massParallel.summaryMakespan")}
              </div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                <span className="text-[var(--text-secondary)]">{fmtMassDur(summary.beforeMax, t)}</span>
                {" → "}
                <span className={summary.afterMax < summary.beforeMax ? "text-[var(--accent-green)]" : "text-[var(--text-primary)]"}>
                  {fmtMassDur(summary.afterMax, t)}
                </span>
              </div>
            </div>
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.massParallel.summarySlots")}
              </div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                {t("dialogs.advanced.massParallel.slotCount", { count: summary.totalLines })}
                <span className="text-[11px] font-normal text-[var(--text-secondary)] ml-1.5">
                  {t("dialogs.advanced.massParallel.charSlotsEstimate", {
                    count: summary.charSlots,
                  })}
                </span>
              </div>
            </div>
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.massParallel.summaryBlueprintGap")}
              </div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                <span className={summary.bpShort > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
                  {t("dialogs.advanced.massParallel.bpShortCount", { count: summary.bpShort })}
                </span>
                {lockedIds.length > 0 && (
                  <span className="text-[11px] font-normal text-[var(--accent-yellow)] ml-2">
                    {t("dialogs.advanced.massParallel.lockedRows", { count: lockedIds.length })}
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {anyShort && (
          <div className="px-2.5 py-1.5 bg-[var(--accent-yellow)]/10 border border-[var(--accent-yellow)]/40 rounded-[2px] text-[11px] text-[var(--accent-yellow)]">
            {t("dialogs.advanced.massParallel.anyShortWarning")}
          </div>
        )}

        {!hasPreview ? (
          <div className="py-12 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            {t("dialogs.advanced.massParallel.emptyNoPreview")}
          </div>
        ) : rows.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            {t("dialogs.advanced.massParallel.emptyNoPlans")}
          </div>
        ) : (
          <div className="max-h-[48vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[11px]">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">{t("dialogs.advanced.massParallel.colPlan")}</th>
                  <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.massParallel.colNetDemand")}</th>
                  <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.massParallel.colParallels")}</th>
                  <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.massParallel.colRuns")}</th>
                  <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.massParallel.colDuration")}</th>
                  <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.massParallel.colBlueprintStock")}</th>
                  <th className="px-2 py-1.5">{t("dialogs.advanced.massParallel.colStatus")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {rows.map((r) => {
                  const statusCls =
                    r.check_token === "ACCENT_RED"
                      ? "text-[var(--accent-red)]"
                      : r.check_token === "ACCENT_YELLOW"
                      ? "text-[var(--accent-yellow)]"
                      : "text-[var(--accent-green)]";
                  return (
                    <tr key={r.plan_id} className={r.locked ? "bg-[var(--bg-surface)]/70" : "hover:bg-[var(--bg-hover)]/40"}>
                      <td className="px-2 py-1.5 text-[var(--text-bright)]">
                        <RhineBadge tone={r.is_child ? "cyan" : "primary"} className="mr-1.5">
                          {r.is_child
                            ? t("dialogs.advanced.massParallel.badgeChild")
                            : t("dialogs.advanced.massParallel.badgeMother")}
                        </RhineBadge>
                        {r.name}
                        {r.max_production_limit && r.max_production_limit > 0 && r.bp_avail !== -1 ? (
                          <span className="ml-1 text-[10px] text-[var(--text-secondary)]">
                            {t("dialogs.advanced.massParallel.productionLimit", {
                              limit: r.max_production_limit,
                            })}
                          </span>
                        ) : null}
                        {r.char_name ? (
                          <span className="ml-1 text-[10px] text-[var(--accent-cyan)]">{r.char_name}</span>
                        ) : null}
                        {r.locked && (
                          <RhineBadge tone="yellow" className="ml-1.5">
                            {t("dialogs.advanced.massParallel.lockedReadOnly")}
                          </RhineBadge>
                        )}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.net_demand)}</td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        <span className="text-[var(--text-secondary)]">{r.current_parallels}</span>
                        {" → "}
                        {r.locked ? (
                          <span className="text-[var(--text-secondary)]">{r.parallels}</span>
                        ) : (
                          <input
                            type="number"
                            min={1}
                            max={1000}
                            value={r.parallels}
                            onChange={(e) => handleOverrideRow(r, Number(e.target.value))}
                            className="w-12 h-5 px-1 text-right font-mono text-[11px] bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[var(--primary)] font-semibold"
                          />
                        )}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        <span className="text-[var(--text-secondary)]">{r.current_runs}</span>
                        {" → "}
                        <span className={r.locked ? "text-[var(--text-secondary)]" : "text-[var(--text-bright)]"}>
                          {r.runs}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        <span className="text-[var(--text-secondary)]">{fmtMassDur(r.before_sec, t)}</span>
                        {" → "}
                        <span className={(r.after_sec ?? 0) < (r.before_sec ?? 0) ? "text-[var(--accent-green)] font-semibold" : ""}>
                          {fmtMassDur(r.after_sec, t)}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        {r.bp_avail === -1 ? (
                          <span className="text-[var(--accent-green)]">
                            {t("dialogs.advanced.massParallel.bpUnlimited")}
                          </span>
                        ) : (
                          <span className={r.bp_short ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"}>
                            {t("dialogs.advanced.massParallel.bpCount", {
                              count: r.bp_avail ?? 0,
                            })}
                          </span>
                        )}
                      </td>
                      <td className={`px-2 py-1.5 ${statusCls}`}>{r.check}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
