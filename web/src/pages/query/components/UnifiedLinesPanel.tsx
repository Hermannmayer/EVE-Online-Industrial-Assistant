/** 仪表盘融合产线列表：合并本地规划与 ESI 实盘，支持搜索、筛选、同类折叠聚合与一键操作。 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend } from "../../../lib/api";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineIcon } from "../../../components/ui/RhineIcon";
import { useShellStore } from "../../../stores/useShellStore";
import type { NavKey } from "../../../theme/tokens";

export interface UnifiedLineItem {
  kind: "esi_job" | "local_plan";
  job_id?: number | null;
  plan_id?: number | null;
  source?: string;
  source_label?: string;
  owner?: string;
  runs: number;
  status: string;
  is_other_member?: boolean;
  progress_pct: number;
  remaining_seconds?: number | null;
  remaining_text?: string;
  end_date?: string | null;
}

export interface UnifiedLineGroup {
  group_key: string;
  product_type_id: number;
  product_name: string;
  activity_id: number;
  activity_label: string;
  line_count: number;
  total_runs: number;
  ready_count: number;
  active_count: number;
  planned_count: number;
  personal_count: number;
  corp_count: number;
  other_member_count?: number;
  duplicate_local_count?: number;
  is_other_member?: boolean;
  earliest_remaining_seconds?: number | null;
  latest_remaining_seconds?: number | null;
  earliest_remaining_text?: string;
  latest_remaining_text?: string;
  progress_pct: number;
  planned_total_runs?: number;
  bound_esi_runs?: number;
  bound_esi_lines?: number;
  planned_lines?: number;
  runs_delta?: number;
  binding_status: string;
  action_needed?: string | null;
  plan_ids: number[];
  items: UnifiedLineItem[];
}

export interface OwnershipConfig {
  mode: "self_only" | "solo_corp";
  installer_bindings: Record<string, string>;
}

export interface CorpInstallerItem {
  installer_id: number;
  installer_name: string;
  is_mine: boolean;
  matched_local_char: string;
  job_count: number;
}

type FilterChip = "all" | "active" | "ready" | "planned" | "personal" | "corp" | "other_member";

export interface EsiReconcileDiffItem {
  kind?: string;
  severity?: string;
  title?: string;
  message?: string;
  product_type_id?: number;
  product_name?: string;
  plan_ids?: number[];
  job_ids?: number[];
  planned_runs?: number;
  esi_runs?: number;
  planned_lines?: number;
  esi_lines?: number;
  diff_key?: string;
}

export interface UnifiedLinesPanelProps {
  groups: UnifiedLineGroup[];
  loading: boolean;
  error: string | null;
  diffCount: number;
  reconcileDiffs?: EsiReconcileDiffItem[];
  ownershipConfig?: OwnershipConfig;
  installers?: CorpInstallerItem[];
  localCharNames?: string[];
  onRefresh: () => void;
  setNav?: (nav: NavKey) => void;
}

export const UnifiedLinesPanel: React.FC<UnifiedLinesPanelProps> = ({
  groups,
  loading,
  error,
  diffCount,
  reconcileDiffs = [],
  ownershipConfig,
  installers = [],
  localCharNames = [],
  onRefresh,
  setNav,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<FilterChip>("all");
  const [diffsOpen, setDiffsOpen] = useState(false);
  const [diffBusyKey, setDiffBusyKey] = useState<string | null>(null);

  const handleDiffAction = async (
    action: "dedup" | "confirm" | "claim" | "bind_start" | "calibrate" | "ignore",
    diff: EsiReconcileDiffItem,
    key: string
  ) => {
    setDiffBusyKey(key);
    try {
      if (action === "dedup") {
        await apiSend("POST", "/api/industry/esi-jobs/reconcile-dedup");
        pushToast(t("query.occupancy.diffActionDone"), t("query.occupancy.dedupBtn"), "success");
      } else if (action === "bind_start" && diff.plan_ids?.[0] && diff.job_ids && diff.job_ids.length > 0) {
        await apiSend("POST", "/api/industry/esi-jobs/bind-and-start", {
          plan_id: diff.plan_ids[0],
          job_ids: diff.job_ids,
        });
        pushToast(t("query.occupancy.diffActionDone"), t("query.occupancy.diffActionBindStart"), "success");
      } else if (action === "calibrate" && diff.plan_ids?.[0]) {
        await apiSend("POST", "/api/industry/esi-jobs/calibrate-plan", {
          plan_id: diff.plan_ids[0],
        });
        pushToast(t("query.occupancy.diffActionDone"), t("query.occupancy.calibrateDone"), "success");
      } else if (action === "confirm" && diff.plan_ids && diff.plan_ids.length > 0) {
        await apiSend("POST", "/api/industry/esi-jobs/confirm-complete", {
          plan_ids: diff.plan_ids,
          target_status: diff.kind === "ready_mismatch" ? "ready" : "completed",
        });
        pushToast(
          t("query.occupancy.diffActionDone"),
          t("query.occupancy.confirmSuccess", { count: diff.plan_ids.length }),
          "success"
        );
      } else if (action === "claim" && diff.job_ids && diff.job_ids.length > 0) {
        const res = await apiSend<{ ok?: boolean; plan_id?: number }>(
          "POST",
          "/api/industry/esi-jobs/claim-plan",
          {
            job_ids: diff.job_ids,
          }
        );
        pushToast(
          t("query.occupancy.diffActionDone"),
          t("query.occupancy.claimSuccess", { id: res?.plan_id ?? "" }),
          "success"
        );
      } else if (action === "ignore") {
        await apiSend("POST", "/api/industry/esi-jobs/ignore-diff", {
          diff_key: diff.diff_key || "",
          kind: diff.kind || "diff",
          plan_ids: diff.plan_ids || [],
          job_ids: diff.job_ids || [],
        });
        pushToast(t("query.occupancy.diffActionDone"), t("query.occupancy.diffIgnored"), "info");
      }
      onRefresh();
    } catch (err) {
      pushToast(t("query.occupancy.diffActionFailed"), String(err), "error");
    } finally {
      setDiffBusyKey(null);
    }
  };
  const [expandedKeys, setExpandedKeys] = useState<Set<string>>(new Set());
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [ownerPanelOpen, setOwnerPanelOpen] = useState(false);
  const [savingOwner, setSavingOwner] = useState(false);
  const [deduping, setDeduping] = useState(false);

  const toggleExpand = (key: string) => {
    setExpandedKeys((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const filtered = useMemo(() => {
    const kw = search.trim().toLowerCase();
    return groups.filter((g) => {
      if (filter === "other_member") {
        if ((g.other_member_count ?? 0) <= 0 && !g.is_other_member) return false;
      } else if (g.is_other_member) {
        return false;
      }
      if (filter === "active" && g.active_count <= 0) return false;
      if (filter === "ready" && g.ready_count <= 0) return false;
      if (filter === "planned" && g.planned_count <= 0) return false;
      if (filter === "personal" && g.personal_count <= 0) return false;
      if (filter === "corp" && g.corp_count <= 0) return false;
      if (!kw) return true;
      if (g.product_name.toLowerCase().includes(kw)) return true;
      if (g.activity_label.toLowerCase().includes(kw)) return true;
      return g.items.some((it) => String(it.owner || "").toLowerCase().includes(kw));
    });
  }, [groups, filter, search]);

  const handleReconcileDedup = async () => {
    setDeduping(true);
    try {
      const res = await apiSend<{ bound_count?: number; deduped_plans?: number; reassigned_chars?: number }>(
        "POST",
        "/api/industry/esi-jobs/reconcile-dedup"
      );
      pushToast(
        t("query.occupancy.dedupBtn"),
        t("query.occupancy.dedupSuccess", {
          bound: res.bound_count ?? 0,
          deduped: res.deduped_plans ?? 0,
          reassigned: res.reassigned_chars ?? 0,
        }),
        "success"
      );
      onRefresh();
    } catch (err) {
      pushToast(t("query.occupancy.dedupFailed"), String(err), "error");
    } finally {
      setDeduping(false);
    }
  };

  const handleSaveOwnership = async (next: Partial<OwnershipConfig>) => {
    setSavingOwner(true);
    try {
      await apiSend("PATCH", "/api/industry/esi-jobs/ownership-config", next);
      pushToast(t("query.occupancy.ownershipSaved"), "", "success");
      onRefresh();
    } catch (err) {
      pushToast(t("query.occupancy.ownershipSaveFailed"), String(err), "error");
    } finally {
      setSavingOwner(false);
    }
  };

  const handleClaimPlan = async (g: UnifiedLineGroup) => {
    const jobIds = g.items
      .filter((it) => it.kind === "esi_job" && it.job_id && !it.plan_id)
      .map((it) => Number(it.job_id));
    if (jobIds.length === 0) return;
    setBusyKey(g.group_key);
    try {
      const res = await apiSend<{ ok?: boolean; plan_id?: number }>(
        "POST",
        "/api/industry/esi-jobs/claim-plan",
        { job_ids: jobIds }
      );
      if (res.plan_id) {
        pushToast(t("query.occupancy.title"), t("query.occupancy.claimSuccess", { id: res.plan_id }), "success");
      }
      onRefresh();
    } catch (err) {
      pushToast(t("query.occupancy.claimFailed"), String(err), "error");
    } finally {
      setBusyKey(null);
    }
  };

  const handleConfirmComplete = async (g: UnifiedLineGroup) => {
    if (!g.plan_ids.length) return;
    setBusyKey(g.group_key);
    try {
      const res = await apiSend<{ updated?: number }>(
        "POST",
        "/api/industry/esi-jobs/confirm-complete",
        { plan_ids: g.plan_ids, target_status: "ready" }
      );
      pushToast(
        t("query.occupancy.title"),
        t("query.occupancy.confirmSuccess", { count: res.updated ?? g.plan_ids.length }),
        "success"
      );
      onRefresh();
    } catch (err) {
      pushToast(t("query.occupancy.confirmFailed"), String(err), "error");
    } finally {
      setBusyKey(null);
    }
  };

  const [unbindBusyJobId, setUnbindBusyJobId] = useState<number | null>(null);

  const handleUnbind = async (jobId: number) => {
    if (unbindBusyJobId !== null) return;
    const ok = await useShellStore.getState().openConfirm({
      title: t("query.occupancy.unbindConfirmTitle"),
      message: t("query.occupancy.unbindConfirmMsg"),
      danger: true,
    });
    if (!ok) return;
    setUnbindBusyJobId(jobId);
    try {
      await apiSend("DELETE", `/api/industry/esi-jobs/bind/${jobId}`);
      pushToast(t("query.occupancy.title"), t("query.occupancy.unbindSuccess"), "info");
      onRefresh();
    } catch (err) {
      pushToast(t("query.occupancy.unbindFailed"), String(err), "error");
    } finally {
      setUnbindBusyJobId(null);
    }
  };

  const otherMemberTotal = useMemo(
    () => groups.reduce((acc, g) => acc + (g.other_member_count ?? 0), 0),
    [groups]
  );

  const chips: ReadonlyArray<{ key: FilterChip; label: string }> = [
    { key: "all", label: t("query.occupancy.filterAll") },
    { key: "active", label: t("query.occupancy.filterActive") },
    { key: "ready", label: t("query.occupancy.filterReady") },
    { key: "planned", label: t("query.occupancy.filterPlanned") },
    { key: "personal", label: t("query.occupancy.filterPersonal") },
    { key: "corp", label: t("query.occupancy.filterCorp") },
    ...(otherMemberTotal > 0
      ? [{ key: "other_member" as FilterChip, label: t("query.occupancy.filterOtherMember", { count: otherMemberTotal }) }]
      : []),
  ];

  const curMode = ownershipConfig?.mode ?? "self_only";
  const curBindings = ownershipConfig?.installer_bindings ?? {};

  return (
    <div className="flex flex-col gap-1.5 flex-1 min-h-0">
      <div className="flex items-center gap-1 shrink-0">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("query.occupancy.searchPlaceholder")}
          className="flex-1 min-w-0 min-h-[24px] px-1.5 py-0.5 text-[11px] rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg-dark)]/40 text-[var(--text-primary)] placeholder:text-[var(--text-secondary)]"
        />
        <RhineButton
          size="compact"
          variant="soft"
          onClick={() => void handleReconcileDedup()}
          disabled={deduping || loading}
        >
          {deduping ? t("query.occupancy.deduping") : t("query.occupancy.dedupBtn")}
        </RhineButton>
        <RhineButton
          size="compact"
          onClick={() => setOwnerPanelOpen((v) => !v)}
        >
          {t("query.occupancy.ownershipToggle")}
        </RhineButton>
        <RhineButton
          size="compact"
          onClick={onRefresh}
          disabled={loading}
        >
          {t("query.occupancy.refresh")}
        </RhineButton>
      </div>

      {ownerPanelOpen && (
        <div className="shrink-0 p-1.5 rounded-[2px] border border-[var(--border)]/80 bg-[var(--bg-dark)]/40 space-y-1.5 text-[10px]">
          <div className="flex items-center justify-between gap-1">
            <span className="text-[var(--text-secondary)]">{t("query.occupancy.ownershipModeLabel")}</span>
            <div className="inline-flex rounded-[2px] border border-[var(--border)] overflow-hidden">
              {(["self_only", "solo_corp"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  disabled={savingOwner}
                  onClick={() => void handleSaveOwnership({ mode: m })}
                  className={`px-2 min-h-[24px] text-[11px] cursor-pointer ${
                    curMode === m
                      ? "bg-[var(--primary)]/16 text-[var(--primary)] font-semibold"
                      : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
                  }`}
                >
                  {m === "self_only" ? t("query.occupancy.modeSelfOnly") : t("query.occupancy.modeSoloCorp")}
                </button>
              ))}
            </div>
          </div>
          {installers.length > 0 && (
            <div className="space-y-1 pt-1 border-t border-[var(--border)]/50">
              <div className="text-[9px] text-[var(--text-secondary)]">{t("query.occupancy.bindInstallerHint")}</div>
              {installers.map((inst) => {
                const key = String(inst.installer_id);
                const val = curBindings[key] ?? "";
                return (
                  <div key={key} className="flex items-center justify-between gap-1 text-[9px]">
                    <span className="truncate">
                      {inst.installer_name} ({inst.job_count})
                    </span>
                    <RhineSelect
                      size="compact"
                      disabled={savingOwner}
                      ariaLabel={inst.installer_name}
                      value={val}
                      onChange={(nextVal) => {
                        const nextBinds = { ...curBindings };
                        if (nextVal) nextBinds[key] = nextVal;
                        else delete nextBinds[key];
                        void handleSaveOwnership({ installer_bindings: nextBinds });
                      }}
                      options={[
                        { value: "", label: t("query.occupancy.unboundOption") },
                        ...localCharNames.map((nm) => ({ value: nm, label: nm })),
                      ]}
                      className="min-w-[100px] max-w-[130px]"
                    />
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      <div className="flex items-center gap-1 flex-wrap shrink-0">
        {chips.map((c) => (
          <button
            key={c.key}
            type="button"
            onClick={() => setFilter(c.key)}
            className={`px-2 min-h-[24px] text-[11px] rounded-[var(--radius-control)] border cursor-pointer ${
              filter === c.key
                ? "border-[var(--primary)]/50 bg-[var(--primary)]/16 text-[var(--primary)] font-semibold"
                : "border-[var(--border)] bg-[var(--bg-dark)]/30 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {c.label}
          </button>
        ))}
      </div>

      {diffCount > 0 && (
        <div className="shrink-0 rounded-[2px] border border-[var(--accent-orange)]/45 bg-[var(--accent-orange)]/10 text-[10px]">
          <button
            type="button"
            onClick={() => (reconcileDiffs.length > 0 ? setDiffsOpen((v) => !v) : setNav?.("industry"))}
            className="w-full flex items-center justify-between gap-1 px-1.5 py-1 text-left text-[var(--accent-orange)] cursor-pointer bg-transparent border-0"
          >
            <span className="truncate">{t("query.occupancy.diffHint", { count: diffCount })}</span>
            {reconcileDiffs.length > 0 && (
              <span className="shrink-0 underline">
                {diffsOpen ? t("query.occupancy.diffCollapse") : t("query.occupancy.diffExpand")}
              </span>
            )}
          </button>
          {diffsOpen && reconcileDiffs.length > 0 && (
            <div className="px-1.5 pb-1.5 space-y-1 border-t border-[var(--accent-orange)]/25 max-h-[160px] overflow-auto">
              {reconcileDiffs.map((diff, idx) => {
                const key = diff.diff_key || `${diff.kind || "d"}-${idx}`;
                const busy = diffBusyKey === key;
                const hasPlans = Array.isArray(diff.plan_ids) && diff.plan_ids.length > 0;
                const hasJobs = Array.isArray(diff.job_ids) && diff.job_ids.length > 0;
                return (
                  <div
                    key={key}
                    className="p-1.5 rounded-[2px] bg-[var(--bg-dark)]/50 border border-[var(--border)]/60 space-y-1"
                  >
                    <div className="text-[10px] text-[var(--text-primary)] leading-snug">
                      {diff.message || diff.title || diff.product_name || diff.kind}
                    </div>
                    <div className="flex flex-wrap items-center gap-1">
                      {diff.kind === "pending_started_in_game" && hasPlans && hasJobs ? (
                        <RhineButton
                          size="compact"
                          variant="soft"
                          disabled={busy}
                          onClick={() => void handleDiffAction("bind_start", diff, key)}
                        >
                          {t("query.occupancy.diffActionBindStart")}
                        </RhineButton>
                      ) : diff.kind === "runs_mismatch" && hasPlans ? (
                        <RhineButton
                          size="compact"
                          variant="soft"
                          disabled={busy}
                          onClick={() => void handleDiffAction("calibrate", diff, key)}
                        >
                          {t("query.occupancy.diffActionCalibrate")}
                        </RhineButton>
                      ) : (
                        <RhineButton
                          size="compact"
                          disabled={busy}
                          onClick={() => void handleDiffAction("dedup", diff, key)}
                        >
                          {t("query.occupancy.diffActionBind")}
                        </RhineButton>
                      )}
                      {hasPlans && diff.kind !== "pending_started_in_game" && diff.kind !== "runs_mismatch" && (
                        <RhineButton
                          size="compact"
                          disabled={busy}
                          onClick={() => void handleDiffAction("confirm", diff, key)}
                        >
                          {t("query.occupancy.diffActionSync")}
                        </RhineButton>
                      )}
                      {hasJobs && !hasPlans && (
                        <RhineButton
                          size="compact"
                          disabled={busy}
                          onClick={() => void handleDiffAction("claim", diff, key)}
                        >
                          {t("query.occupancy.diffActionClaim")}
                        </RhineButton>
                      )}
                      <RhineButton
                        size="compact"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void handleDiffAction("ignore", diff, key)}
                      >
                        {t("query.occupancy.diffActionIgnore")}
                      </RhineButton>
                      {setNav && (
                        <button
                          type="button"
                          onClick={() => setNav("industry")}
                          className="ml-auto text-[10px] text-[var(--accent-cyan)] hover:underline cursor-pointer bg-transparent border-0"
                        >
                          {t("query.occupancy.diffGoIndustry")}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      <div className="flex-1 min-h-0 overflow-auto space-y-1.5 pr-0.5">
        {error ? (
          <div className="py-4 text-center text-[11px] text-[var(--accent-red)]">{error}</div>
        ) : loading && groups.length === 0 ? (
          <div className="py-4 text-center text-[11px] text-[var(--text-secondary)]">
            {t("query.occupancy.loadingEsi")}
          </div>
        ) : filtered.length === 0 ? (
          <div className="py-4 text-center text-[11px] text-[var(--text-secondary)]">
            {t("query.occupancy.emptyUnified")}
          </div>
        ) : (
          filtered.map((g) => {
            const expanded = expandedKeys.has(g.group_key);
            const hasReady = g.ready_count > 0;
            const pct = Math.max(0, Math.min(100, Number(g.progress_pct || 0)));
            const isBusy = busyKey === g.group_key;
            return (
              <div
                key={g.group_key}
                className={`rounded-[2px] border text-[10px] ${
                  hasReady
                    ? "bg-[var(--accent-orange)]/10 border-[var(--accent-orange)]/45"
                    : "bg-[var(--bg-dark)]/35 border-[var(--border)]/60"
                }`}
              >
                <button
                  type="button"
                  onClick={() => toggleExpand(g.group_key)}
                  aria-expanded={expanded}
                  className="w-full p-1.5 text-left space-y-1 cursor-pointer"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="inline-flex items-center gap-1 font-medium text-[var(--text-primary)] text-[11px] truncate" title={g.product_name}>
                      <RhineIcon name={expanded ? "caret-down" : "caret-right"} size={12} className="text-[var(--text-secondary)]" />
                      <span className="truncate">{g.product_name}</span>
                    </span>
                    <span className="shrink-0 text-[11px] text-[var(--text-secondary)] tabular-nums flex items-center gap-1">
                      {(g.bound_esi_runs ?? 0) > 0 && (g.planned_total_runs ?? 0) > 0 && (g.runs_delta ?? 0) !== 0 && (
                        <span
                          className={`px-1 rounded-[2px] border ${
                            (g.runs_delta ?? 0) < 0
                              ? "bg-[var(--accent-yellow)]/15 text-[var(--accent-yellow)] border-[var(--accent-yellow)]/40"
                              : "bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)] border-[var(--accent-cyan)]/40"
                          }`}
                        >
                          {(g.runs_delta ?? 0) < 0
                            ? t("query.occupancy.runsDeltaShort", {
                                esi: g.bound_esi_runs,
                                planned: g.planned_total_runs,
                              })
                            : t("query.occupancy.runsDeltaOver", {
                                esi: g.bound_esi_runs,
                                planned: g.planned_total_runs,
                                delta: g.runs_delta,
                              })}
                        </span>
                      )}
                      {(g.duplicate_local_count ?? 0) > 0 && (
                        <span className="px-1 rounded-[2px] bg-[var(--accent-yellow)]/15 text-[var(--accent-yellow)] border border-[var(--accent-yellow)]/40">
                          {t("query.occupancy.dupLocalBadge", { count: g.duplicate_local_count })}
                        </span>
                      )}
                      {g.activity_label}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-1 text-[var(--text-secondary)] tabular-nums">
                    <span>
                      {t("query.occupancy.summaryCompact", { lines: g.line_count, runs: g.total_runs })}
                    </span>
                    <span>
                      {hasReady
                        ? t("query.occupancy.statusReady")
                        : g.earliest_remaining_text || t("query.occupancy.statusPlanned")}
                    </span>
                  </div>
                  <div className="h-[4px] bg-[var(--bg-hover)]/60 rounded-[1px] overflow-hidden">
                    <div
                      className="h-full"
                      style={{
                        width: `${pct}%`,
                        background: hasReady ? "var(--accent-orange)" : "var(--primary)",
                      }}
                    />
                  </div>
                </button>

                {expanded && (
                  <div className="px-1.5 pb-1.5 pt-1 border-t border-[var(--border)]/50 space-y-1">
                    <div className="flex items-center gap-1 flex-wrap">
                      {g.action_needed === "claim_plan" && !g.is_other_member && (
                        <RhineButton
                          size="compact"
                          variant="soft"
                          disabled={isBusy}
                          onClick={() => void handleClaimPlan(g)}
                        >
                          {t("query.occupancy.claimPlan")}
                        </RhineButton>
                      )}
                      {g.action_needed === "confirm_complete" && (
                        <RhineButton
                          size="compact"
                          variant="soft"
                          disabled={isBusy}
                          onClick={() => void handleConfirmComplete(g)}
                        >
                          {t("query.occupancy.confirmComplete")}
                        </RhineButton>
                      )}
                    </div>
                    {g.items.map((it, idx) => (
                      <div
                        key={it.job_id ?? `plan-${it.plan_id ?? idx}`}
                        className="flex items-center justify-between gap-1 text-[11px] text-[var(--text-secondary)]"
                      >
                        <span className="truncate">
                          [{it.source === "corp" ? t("query.occupancy.sourceCorp") : it.source === "personal" ? t("query.occupancy.sourcePersonal") : t("query.occupancy.sourceLocal")}]{" "}
                          {it.owner || "—"} · ×{it.runs}
                        </span>
                        <span className="flex items-center gap-1 shrink-0 tabular-nums">
                          <span>{it.remaining_text || `${it.progress_pct.toFixed(0)}%`}</span>
                          {it.kind === "esi_job" && it.job_id && it.plan_id && (
                            <button
                              type="button"
                              disabled={unbindBusyJobId === Number(it.job_id)}
                              onClick={() => void handleUnbind(Number(it.job_id))}
                              className="text-[var(--accent-red)] hover:underline cursor-pointer disabled:opacity-40"
                            >
                              {t("query.occupancy.unbind")}
                            </button>
                          )}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
