/**
 * 蓝图研究费用查看窗口（/window/research-cost）。
 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { RhineButton } from "../../../components/ui/RhineControls";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { fmtDurationSec, INPUT_CLS, parseIntParam } from "./helpers";
import { PlanQuickSwitcher } from "./PlanQuickSwitcher";

/* ============================================================================
 * 5. ResearchCostWindow (/window/research-cost?blueprintTypeId=&blueprintName=)
 * ========================================================================== */
const ACTIVITY_LABEL_KEYS: Record<string, string> = {
  manufacturing: "windows.viewer.researchCost.activity.manufacturing",
  reaction: "windows.viewer.researchCost.activity.reaction",
  copying: "windows.viewer.researchCost.activity.copying",
  invention: "windows.viewer.researchCost.activity.invention",
  research_material: "windows.viewer.researchCost.activity.researchMaterial",
  research_time: "windows.viewer.researchCost.activity.researchTime",
  researching_material_efficiency: "windows.viewer.researchCost.activity.researchMaterial",
  researching_time_efficiency: "windows.viewer.researchCost.activity.researchTime",
};

interface ResearchCostResp {
  blueprint_type_id: number;
  solar_system_id?: number | null;
  kind?: string | null;
  cost_per_run?: number;
  activities?: Record<
    string,
    {
      base_time_sec?: number;
      estimated_time_sec?: number;
      max_production_limit?: number;
      from_level?: number;
      to_level?: number;
    }
  >;
}

