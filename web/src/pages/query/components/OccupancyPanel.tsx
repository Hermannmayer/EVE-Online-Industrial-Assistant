/** 看板左栏，展示产线容量汇总（本地计划 / ESI 实盘切换）、按角色区分的产线槽位与技能训练队列摘要。 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { RhineBadge, RhineCard } from "../../../components/ui/RhineControls";
import type { NavKey } from "../../../theme/tokens";
import { tokenToCssColor } from "../format";
import type { DashboardResp } from "../types";

export interface OccupancyPanelProps {
  dashboard: DashboardResp | null;
  setNav?: (nav: NavKey) => void;
}

interface EsiJobItem {
  job_id?: number;
  scope?: string;
  is_corp?: boolean;
  product_name?: string;
  blueprint_name?: string;
  char_name?: string;
  installer_name?: string;
  corp_name?: string;
  runs?: number;
  status?: string;
  is_ready?: boolean;
  progress_pct?: number;
  remaining_text?: string;
}

interface EsiJobsSummary {
  total: number;
  personal: number;
  corp: number;
  ready: number;
  active: number;
}

interface EsiJobsResp {
  ok: boolean;
  jobs: EsiJobItem[];
  summary: EsiJobsSummary;
  reconcile_diffs: Array<{
    title?: string;
    message?: string;
    detail?: string;
    severity?: string;
    kind?: string;
  }>;
}

interface SkillQueueItem {
  char_id: number;
  char_name: string;
  training: boolean;
  skill_name: string;
  finished_level: number;
  finish_date?: string;
  progress_pct?: number;
  remaining_text?: string;
  queue_count?: number;
}

interface SkillQueueResp {
  ok: boolean;
  items: SkillQueueItem[];
}

export const OccupancyPanel: React.FC<OccupancyPanelProps> = ({ dashboard, setNav }) => {
  const { t } = useTranslation();
  const [mode, setMode] = useState<"local" | "esi">("local");
  const [esiData, setEsiData] = useState<EsiJobsResp | null>(null);
  const [esiLoading, setEsiLoading] = useState(false);
  const [esiError, setEsiError] = useState<string | null>(null);
  const [skillItems, setSkillItems] = useState<SkillQueueItem[]>([]);
  const [skillLoaded, setSkillLoaded] = useState(false);

  const occBlocks = dashboard?.occupancy?.by_char ?? [];
  const summaryText = dashboard?.occupancy?.summary || t("query.occupancy.loading");

  const handleOpenIndustry = () => {
    setNav?.("industry");
  };

  const fetchEsiJobs = useCallback(async () => {
    setEsiLoading(true);
    setEsiError(null);
    try {
      const res = await apiGet<EsiJobsResp>("/api/industry/esi-jobs?scope=all");
      if (res && res.ok !== false) {
        setEsiData(res);
      } else {
        setEsiError("无法读取 ESI 实盘产线");
      }
    } catch (err) {
      setEsiError(String(err));
    } finally {
      setEsiLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    apiGet<EsiJobsResp>("/api/industry/esi-jobs?scope=all")
      .then((res) => {
        if (!cancelled && res && res.ok !== false) setEsiData(res);
      })
      .catch(() => {
        // 静默预取差异角标，切换至 ESI 实盘时再显示错误提示
      });
    apiGet<SkillQueueResp>("/api/system/characters/skillqueue")
      .then((res) => {
        if (!cancelled && res && res.ok !== false) {
          setSkillItems(res.items || []);
        }
      })
      .catch(() => {
        // 静默降级
      })
      .finally(() => {
        if (!cancelled) setSkillLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSwitchMode = (next: "local" | "esi") => {
    setMode(next);
    if (next === "esi") {
      void fetchEsiJobs();
    }
  };

  const diffCount = esiData?.reconcile_diffs?.length ?? 0;
  const esiSummary = esiData?.summary ?? { total: 0, personal: 0, corp: 0, ready: 0, active: 0 };
  const stoppedCount = skillItems.filter((it) => !it.training).length;

  return (
    <RhineCard title={t("query.occupancy.title")} className="h-full mr-1" rhineFrame>
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        {/* 头部切换胶囊 */}
        <div className="flex items-center justify-between gap-1.5 shrink-0">
          <div className="inline-flex items-center rounded-[2px] border border-[var(--border)] overflow-hidden bg-[var(--bg-dark)]/40 shrink-0">
            <button
              type="button"
              onClick={() => handleSwitchMode("local")}
              className={`px-2 py-0.5 text-[10px] cursor-pointer transition-colors ${
                mode === "local"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              本地计划
            </button>
            <button
              type="button"
              onClick={() => handleSwitchMode("esi")}
              className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10px] cursor-pointer transition-colors ${
                mode === "esi"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              <span>ESI 实盘</span>
              {diffCount > 0 && (
                <span
                  className={`px-1 rounded-full text-[9px] leading-tight tabular-nums font-bold ${
                    mode === "esi"
                      ? "bg-[var(--accent-red)] text-white"
                      : "bg-[var(--accent-orange)] text-white"
                  }`}
                  title={`检测到 ${diffCount} 项本地与 ESI 对账差异`}
                >
                  {diffCount}
                </span>
              )}
            </button>
          </div>
          <RhineBadge tone={dashboard?.parquet_ready ? "green" : "yellow"}>
            {dashboard?.parquet_ready ? "Parquet" : "SQLite"}
          </RhineBadge>
        </div>

        {/* 摘要文字 */}
        <div className="flex items-center justify-between gap-1 shrink-0">
          {mode === "local" ? (
            <span className="text-[11px] text-[var(--text-secondary)] truncate" title={summaryText}>
              {summaryText}
            </span>
          ) : (
            <span className="text-[11px] text-[var(--text-secondary)] truncate tabular-nums">
              个人 {esiSummary.personal} · 军团 {esiSummary.corp} · 在制 {esiSummary.active}
              {esiSummary.ready > 0 ? ` · 可交付 ${esiSummary.ready}` : ""}
            </span>
          )}
        </div>

        {/* 主体列表 */}
        <div className="flex-1 min-h-0 overflow-auto space-y-2 pr-0.5">
          {mode === "local" ? (
            occBlocks.length === 0 ? (
              <div className="py-6 text-center text-[11px] text-[var(--text-secondary)]">
                {t("query.occupancy.empty")}
              </div>
            ) : (
              occBlocks.map((block) => (
                <div
                  key={block.name}
                  onClick={setNav ? handleOpenIndustry : undefined}
                  title={setNav ? `点击前往工业制造查看 ${block.name}` : undefined}
                  className={`pb-1.5 border-b border-[var(--border)]/60 space-y-1 rounded-[2px] px-1 -mx-1 transition-colors ${
                    setNav ? "cursor-pointer hover:bg-[var(--bg-hover)]/50" : ""
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span
                      className="text-[12px] font-semibold text-[var(--text-primary)] truncate"
                      title={block.name}
                    >
                      {block.name}
                    </span>
                    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] text-[10px] text-[var(--text-primary)] shrink-0">
                      <span
                        className="w-[3px] h-3 rounded-[1px]"
                        style={{ background: tokenToCssColor(block.statusToken) }}
                      />
                      {block.statusText}
                    </span>
                  </div>

                  {block.lines.map((line) => {
                    const lineColor = tokenToCssColor(line.color_token);
                    const readyText =
                      line.readyN > 0
                        ? t("query.occupancy.readyToDeliver", { count: line.readyN })
                        : "";
                    return (
                      <div
                        key={line.key}
                        title={line.detailText}
                        className="grid grid-cols-[7px_28px_1fr_36px_48px] items-center gap-1 text-[11px] h-[18px]"
                      >
                        <span
                          className="w-[7px] h-[7px] rounded-full"
                          style={{ background: lineColor }}
                        />
                        <span
                          className="text-[var(--text-primary)] truncate"
                          title={line.detailText || line.label}
                        >
                          {line.label}
                        </span>
                        <div className="h-[9px] bg-[var(--bg-hover)]/55 rounded-[2px] flex overflow-hidden gap-[1px]">
                          {(line.slots || []).map((slot) => {
                            let bg = "transparent";
                            if (slot.state === "ready") bg = "var(--accent-orange)";
                            else if (slot.state === "active") bg = lineColor;
                            else if (slot.state === "overflow") bg = "var(--accent-red)";
                            return (
                              <span
                                key={slot.index}
                                className="flex-1 h-full"
                                style={{ background: bg }}
                              />
                            );
                          })}
                        </div>
                        <span
                          className={`text-right tabular-nums ${
                            line.active > line.max ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                          }`}
                        >
                          {line.active}/{line.max}
                        </span>
                        {readyText ? (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleOpenIndustry();
                            }}
                            className={`text-right text-[10px] text-[var(--accent-orange)] tabular-nums truncate ${
                              setNav ? "cursor-pointer hover:underline" : ""
                            }`}
                            title={setNav ? `${readyText}（点击前往工业制造）` : readyText}
                          >
                            {readyText}
                          </button>
                        ) : (
                          <span className="text-right text-[10px] tabular-nums" />
                        )}
                      </div>
                    );
                  })}
                </div>
              ))
            )
          ) : (
            <div className="space-y-1.5">
              {diffCount > 0 && (
                <div
                  onClick={setNav ? handleOpenIndustry : undefined}
                  className={`px-2 py-1 rounded-[2px] bg-[var(--accent-orange)]/15 border border-[var(--accent-orange)]/50 text-[10px] text-[var(--accent-orange)] leading-snug ${
                    setNav ? "cursor-pointer hover:bg-[var(--accent-orange)]/20" : ""
                  }`}
                  title={setNav ? "点击前往工业制造展开双轨对账" : undefined}
                >
                  检测到 {diffCount} 项对账差异（点击前往工业制造核对）
                </div>
              )}
              {esiError ? (
                <div className="py-5 text-center text-[11px] text-[var(--accent-red)]">
                  {esiError}
                </div>
              ) : esiLoading && !esiData ? (
                <div className="py-5 text-center text-[11px] text-[var(--text-secondary)]">
                  正在拉取 ESI 实盘作业…
                </div>
              ) : !esiData?.jobs?.length ? (
                <div className="py-5 text-center text-[11px] text-[var(--text-secondary)]">
                  暂无个人或军团在制作业
                </div>
              ) : (
                esiData.jobs.map((job, idx) => {
                  const corp =
                    typeof job.is_corp === "boolean"
                      ? job.is_corp
                      : String(job.scope || "").toLowerCase() === "corp";
                  const ready =
                    typeof job.is_ready === "boolean"
                      ? job.is_ready
                      : String(job.status || "").toLowerCase() === "ready" ||
                        Number(job.progress_pct ?? 0) >= 100;
                  const pct = Math.max(0, Math.min(100, Number(job.progress_pct ?? (ready ? 100 : 0))));
                  const title = job.product_name || job.blueprint_name || `作业 #${job.job_id ?? idx}`;
                  const owner = corp
                    ? job.corp_name || job.installer_name || job.char_name || "军团"
                    : job.char_name || job.installer_name || "个人";
                  return (
                    <div
                      key={job.job_id ?? `${title}-${idx}`}
                      onClick={setNav ? handleOpenIndustry : undefined}
                      className={`p-1.5 rounded-[2px] border text-[10px] space-y-1 ${
                        ready
                          ? "bg-[var(--accent-orange)]/10 border-[var(--accent-orange)]/45"
                          : "bg-[var(--bg-dark)]/35 border-[var(--border)]/60"
                      } ${setNav ? "cursor-pointer hover:border-[var(--primary)]" : ""}`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-medium text-[var(--text-primary)] truncate" title={title}>
                          {title}
                        </span>
                        <span
                          className={`shrink-0 px-1 rounded-[2px] text-[9px] border ${
                            ready
                              ? "border-[var(--accent-orange)]/60 text-[var(--accent-orange)]"
                              : corp
                              ? "border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)]"
                              : "border-[var(--border)] text-[var(--text-secondary)]"
                          }`}
                        >
                          {ready ? "可交付" : corp ? "军团" : "个人"}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-1 text-[var(--text-secondary)]">
                        <span className="truncate">{owner}</span>
                        <span className="shrink-0 tabular-nums">
                          {ready ? "已完成" : job.remaining_text || `${pct.toFixed(0)}%`}
                        </span>
                      </div>
                      <div className="h-[4px] bg-[var(--bg-hover)]/60 rounded-[1px] overflow-hidden">
                        <div
                          className="h-full"
                          style={{
                            width: `${pct}%`,
                            background: ready ? "var(--accent-orange)" : "var(--primary)",
                          }}
                        />
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}
        </div>

        {/* 底部紧凑技能训练队列摘要条 */}
        {skillLoaded && skillItems.length > 0 && (
          <div className="shrink-0 pt-1.5 border-t border-[var(--border)] space-y-1">
            <div className="flex items-center justify-between gap-1 text-[10px]">
              <span className="font-semibold text-[var(--text-secondary)]">技能训练队列</span>
              {stoppedCount > 0 && (
                <span className="text-[var(--accent-red)] font-medium">
                  {stoppedCount} 个角色停训
                </span>
              )}
            </div>
            <div className="space-y-1 max-h-[68px] overflow-auto pr-0.5">
              {skillItems.slice(0, 3).map((sk) => {
                const pct = Math.max(0, Math.min(100, Number(sk.progress_pct ?? 0)));
                return (
                  <div
                    key={sk.char_id}
                    className={`px-1.5 py-1 rounded-[2px] border text-[10px] ${
                      sk.training
                        ? "bg-[var(--bg-dark)]/35 border-[var(--border)]/60"
                        : "bg-[var(--accent-red)]/10 border-[var(--accent-red)]/50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-[var(--text-primary)]" title={sk.char_name}>
                        {sk.char_name}
                      </span>
                      {sk.training ? (
                        <span className="shrink-0 text-[var(--text-secondary)] tabular-nums">
                          {sk.remaining_text || `${pct.toFixed(0)}%`}
                        </span>
                      ) : (
                        <span className="shrink-0 text-[var(--accent-red)] font-semibold">
                          停训
                        </span>
                      )}
                    </div>
                    {sk.training ? (
                      <div className="flex items-center justify-between gap-1 text-[9px] text-[var(--text-secondary)]">
                        <span className="truncate" title={sk.skill_name}>
                          {sk.skill_name} Lv.{sk.finished_level}
                        </span>
                        <span className="shrink-0 tabular-nums">{pct.toFixed(0)}%</span>
                      </div>
                    ) : (
                      <div className="text-[9px] text-[var(--accent-red)]/90">
                        当前无正在训练的技能
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </RhineCard>
  );
};
