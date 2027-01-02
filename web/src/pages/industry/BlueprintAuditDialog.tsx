/** 蓝图齐套检查弹窗：集中展示可自动补齐项与真正缺图项，支持一键绑齐、降线与改外购。 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { apiGet, apiSend } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { useShellStore } from "../../stores/useShellStore";

export interface BlueprintAuditItem {
  plan_id: number;
  product_name: string;
  bp_name: string;
  activity: string;
  is_child: boolean;
  group_number: number;
  parallels: number;
  runs: number;
  calculated_time: number;
  bound_count: number;
  need_count: number;
  short_count: number;
  max_production_limit?: number;
  total_runs_needed?: number;
  bound_runs?: number;
  missing_runs?: number;
  missing_full_copies?: number;
  avail_free_count: number;
  has_bpo: boolean;
  occupied_other_count: number;
  can_auto_fix: boolean;
  can_reduce_parallels: boolean;
  suggested_parallels: number;
}

export interface BlueprintAuditResp {
  total_plans: number;
  ready_count: number;
  auto_fixable_count: number;
  short_count: number;
  items: BlueprintAuditItem[];
}

function fmtDur(sec: number): string {
  if (!sec || sec <= 0) return "—";
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d > 0) return `${d}d${h}h`;
  if (h > 0) return `${h}h${m}m`;
  return `${Math.max(1, m)}m`;
}

export const BlueprintAuditDialog: React.FC<{
  open: boolean;
  motherPlanId?: number | null;
  motherPlanName?: string;
  onClearMotherFilter?: () => void;
  onOpenChange: (o: boolean) => void;
  onJumpToPlan: (planId: number) => void;
  onChanged: (msg?: string) => void;
  onError: (msg: string) => void;
}> = ({ open, motherPlanId, motherPlanName, onClearMotherFilter, onOpenChange, onJumpToPlan, onChanged, onError }) => {
  const { t } = useTranslation();
  const [data, setData] = useState<BlueprintAuditResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [autoBinding, setAutoBinding] = useState(false);

  const loadAudit = useCallback(async () => {
    setLoading(true);
    try {
      const qs = motherPlanId && motherPlanId > 0 ? `?mother_plan_id=${motherPlanId}` : "";
      const resp = await apiGet<BlueprintAuditResp>(`/api/industry/plans/blueprint-audit${qs}`);
      setData(resp);
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  }, [motherPlanId, onError]);

  useEffect(() => {
    if (open) void loadAudit();
  }, [open, loadAudit]);

  const handleAutoBindAll = async () => {
    setAutoBinding(true);
    try {
      const resp = await apiSend<{ ok: boolean; bound_plans: number }>("POST", "/api/industry/plans/auto-bind-all");
      await loadAudit();
      onChanged(t("industry.audit.autoBound", { count: resp.bound_plans ?? 0 }));
    } catch (err) {
      onError(String(err));
    } finally {
      setAutoBinding(false);
    }
  };

  const handleReduceParallels = async (item: BlueprintAuditItem) => {
    setBusyId(item.plan_id);
    try {
      await apiSend("POST", `/api/industry/plans/${item.plan_id}/schedule-lines`, {
        mode: "manual",
        parallels: item.suggested_parallels,
        auto_bind: true,
      });
      await loadAudit();
      onChanged(
        t("industry.audit.reduced", {
          name: item.product_name,
          count: item.suggested_parallels,
        })
      );
    } catch (err) {
      onError(String(err));
    } finally {
      setBusyId(null);
    }
  };

  const handleOutsourceChild = async (item: BlueprintAuditItem) => {
    const ok = await useShellStore.getState().openConfirm({
      title: t("industry.audit.outsourceConfirmTitle"),
      message: t("industry.audit.outsourceConfirmMsg", { name: item.product_name }),
      danger: true,
    });
    if (!ok) return;
    setBusyId(item.plan_id);
    try {
      await apiSend("DELETE", `/api/industry/plans/${item.plan_id}`);
      await loadAudit();
      onChanged(t("industry.audit.outsourced", { name: item.product_name }));
    } catch (err) {
      onError(String(err));
    } finally {
      setBusyId(null);
    }
  };

  const autoFixItems = (data?.items ?? []).filter((x) => x.can_auto_fix);
  const realShortItems = (data?.items ?? []).filter((x) => !x.can_auto_fix);

  const renderRow = (item: BlueprintAuditItem) => (
    <div
      key={item.plan_id}
      className="flex items-center justify-between gap-2 px-2.5 py-2 border-b border-[var(--border)]/40 last:border-b-0 text-[12px] hover:bg-[var(--bg-surface-light)]/50"
    >
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5 min-w-0">
          <RhineBadge tone={item.is_child ? "cyan" : "primary"}>
            {item.is_child ? t("industry.workbench.childBadge") : t("industry.audit.parentBadge")}
          </RhineBadge>
          <span className="truncate font-medium text-[var(--text-primary)]" title={item.product_name}>
            {item.product_name}
          </span>
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums shrink-0">
            {t("industry.common.linesRunsWithDuration", {
              lines: item.parallels,
              runs: item.runs,
              duration: fmtDur(item.calculated_time),
            })}
          </span>
        </div>
        <div className="flex items-center gap-2 mt-0.5 text-[11px] text-[var(--text-secondary)]">
          <span className="truncate" title={item.bp_name}>{item.bp_name}</span>
          <span className="tabular-nums shrink-0 text-[var(--accent-red)]">
            {t("industry.audit.boundProgress", { bound: item.bound_count, need: item.need_count })}
            {item.total_runs_needed
              ? ` · ${t("industry.audit.missingRuns", {
                  missing: item.missing_runs ?? 0,
                  total: item.total_runs_needed,
                })}`
              : ""}
            {item.max_production_limit && item.max_production_limit > 0
              ? ` (${t("industry.audit.limit", { count: item.max_production_limit })}${
                  item.missing_full_copies
                    ? ` · ${t("industry.audit.approxCopies", { count: item.missing_full_copies })}`
                    : ""
                })`
              : ""}
          </span>
          <span className="tabular-nums shrink-0">
            {t("industry.audit.free", {
              value: item.has_bpo ? t("industry.audit.originalBp") : item.avail_free_count,
            })}
            {item.occupied_other_count > 0
              ? ` · ${t("industry.audit.occupied", { count: item.occupied_other_count })}`
              : ""}
          </span>
        </div>
      </div>
      <div className="flex items-center gap-1 shrink-0">
        {item.can_reduce_parallels && (
          <RhineButton
            size="compact"
            disabled={busyId === item.plan_id}
            onClick={() => void handleReduceParallels(item)}
          >
            {t("industry.audit.reduceToLines", { count: item.suggested_parallels })}
          </RhineButton>
        )}
        {item.is_child && (
          <RhineButton
            size="compact"
            disabled={busyId === item.plan_id}
            onClick={() => void handleOutsourceChild(item)}
          >
            {t("industry.audit.outsource")}
          </RhineButton>
        )}
        <RhineButton
          size="compact"
          onClick={() => {
            onOpenChange(false);
            onJumpToPlan(item.plan_id);
          }}
        >
          {t("industry.audit.selectBlueprint")}
        </RhineButton>
        <RhineButton
          size="compact"
          onClick={() => {
            void copyToClipboard(item.bp_name || item.product_name);
            onChanged(t("industry.audit.copied", { name: item.bp_name || item.product_name }));
          }}
        >
          {t("industry.common.copy")}
        </RhineButton>
      </div>
    </div>
  );

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("industry.audit.title")}
      subtitle={t("industry.audit.subtitle")}
      width={780}
      footer={
        <>
          <RhineButton onClick={() => void loadAudit()} disabled={loading}>
            {t("industry.audit.refresh")}
          </RhineButton>
          <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
            {t("industry.common.close")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        {motherPlanId && motherPlanId > 0 && (
          <div className="flex items-center justify-between px-2.5 py-1.5 rounded-[2px] border border-[var(--primary)]/40 bg-[var(--primary)]/10 text-[11px]">
            <span>
              {t("industry.audit.motherFilter", { name: motherPlanName || `#${motherPlanId}` })}
            </span>
            {onClearMotherFilter && (
              <RhineButton size="compact" onClick={onClearMotherFilter}>
                {t("industry.audit.viewAll")}
              </RhineButton>
            )}
          </div>
        )}
        <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]">
          <div className="flex items-center gap-3 tabular-nums">
            <span>{t("industry.audit.pendingCount", { count: data?.total_plans ?? 0 })}</span>
            <span className="text-[var(--accent-green)]">{t("industry.audit.readyCount", { count: data?.ready_count ?? 0 })}</span>
            <span className="text-[var(--accent-yellow)]">{t("industry.audit.autoFixable", { count: data?.auto_fixable_count ?? 0 })}</span>
            <span className="text-[var(--accent-red)]">{t("industry.audit.realShort", { count: realShortItems.length })}</span>
          </div>
          <RhineButton
            variant="primary"
            size="compact"
            disabled={autoBinding || (data?.auto_fixable_count ?? 0) === 0}
            onClick={() => void handleAutoBindAll()}
          >
            {autoBinding
              ? t("industry.audit.binding")
              : autoFixItems.length > 0
              ? t("industry.audit.bindAllCount", { count: autoFixItems.length })
              : t("industry.audit.bindAll")}
          </RhineButton>
        </div>

        {loading && !data ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">{t("industry.audit.scanning")}</div>
        ) : (data?.items.length ?? 0) === 0 ? (
          <div className="py-10 text-center text-[var(--accent-green)] border border-dashed border-[var(--border)] rounded-[2px]">
            {t("industry.audit.allReady")}
          </div>
        ) : (
          <div className="max-h-[56vh] overflow-auto space-y-3">
            {autoFixItems.length > 0 && (
              <div className="border border-[var(--accent-yellow)]/40 rounded-[2px] overflow-hidden">
                <div className="px-2.5 py-1 bg-[var(--accent-yellow)]/10 text-[11px] font-medium text-[var(--accent-yellow)]">
                  {t("industry.audit.autoFixGroup", { count: autoFixItems.length })}
                </div>
                {autoFixItems.map(renderRow)}
              </div>
            )}
            {realShortItems.length > 0 && (
              <div className="border border-[var(--accent-red)]/40 rounded-[2px] overflow-hidden">
                <div className="px-2.5 py-1 bg-[var(--accent-red)]/10 text-[11px] font-medium text-[var(--accent-red)]">
                  {t("industry.audit.realShortGroup", { count: realShortItems.length })}
                </div>
                {realShortItems.map(renderRow)}
              </div>
            )}
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
