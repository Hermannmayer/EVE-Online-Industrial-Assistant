/** 内联排线条与内联蓝图托盘组件，供右侧工作台母项标题区与子项行内直接展开使用。 */

import React, { useCallback, useEffect, useState } from "react";
import { apiGet, apiSend } from "../../lib/api";
import { RhineBadge, RhineButton } from "../../components/ui/RhineControls";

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
      onApplied(`${label}：${res.parallels}线×${res.runs} (${fmtShortDur(res.calculated_time)})`);
      onClose();
    } catch (err) {
      onError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const applyManual = async () => {
    if (draftTotal === totalRuns) {
      await apply({ mode: "manual", parallels: draftP, runs: draftR }, "已调整排线");
      return;
    }
    setBusy(true);
    try {
      await apiSend("PATCH", `/api/industry/plans/${planId}`, { parallels: draftP, runs: draftR });
      onApplied(`已调整排线：${draftP}线×${draftR}${estSec > 0 ? ` (${fmtShortDur(estSec)})` : ""}`);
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
          总流程 <b className="text-[var(--text-primary)] tabular-nums">{draftTotal}</b>
          {draftTotal !== totalRuns ? ` (原 ${totalRuns})` : ""} · 预览{" "}
          <b className="text-[var(--primary)] tabular-nums">
            {draftP}线×{draftR}
          </b>
          {estSec > 0 ? ` · 约 ${fmtShortDur(estSec)}` : ""}
        </span>
        <button
          type="button"
          onClick={onClose}
          className="text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          收起
        </button>
      </div>
      <div className="flex items-center gap-1 flex-wrap">
        <RhineButton
          size="compact"
          disabled={busy}
          onClick={() => void apply({ mode: "by_blueprints" }, "按库存图拆线")}
        >
          按库存图拆线
        </RhineButton>
        {(isMother ? [24, 72, 168, 720] : [12, 24, 72, 168]).map((hrs) => (
          <RhineButton
            key={hrs}
            size="compact"
            disabled={busy}
            onClick={() => void apply({ mode: "by_hours", target_hours: hrs }, `按≤${hrs >= 24 ? `${hrs / 24}天` : `${hrs}h`}`)}
          >
            ≤{hrs >= 24 ? `${hrs / 24}天` : `${hrs}h`}
          </RhineButton>
        ))}
        <div className="flex items-center gap-1 ml-auto">
          <input
            type="number"
            min={1}
            title="并行线数"
            value={parDraft}
            onChange={(e) => setParDraft(e.target.value)}
            className="w-12 h-6 px-1 text-[11px] tabular-nums bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
          />
          <span className="text-[var(--text-secondary)]">线×</span>
          <input
            type="number"
            min={1}
            title="单线流程数"
            value={runsDraft}
            onChange={(e) => setRunsDraft(e.target.value)}
            className="w-16 h-6 px-1 text-[11px] tabular-nums bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
          />
          <span className="text-[var(--text-secondary)]">流</span>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={busy}
            onClick={() => void applyManual()}
          >
            {busy ? "..." : "应用"}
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
          <RhineBadge tone={o.is_bpo ? "green" : "cyan"}>{o.type_label}</RhineBadge>
          <span className="tabular-nums text-[var(--text-primary)]">
            ME{o.me_level}/TE{o.te_level}
          </span>
          <span className="tabular-nums text-[var(--text-secondary)]">
            {o.is_bpo
              ? "无限"
              : o.bound && o.runs_used
              ? `用${o.runs_used}/${o.available_runs_text}`
              : `剩${o.available_runs_text}`}
          </span>
          {o.is_tiny_scrap && !o.bound && (
            <span className="text-[var(--text-secondary)] text-[10px] px-1 rounded-[2px] border border-[var(--border)]">
              极小残图
            </span>
          )}
          {!o.is_bpo && !o.bound && !o.is_tiny_scrap && o.available_runs !== null && o.available_runs < estPerLine && (
            <span className="text-[var(--accent-orange)] text-[10px]">
              不足{estPerLine}
            </span>
          )}
        </label>
        <div className="flex items-center gap-1 shrink-0">
          {o.occupied && o.occupied_by_plan_id ? (
            <>
              <span
                className="text-[10px] text-[var(--text-secondary)] truncate max-w-[120px]"
                title={`被 #${o.occupied_by_plan_id} ${o.occupied_by_name} (${o.occupied_by_status}) 占用`}
              >
                #{o.occupied_by_plan_id} 占用
              </span>
              {o.can_reclaim && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => {
                    const nextIds = Array.from(new Set([...selected, o.id]));
                    void saveIds(nextIds, true, `已从 #${o.occupied_by_plan_id} 改绑到当前计划`);
                  }}
                  className="px-1 py-0.5 text-[10px] rounded-[2px] border border-[var(--accent-orange)]/60 text-[var(--accent-orange)] hover:bg-[var(--accent-orange)]/10 cursor-pointer"
                >
                  改绑到此
                </button>
              )}
            </>
          ) : o.hangar_name ? (
            <span className="text-[10px] text-[var(--text-secondary)] truncate max-w-[80px]">{o.hangar_name}</span>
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
              已凑 <b className="text-[var(--accent-red)] tabular-nums">{selectedTotalRuns}/{totalNeeded}</b> 流程 ·{" "}
              <b className="text-[var(--accent-red)] tabular-nums">缺 {selectedMissingRuns} 流程</b>
            </>
          ) : selected.size > 0 && selected.size !== need ? (
            <>
              已选 <b className="text-[var(--primary)] tabular-nums">{selected.size}</b> 张 → 自动拆{" "}
              <b className="text-[var(--accent-green)] tabular-nums">{selected.size}线×~{estPerLine}</b>
            </>
          ) : (
            <>
              蓝图 <b className={selected.size >= need && !hasRunsShort ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{selected.size}/{need}</b>
              {data?.total_runs_needed ? ` · 需 ${data.total_runs_needed} 流程` : ""}
            </>
          )}
          {data?.max_production_limit && data.max_production_limit > 0 ? ` · 上限 ${data.max_production_limit}` : ""}
        </span>
        <div className="flex items-center gap-1">
          {freeList.length > 0 && selected.size < need && (
            <RhineButton size="compact" onClick={autoFillFree}>
              一键补齐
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
                  ? `已绑定 ${selected.size} 张蓝图并自动拆为 ${selected.size} 线`
                  : `已更新蓝图绑定 (${selected.size}/${need})`
              )
            }
          >
            {saving
              ? "保存中..."
              : selected.size > 0 && selected.size !== need
              ? `保存并按${selected.size}线排产`
              : "保存绑定"}
          </RhineButton>
          <button
            type="button"
            onClick={onClose}
            className="ml-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            收起
          </button>
        </div>
      </div>

      {hasRunsShort && onCreatePrereq && (data?.can_invent || data?.blueprint_type_id) && (
        <div className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] border border-[var(--accent-red)]/40 bg-[var(--accent-red)]/10 text-[10px]">
          <span className="text-[var(--accent-red)]">
            当前库存不足以凑满 {totalNeeded} 流程，缺 {selectedMissingRuns} 流程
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
            {data.can_invent ? "去建发明计划..." : "去建拷贝计划..."}
          </RhineButton>
        </div>
      )}
      {loading && !data ? (
        <div className="py-2 text-[var(--text-secondary)]">读取库存蓝图...</div>
      ) : options.length === 0 ? (
        <div className="py-1.5 text-[var(--accent-orange)]">{data?.empty_hint || "库存中没有匹配的蓝图"}</div>
      ) : (
        <div className="max-h-44 overflow-auto border border-[var(--border)]/60 rounded-[2px] bg-[var(--bg-surface)]">
          {boundList.length > 0 && (
            <div>
              <div className="px-2 py-0.5 text-[10px] bg-[var(--accent-green)]/10 text-[var(--accent-green)]">
                已绑定 ({boundList.length})
              </div>
              {boundList.map(renderOpt)}
            </div>
          )}
          {freeList.length > 0 && (
            <div>
              <div className="px-2 py-0.5 text-[10px] bg-[var(--bg-surface-light)] text-[var(--text-secondary)]">
                空闲可用 ({freeList.length})
              </div>
              {freeList.map(renderOpt)}
            </div>
          )}
          {occList.length > 0 && (
            <div>
              <div className="px-2 py-0.5 text-[10px] bg-[var(--accent-orange)]/10 text-[var(--accent-orange)]">
                被其他计划占用 ({occList.length})
              </div>
              {occList.map(renderOpt)}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
