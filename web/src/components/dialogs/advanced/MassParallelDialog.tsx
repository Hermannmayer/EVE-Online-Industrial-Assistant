/** 批量大规模产线并行排程弹窗。 */
import React, { useEffect, useState } from "react";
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

function fmtMassDur(sec: number | undefined): string {
  if (!sec || sec <= 0) return "—";
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d >= 365) return `${(d / 30).toFixed(1)}月`;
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

  useEffect(() => {
    if (!open) return;
    setRows([]);
    setOverrides({});
    setHasPreview(false);
    setAnyShort(false);
    setLockedIds([]);
  }, [open, planIds]);

  const computePreview = async (nextOverrides?: Record<string, number>, nextMode?: "lines" | "days", nextParam?: number) => {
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
      onError(String(err));
    } finally {
      setLoading(false);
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
        ? `已排程 ${res.updated ?? 0} 条计划（跳过 ${skipped} 条在产锁定行）`
        : `已排程 ${res.updated ?? 0} 条计划，最长工期 ${fmtMassDur(res.after_max_sec)}`;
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
          check: bpShort ? `缺 ${safeP - bpAvail} 张蓝图` : "已微调",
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
      title="大规模产线排程与并行（最短工期最优）"
      subtitle={`关联 ${planIds.length} 条选定计划 · 优先将槽位分配给旗舰/长周期瓶颈组件`}
      width={980}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={applying || !hasPreview || rows.length === 0}
            onClick={() => void handleApply()}
          >
            {applying ? "应用中..." : `确认应用${autoBind ? "并绑图" : ""}`}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center gap-2.5 flex-wrap">
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">范围：</span>
            <select
              value={scope}
              onChange={(e) => {
                setScope(e.target.value as "all" | "children" | "mothers");
                setHasPreview(false);
              }}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="all">母项 + 子项（整批压工期）</option>
              <option value="children">仅关联子项</option>
              <option value="mothers">仅选定母项</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">模式：</span>
            <select
              value={mode}
              onChange={(e) => handleModeChange(e.target.value as "lines" | "days")}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="lines">按总产线槽位（Makespan 最优）</option>
              <option value="days">按目标完成天数反推</option>
            </select>
          </label>
          <RhineInput
            label="参数"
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
          <span className="text-[var(--text-secondary)]">{mode === "lines" ? "条槽位" : "天"}</span>
          <RhineButton variant="primary" disabled={loading} onClick={() => void computePreview()}>
            {loading ? "计算中..." : "计算最优排程"}
          </RhineButton>
        </div>

        <div className="flex items-center justify-between gap-2 flex-wrap text-[11px]">
          <div className="flex items-center gap-1 flex-wrap">
            <span className="text-[var(--text-secondary)]">快捷预设：</span>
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
                        ? `空闲槽位 (${n})`
                        : n === summary.charSlots
                        ? `角色总槽位 (${n})`
                        : `${n}线`}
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
                  ≤{d}天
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
              <span>受库存蓝图上限约束</span>
            </label>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={autoBind}
                onChange={(e) => setAutoBind(e.target.checked)}
              />
              <span>应用后自动绑图</span>
            </label>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={autoAssignChars}
                onChange={(e) => setAutoAssignChars(e.target.checked)}
              />
              <span>自动分角色</span>
            </label>
          </div>
        </div>

        {hasPreview && (
          <div className="grid grid-cols-3 gap-2">
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">最长单线工期（整批交付瓶颈）</div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                <span className="text-[var(--text-secondary)]">{fmtMassDur(summary.beforeMax)}</span>
                {" → "}
                <span className={summary.afterMax < summary.beforeMax ? "text-[var(--accent-green)]" : "text-[var(--text-primary)]"}>
                  {fmtMassDur(summary.afterMax)}
                </span>
              </div>
            </div>
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">总占用产线槽位</div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                {summary.totalLines} 线
                <span className="text-[11px] font-normal text-[var(--text-secondary)] ml-1.5">
                  (角色估算 {summary.charSlots} 槽)
                </span>
              </div>
            </div>
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">蓝图缺口 / 在产锁定</div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                <span className={summary.bpShort > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
                  缺图 {summary.bpShort} 项
                </span>
                {lockedIds.length > 0 && (
                  <span className="text-[11px] font-normal text-[var(--accent-yellow)] ml-2">
                    锁定 {lockedIds.length} 行
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {anyShort && (
          <div className="px-2.5 py-1.5 bg-[var(--accent-yellow)]/10 border border-[var(--accent-yellow)]/40 rounded-[2px] text-[11px] text-[var(--accent-yellow)]">
            部分子项调整后仍不满足母项需求，请在确认应用前核实。
          </div>
        )}

        {!hasPreview ? (
          <div className="py-12 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            选好范围、模式与参数后点「计算最优排程」（或点上方快捷预设）查看工期对比
          </div>
        ) : rows.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            当前选定范围没有可排程的计划
          </div>
        ) : (
          <div className="max-h-[48vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[11px]">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">计划</th>
                  <th className="px-2 py-1.5 text-right">净缺口</th>
                  <th className="px-2 py-1.5 text-right">并行 原→新（可微调）</th>
                  <th className="px-2 py-1.5 text-right">流程 原→新</th>
                  <th className="px-2 py-1.5 text-right">工期 原→新</th>
                  <th className="px-2 py-1.5 text-right">库存蓝图</th>
                  <th className="px-2 py-1.5">状态</th>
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
                          {r.is_child ? "子" : "母"}
                        </RhineBadge>
                        {r.name}
                        {r.max_production_limit && r.max_production_limit > 0 && r.bp_avail !== -1 ? (
                          <span className="ml-1 text-[10px] text-[var(--text-secondary)]">上限{r.max_production_limit}</span>
                        ) : null}
                        {r.char_name ? (
                          <span className="ml-1 text-[10px] text-[var(--accent-cyan)]">{r.char_name}</span>
                        ) : null}
                        {r.locked && <RhineBadge tone="yellow" className="ml-1.5">在产只读</RhineBadge>}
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
                        <span className="text-[var(--text-secondary)]">{fmtMassDur(r.before_sec)}</span>
                        {" → "}
                        <span className={(r.after_sec ?? 0) < (r.before_sec ?? 0) ? "text-[var(--accent-green)] font-semibold" : ""}>
                          {fmtMassDur(r.after_sec)}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        {r.bp_avail === -1 ? (
                          <span className="text-[var(--accent-green)]">原图无限</span>
                        ) : (
                          <span className={r.bp_short ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"}>
                            {r.bp_avail ?? 0} 张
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