export const ResearchCostWindow: React.FC = () => {
  const { t } = useTranslation();
  const [sp, setSearchParams] = useSearchParams();
  const bpId = parseIntParam(sp.get("blueprintTypeId"), 0);
  const bpName = sp.get("blueprintName") || (bpId ? `#${bpId}` : t("windows.viewer.researchCost.unknownBlueprint"));
  const toolKey = `research-cost:${bpId}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [charName, setCharName] = useState("");
  const [currentLevel, setCurrentLevel] = useState("0");
  const [targetLevel, setTargetLevel] = useState("10");
  const [data, setData] = useState<ResearchCostResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const reqIdRef = React.useRef(0);
  const mountedRef = React.useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      reqIdRef.current += 1;
    };
  }, []);

  const loadCost = useCallback(async (cName: string, cur: string, tgt: string) => {
    if (!bpId) return;
    const reqId = ++reqIdRef.current;
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams();
      if (cName.trim()) qs.set("char_name", cName.trim());
      qs.set("current_level", String(Math.max(0, Math.min(19, Number(cur) || 0))));
      qs.set("target_level", String(Math.max(1, Math.min(20, Number(tgt) || 10))));
      const res = await apiGet<ResearchCostResp>(`/api/industry/blueprints/${bpId}/research-cost?${qs.toString()}`);
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setData(res);
    } catch (err) {
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setData(null);
      setError(String(err));
    } finally {
      if (mountedRef.current && reqId === reqIdRef.current) setLoading(false);
    }
  }, [bpId]);

  useEffect(() => {
    void loadCost(charName, currentLevel, targetLevel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bpId]);

  const activities = data?.activities ? Object.entries(data.activities) : [];
  const activityLabel = (key: string) => {
    const labelKey = ACTIVITY_LABEL_KEYS[key];
    return labelKey ? t(labelKey) : key;
  };

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={t("windows.viewer.researchCost.title", { name: bpName })}
      subtitle={t("windows.viewer.researchCost.subtitle", { id: bpId })}
      headerActions={
        <PlanQuickSwitcher
          value=""
          mode="blueprint"
          onSelect={(p) =>
            setSearchParams(
              {
                blueprintTypeId: String(p.blueprint_type_id ?? 0),
                blueprintName: p.bp_name || p.product_name || "",
              },
              { replace: true }
            )
          }
        />
      }
      onRefresh={() => void loadCost(charName, currentLevel, targetLevel)}
      copyNotice={copyNotice}
      statusText={
        data?.solar_system_id
          ? t("windows.viewer.researchCost.statusSystem", { id: data.solar_system_id })
          : t("windows.viewer.researchCost.statusDefault")
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-3 text-[12px]">
        <div className="flex items-end gap-2.5 flex-wrap p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <label className="flex flex-col gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{t("windows.viewer.researchCost.character")}</span>
            <input
              placeholder={t("windows.viewer.researchCost.optional")}
              value={charName}
              onChange={(e) => setCharName(e.target.value)}
              className={`${INPUT_CLS} w-32`}
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{t("windows.viewer.researchCost.currentLevel")}</span>
            <input
              type="number"
              min={0}
              max={19}
              value={currentLevel}
              onChange={(e) => setCurrentLevel(e.target.value)}
              className={`${INPUT_CLS} w-16 font-mono`}
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{t("windows.viewer.researchCost.targetLevel")}</span>
            <input
              type="number"
              min={1}
              max={20}
              value={targetLevel}
              onChange={(e) => setTargetLevel(e.target.value)}
              className={`${INPUT_CLS} w-16 font-mono`}
            />
          </label>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={loading || !bpId}
            onClick={() => void loadCost(charName, currentLevel, targetLevel)}
          >
            {loading ? t("windows.common.calculating") : t("windows.viewer.researchCost.recalculate")}
          </RhineButton>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            {t("windows.viewer.researchCost.loading")}
          </div>
        ) : !data ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            {t("windows.viewer.researchCost.noData")}
          </div>
        ) : (
          <div className="flex-1 min-h-0 flex flex-col gap-3 overflow-auto">
            <div className="grid grid-cols-2 gap-2.5">
              <div
                className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] cursor-pointer"
                onDoubleClick={() => void copyText(String(data.cost_per_run ?? 0))}
              >
                <div className="text-[11px] text-[var(--text-secondary)]">
                  {t("windows.viewer.researchCost.costPerRun")}
                </div>
                <div className="text-[16px] font-semibold font-mono text-[var(--primary)]">
                  {fmtIsk(Number(data.cost_per_run ?? 0), 2)} ISK
                </div>
              </div>
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">
                  {t("windows.viewer.researchCost.categorySystem")}
                </div>
                <div className="text-[14px] font-semibold text-[var(--text-bright)]">
                  {data.kind ? activityLabel(data.kind) : t("windows.viewer.researchCost.defaultKind")}{" "}
                  <span className="text-[11px] font-normal text-[var(--text-secondary)]">
                    {data.solar_system_id ? `#${data.solar_system_id}` : ""}
                  </span>
                </div>
              </div>
            </div>

            {activities.length > 0 && (
              <div className="border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
                <table className="w-full text-left border-collapse">
                  <thead className="bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">{t("windows.common.column.activity")}</th>
                      <th className="px-2.5 py-1.5 text-right">{t("windows.common.column.baseTime")}</th>
                      <th className="px-2.5 py-1.5 text-right">{t("windows.common.column.estTime")}</th>
                      <th className="px-2.5 py-1.5 text-right">{t("windows.common.column.maxRuns")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {activities.map(([actKey, info]) => {
                      const label = activityLabel(actKey);
                      const base = fmtDurationSec(Number(info.base_time_sec ?? 0));
                      const est = fmtDurationSec(Number(info.estimated_time_sec ?? info.base_time_sec ?? 0));
                      const maxRuns = Number(info.max_production_limit ?? 0);
                      return (
                        <tr key={actKey} className="hover:bg-[var(--row-hover-bg)]">
                          <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(label)}>
                            <span className="text-[var(--text-bright)]">{label}</span>
                            {info.from_level != null && info.to_level != null && (
                              <span className="ml-1.5 text-[10px] text-[var(--text-secondary)]">
                                ({info.from_level}→{info.to_level})
                              </span>
                            )}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                            onDoubleClick={() => void copyText(base)}
                          >
                            {base}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-cyan)] cursor-pointer"
                            onDoubleClick={() => void copyText(est)}
                          >
                            {est}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                            onDoubleClick={() => void copyText(maxRuns > 0 ? String(maxRuns) : "")}
                          >
                            {maxRuns > 0 ? fmtNum(maxRuns) : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
