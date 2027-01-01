/**
 * 工业制造页 ESI 实盘产线双轨对账栏：展示个人/军团在制与可交付作业及对账差异，不静默修改本地计划。
 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";

export interface EsiJobItem {
  job_id?: number;
  source?: "personal" | "corp" | string;
  source_label?: string;
  character_id?: number;
  character_name?: string;
  installer_id?: number;
  installer_name?: string;
  corporation_id?: number | null;
  activity_id?: number;
  activity_label?: string;
  blueprint_name?: string;
  product_name?: string;
  blueprint_type_id?: number;
  product_type_id?: number;
  runs?: number;
  status?: string;
  is_mine?: boolean;
  progress_pct?: number;
  remaining_seconds?: number;
  remaining_text?: string;
  start_date?: string;
  end_date?: string;
}

export interface EsiReconcileDiff {
  kind?: string;
  severity?: "error" | "warning" | "info" | string;
  message?: string;
  title?: string;
  detail?: string;
  job_id?: number;
  plan_id?: number;
  product_name?: string;
  char_name?: string;
}

export interface EsiJobsSummary {
  total: number;
  personal: number;
  corp: number;
  ready: number;
  active: number;
}

export interface EsiJobsResp {
  ok: boolean;
  jobs: EsiJobItem[];
  summary: EsiJobsSummary;
  reconcile_diffs: EsiReconcileDiff[];
  error?: string;
}

type ScopeFilter = "all" | "personal" | "corp";

interface EsiJobsReconcileBarProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  data: EsiJobsResp | null;
  onRefresh: () => void;
  onClose: () => void;
}

function isCorpJob(job: EsiJobItem): boolean {
  return String(job.source || "").toLowerCase() === "corp";
}

function isReadyJob(job: EsiJobItem): boolean {
  return String(job.status || "").toLowerCase() === "ready";
}

function formatDiffText(diff: EsiReconcileDiff, fallbackHead: string): { head: string; body: string } {
  const head = diff.title || diff.product_name || diff.kind || fallbackHead;
  const body = diff.message || diff.detail || "";
  return { head, body };
}

export const EsiJobsReconcileBar: React.FC<EsiJobsReconcileBarProps> = ({
  open,
  loading,
  error,
  data,
  onRefresh,
  onClose,
}) => {
  const { t } = useTranslation();
  const [scopeFilter, setScopeFilter] = useState<ScopeFilter>("all");
  const [showOthers, setShowOthers] = useState(false);

  const summary = data?.summary ?? { total: 0, personal: 0, corp: 0, ready: 0, active: 0 };
  const diffs = data?.reconcile_diffs ?? [];

  const otherCorpCount = useMemo(
    () => (data?.jobs ?? []).filter((j) => j.is_mine === false).length,
    [data]
  );

  const filteredJobs = useMemo(() => {
    const jobs = (data?.jobs ?? []).filter((j) => showOthers || j.is_mine !== false);
    if (scopeFilter === "personal") return jobs.filter((j) => !isCorpJob(j));
    if (scopeFilter === "corp") return jobs.filter((j) => isCorpJob(j));
    return jobs;
  }, [data, scopeFilter, showOthers]);

  if (!open) return null;

  return (
    <div className="shrink-0 mx-2 mb-1.5 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
      {/* 头部汇总与筛选 */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/70 bg-[var(--bg-surface-light)]/50">
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          <span className="font-semibold text-[var(--text-bright)]">{t("industry.esiReconcile.title")}</span>
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            {t("industry.esiReconcile.summary", { total: summary.total, personal: summary.personal, corp: summary.corp, active: summary.active })}
          </span>
          {summary.ready > 0 && (
            <RhineBadge tone="yellow">{t("industry.esiReconcile.readyBadge", { count: summary.ready })}</RhineBadge>
          )}
          {diffs.length > 0 ? (
            <RhineBadge tone="red">{t("industry.esiReconcile.diffBadge", { count: diffs.length })}</RhineBadge>
          ) : (
            data && <RhineBadge tone="green">{t("industry.esiReconcile.noDiffBadge")}</RhineBadge>
          )}
          <span className="text-[10px] text-[var(--text-secondary)]">
            {t("industry.esiReconcile.readOnlyHint")}
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <div className="inline-flex items-center rounded-[2px] border border-[var(--border)] overflow-hidden bg-[var(--bg-dark)]/40">
            {(
              [
                ["all", t("industry.esiReconcile.filterAll", { count: summary.total })],
                ["personal", t("industry.esiReconcile.filterPersonal", { count: summary.personal })],
                ["corp", t("industry.esiReconcile.filterCorp", { count: summary.corp })],
              ] as const
            ).map(([k, label]) => {
              const active = scopeFilter === k;
              return (
                <button
                  key={k}
                  type="button"
                  onClick={() => setScopeFilter(k)}
                  className={`px-2 py-0.5 text-[11px] cursor-pointer transition-colors ${
                    active
                      ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>
          {otherCorpCount > 0 && (
            <RhineButton
              size="compact"
              variant={showOthers ? "soft" : "ghost"}
              onClick={() => setShowOthers((v) => !v)}
            >
              {showOthers
                ? t("industry.esiReconcile.hideOthers", { count: otherCorpCount })
                : t("industry.esiReconcile.showOthers", { count: otherCorpCount })}
            </RhineButton>
          )}
          <RhineButton size="compact" disabled={loading} onClick={onRefresh}>
            {loading ? t("industry.esiReconcile.syncing") : t("industry.esiReconcile.refresh")}
          </RhineButton>
          <RhineButton size="compact" onClick={onClose}>
            {t("industry.esiReconcile.collapse")}
          </RhineButton>
        </div>
      </div>

      {/* 差异高亮提示区 */}
      {diffs.length > 0 && (
        <div className="px-3 py-2 bg-[var(--accent-red)]/10 border-b border-[var(--accent-red)]/35 space-y-1 max-h-[110px] overflow-auto">
          <div className="text-[11px] font-semibold text-[var(--accent-red)]">
            {t("industry.esiReconcile.diffDetected", { count: diffs.length })}
          </div>
          {diffs.map((diff, idx) => {
            const { head, body } = formatDiffText(diff, t("industry.esiReconcile.diffFallback"));
            const isWarn = diff.severity === "warning";
            return (
              <div
                key={`${diff.job_id ?? diff.plan_id ?? "d"}-${idx}`}
                className="flex items-start gap-2 text-[11px] leading-snug"
              >
                <span
                  className={`mt-[5px] w-1.5 h-1.5 rounded-full shrink-0 ${
                    isWarn ? "bg-[var(--accent-orange)]" : "bg-[var(--accent-red)]"
                  }`}
                />
                <div className="min-w-0">
                  <span
                    className={`font-medium mr-1.5 ${
                      isWarn ? "text-[var(--accent-orange)]" : "text-[var(--accent-red)]"
                    }`}
                  >
                    {head}
                  </span>
                  {body && <span className="text-[var(--text-primary)]">{body}</span>}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* 作业列表 */}
      <div className="max-h-[210px] overflow-auto p-2">
        {error ? (
          <div className="py-4 text-center text-[11px] text-[var(--accent-red)]">
            {t("industry.esiReconcile.fetchError", { error })}
          </div>
        ) : loading && !data ? (
          <div className="py-4 text-center text-[11px] text-[var(--text-secondary)]">
            {t("industry.esiReconcile.loading")}
          </div>
        ) : filteredJobs.length === 0 ? (
          <div className="py-4 text-center text-[11px] text-[var(--text-secondary)]">
            {t("industry.esiReconcile.empty")}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-1.5">
            {filteredJobs.map((job, idx) => {
              const corp = isCorpJob(job);
              const ready = isReadyJob(job);
              const pct = Math.max(0, Math.min(100, Number(job.progress_pct ?? (ready ? 100 : 0))));
              const title = job.product_name || job.blueprint_name || t("industry.esiReconcile.jobFallback", { id: job.job_id ?? idx });
              const owner = corp
                ? job.installer_name || job.character_name || t("industry.esiReconcile.scopeCorp")
                : job.character_name || t("industry.esiReconcile.personalChar");
              const actLabel = job.activity_label || "";
              return (
                <div
                  key={job.job_id ?? `${title}-${idx}`}
                  className={`p-2 rounded-[2px] border text-[11px] space-y-1 ${
                    ready
                      ? "bg-[var(--accent-orange)]/10 border-[var(--accent-orange)]/50"
                      : "bg-[var(--bg-dark)]/40 border-[var(--border)]/70"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="font-medium text-[var(--text-bright)] truncate" title={title}>
                      {title}
                    </span>
                    <div className="flex items-center gap-1 shrink-0">
                      <span
                        className={`px-1 py-0 rounded-[2px] text-[10px] border ${
                          corp
                            ? "border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10"
                            : "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]"
                        }`}
                      >
                        {corp ? t("industry.esiReconcile.scopeCorp") : t("industry.esiReconcile.scopePersonal")}
                      </span>
                      {ready && (
                        <span className="px-1 py-0 rounded-[2px] text-[10px] border border-[var(--accent-orange)]/60 text-[var(--accent-orange)] bg-[var(--accent-orange)]/15 font-medium">
                          {t("industry.esiReconcile.ready")}
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2 text-[10px] text-[var(--text-secondary)]">
                    <span className="truncate">
                      {owner}
                      {actLabel ? ` · ${actLabel}` : ""}
                      {job.runs ? ` · ${t("industry.esiReconcile.runs", { count: job.runs })}` : ""}
                    </span>
                    <span className="shrink-0 tabular-nums">
                      {ready ? t("industry.esiReconcile.completed") : job.remaining_text || `${pct.toFixed(0)}%`}
                    </span>
                  </div>
                  <div className="h-[5px] w-full bg-[var(--bg-hover)]/60 rounded-[1px] overflow-hidden">
                    <div
                      className="h-full transition-all"
                      style={{
                        width: `${pct}%`,
                        background: ready ? "var(--accent-orange)" : "var(--primary)",
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
