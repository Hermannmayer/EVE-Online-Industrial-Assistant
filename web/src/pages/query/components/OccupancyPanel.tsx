/** 看板左栏：融合本地规划与 ESI 实盘产线列表、角色槽位摘要与技能训练队列摘要。 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { RhineBadge, RhineCard } from "../../../components/ui/RhineControls";
import type { NavKey } from "../../../theme/tokens";
import { tokenToCssColor } from "../format";
import type { DashboardResp } from "../types";
import {
  UnifiedLinesPanel,
  type CorpInstallerItem,
  type EsiReconcileDiffItem,
  type OwnershipConfig,
  type UnifiedLineGroup,
} from "./UnifiedLinesPanel";

export interface OccupancyPanelProps {
  dashboard: DashboardResp | null;
  setNav?: (nav: NavKey) => void;
}

interface EsiJobsResp {
  ok: boolean;
  unified_groups?: UnifiedLineGroup[];
  ownership_config?: OwnershipConfig;
  installers?: CorpInstallerItem[];
  reconcile_diffs?: EsiReconcileDiffItem[];
}

interface SkillQueueItem {
  character_id?: number;
  character_name?: string;
  char_id?: number;
  char_name?: string;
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
  const [esiData, setEsiData] = useState<EsiJobsResp | null>(null);
  const [esiLoading, setEsiLoading] = useState(false);
  const [esiError, setEsiError] = useState<string | null>(null);
  const [showCapacity, setShowCapacity] = useState(false);
  const [skillItems, setSkillItems] = useState<SkillQueueItem[]>([]);
  const [skillLoaded, setSkillLoaded] = useState(false);

  const occBlocks = dashboard?.occupancy?.by_char ?? [];
  const summaryText = dashboard?.occupancy?.summary || t("query.occupancy.loading");

  const fetchUnifiedJobs = useCallback(
    async (forceFresh = false) => {
      setEsiLoading(true);
      setEsiError(null);
      try {
        const res = await fetchCached(
          ["industry", "esi-jobs", "all"],
          () => apiGet<EsiJobsResp>("/api/industry/esi-jobs?scope=all"),
          STALE_TIME.PLANS,
          forceFresh
        );
        if (res && (res.ok !== false || Array.isArray(res.unified_groups))) {
          setEsiData(res);
        } else {
          setEsiError(t("query.occupancy.refreshFailed"));
        }
      } catch (err) {
        setEsiError(String(err));
      } finally {
        setEsiLoading(false);
      }
    },
    [t]
  );

  useEffect(() => {
    void fetchUnifiedJobs(false);
    let cancelled = false;
    fetchCached(
      ["system", "characters-skillqueue"],
      () => apiGet<SkillQueueResp>("/api/system/characters/skillqueue"),
      STALE_TIME.PLANS
    )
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
  }, [fetchUnifiedJobs]);

  const diffCount = esiData?.reconcile_diffs?.length ?? 0;
  const groups = esiData?.unified_groups ?? [];
  const stoppedCount = skillItems.filter((it) => !it.training).length;

  return (
    <RhineCard title={t("query.occupancy.title")} className="h-full mr-1" rhineFrame>
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        <div className="flex items-center justify-between gap-1 shrink-0">
          <span className="text-[11px] text-[var(--text-secondary)] truncate" title={summaryText}>
            {summaryText}
          </span>
          <div className="flex items-center gap-1 shrink-0">
            {occBlocks.length > 0 && (
              <button
                type="button"
                onClick={() => setShowCapacity((v) => !v)}
                className="px-1.5 py-0.5 text-[9px] rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                {t("query.occupancy.capacityToggle")}
              </button>
            )}
            <RhineBadge tone={dashboard?.parquet_ready ? "green" : "yellow"}>
              {dashboard?.parquet_ready ? "Parquet" : "SQLite"}
            </RhineBadge>
          </div>
        </div>

        {showCapacity && occBlocks.length > 0 && (
          <div className="shrink-0 max-h-[120px] overflow-auto p-1.5 rounded-[2px] border border-[var(--border)]/70 bg-[var(--bg-dark)]/30 space-y-1">
            {occBlocks.map((block, bIdx) => (
              <div key={block.name || bIdx} className="space-y-0.5 text-[10px]">
                <div className="flex items-center justify-between gap-1">
                  <span className="font-medium text-[var(--text-primary)] truncate">{block.name}</span>
                  <span className="text-[var(--text-secondary)] shrink-0">{block.statusText}</span>
                </div>
                <div className="grid grid-cols-3 gap-1">
                  {(block.lines ?? []).map((ln) => (
                    <span
                      key={ln.key}
                      className="text-[9px] tabular-nums truncate"
                      style={{ color: tokenToCssColor(ln.color_token) }}
                      title={ln.detailText}
                    >
                      {ln.label} {ln.active}/{ln.max}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        <UnifiedLinesPanel
          groups={groups}
          loading={esiLoading}
          error={esiError}
          diffCount={diffCount}
          reconcileDiffs={esiData?.reconcile_diffs ?? []}
          ownershipConfig={esiData?.ownership_config}
          installers={esiData?.installers}
          localCharNames={occBlocks.map((b) => b.name).filter(Boolean)}
          onRefresh={() => void fetchUnifiedJobs(true)}
          setNav={setNav}
        />

        {skillLoaded && skillItems.length > 0 && (
          <div className="shrink-0 pt-1.5 border-t border-[var(--border)] space-y-1">
            <div className="flex items-center justify-between gap-1 text-[10px]">
              <span className="font-semibold text-[var(--text-secondary)]">
                {t("query.occupancy.skillQueue")}
              </span>
              {stoppedCount > 0 && (
                <span className="text-[var(--accent-red)] font-medium tabular-nums">
                  {stoppedCount}
                </span>
              )}
            </div>
            <div className="space-y-1 max-h-[68px] overflow-auto pr-0.5">
              {skillItems.slice(0, 3).map((sk, idx) => {
                const cid = sk.character_id ?? sk.char_id ?? idx;
                const cname = sk.character_name || sk.char_name || String(cid);
                const pct = Math.max(0, Math.min(100, Number(sk.progress_pct ?? 0)));
                return (
                  <div
                    key={cid}
                    className={`px-1.5 py-1 rounded-[2px] border text-[10px] ${
                      sk.training
                        ? "bg-[var(--bg-dark)]/35 border-[var(--border)]/60"
                        : "bg-[var(--accent-red)]/10 border-[var(--accent-red)]/50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-[var(--text-primary)]" title={cname}>
                        {cname}
                      </span>
                      <span className="shrink-0 text-[var(--text-secondary)] tabular-nums">
                        {sk.training ? sk.remaining_text || `${pct.toFixed(0)}%` : "0%"}
                      </span>
                    </div>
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
