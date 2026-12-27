/**
 * 工业制造页 ESI 实盘产线双轨对账栏：展示个人/军团在制与可交付作业及对账差异，不静默修改本地计划。
 */

import React, { useMemo, useState } from "react";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";

export interface EsiJobItem {
  job_id?: number;
  scope?: "personal" | "corp" | string;
  is_corp?: boolean;
  activity_name?: string;
  activity?: string;
  blueprint_name?: string;
  product_name?: string;
  blueprint_type_id?: number;
  product_type_id?: number;
  char_name?: string;
  installer_name?: string;
  corp_name?: string;
  runs?: number;
  status?: string;
  is_ready?: boolean;
  progress_pct?: number;
  remaining_text?: string;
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
  if (typeof job.is_corp === "boolean") return job.is_corp;
  return String(job.scope || "").toLowerCase() === "corp";
}

function isReadyJob(job: EsiJobItem): boolean {
  if (typeof job.is_ready === "boolean") return job.is_ready;
  const status = String(job.status || "").toLowerCase();
  if (status === "ready") return true;
  if (Number(job.progress_pct ?? 0) >= 100) return true;
  return false;
}

function formatDiffText(diff: EsiReconcileDiff): { head: string; body: string } {
  const head = diff.title || diff.product_name || diff.kind || "对账差异";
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
  const [scopeFilter, setScopeFilter] = useState<ScopeFilter>("all");

  const summary = data?.summary ?? { total: 0, personal: 0, corp: 0, ready: 0, active: 0 };
  const diffs = data?.reconcile_diffs ?? [];

  const filteredJobs = useMemo(() => {
    const jobs = data?.jobs ?? [];
    if (scopeFilter === "personal") return jobs.filter((j) => !isCorpJob(j));
    if (scopeFilter === "corp") return jobs.filter((j) => isCorpJob(j));
    return jobs;
  }, [data, scopeFilter]);

  if (!open) return null;

  return (
    <div className="shrink-0 mx-2 mb-1.5 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
      {/* 头部汇总与筛选 */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/70 bg-[var(--bg-surface-light)]/50">
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          <span className="font-semibold text-[var(--text-bright)]">ESI 实盘产线对账</span>
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            共 {summary.total} 条（个人 {summary.personal} · 军团 {summary.corp} · 在制 {summary.active}）
          </span>
          {summary.ready > 0 && (
            <RhineBadge tone="yellow">可交付 {summary.ready}</RhineBadge>
          )}
          {diffs.length > 0 ? (
            <RhineBadge tone="red">差异 {diffs.length}</RhineBadge>
          ) : (
            data && <RhineBadge tone="green">无差异</RhineBadge>
          )}
          <span className="text-[10px] text-[var(--text-secondary)]">
            仅对账展示，不会自动修改本地计划
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <div className="inline-flex items-center rounded-[2px] border border-[var(--border)] overflow-hidden bg-[var(--bg-dark)]/40">
            {(
              [
                ["all", `全部 (${summary.total})`],
                ["personal", `个人 (${summary.personal})`],
                ["corp", `军团 (${summary.corp})`],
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
          <RhineButton size="compact" disabled={loading} onClick={onRefresh}>
            {loading ? "同步中…" : "刷新"}
          </RhineButton>
          <RhineButton size="compact" onClick={onClose}>
            收起
          </RhineButton>
        </div>
      </div>

      {/* 差异高亮提示区 */}
      {diffs.length > 0 && (
        <div className="px-3 py-2 bg-[var(--accent-red)]/10 border-b border-[var(--accent-red)]/35 space-y-1 max-h-[110px] overflow-auto">
          <div className="text-[11px] font-semibold text-[var(--accent-red)]">
            检测到 {diffs.length} 项双轨对账差异
          </div>
          {diffs.map((diff, idx) => {
            const { head, body } = formatDiffText(diff);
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
            拉取 ESI 实盘产线失败：{error}
          </div>
        ) : loading && !data ? (
          <div className="py-4 text-center text-[11px] text-[var(--text-secondary)]">
            正在拉取个人与军团 ESI 作业…
          </div>
        ) : filteredJobs.length === 0 ? (
          <div className="py-4 text-center text-[11px] text-[var(--text-secondary)]">
            当前筛选下暂无 ESI 在制或可交付作业
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-1.5">
            {filteredJobs.map((job, idx) => {
              const corp = isCorpJob(job);
              const ready = isReadyJob(job);
              const pct = Math.max(0, Math.min(100, Number(job.progress_pct ?? (ready ? 100 : 0))));
              const title = job.product_name || job.blueprint_name || `作业 #${job.job_id ?? idx}`;
              const owner = corp
                ? job.corp_name || job.installer_name || job.char_name || "军团"
                : job.char_name || job.installer_name || "个人角色";
              const actLabel = job.activity_name || job.activity || "";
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
                        {corp ? "军团" : "个人"}
                      </span>
                      {ready && (
                        <span className="px-1 py-0 rounded-[2px] text-[10px] border border-[var(--accent-orange)]/60 text-[var(--accent-orange)] bg-[var(--accent-orange)]/15 font-medium">
                          可交付
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2 text-[10px] text-[var(--text-secondary)]">
                    <span className="truncate">
                      {owner}
                      {actLabel ? ` · ${actLabel}` : ""}
                      {job.runs ? ` · ${job.runs}轮` : ""}
                    </span>
                    <span className="shrink-0 tabular-nums">
                      {ready ? "已完成" : job.remaining_text || `${pct.toFixed(0)}%`}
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
