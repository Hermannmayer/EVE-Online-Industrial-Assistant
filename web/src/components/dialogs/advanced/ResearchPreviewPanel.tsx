/** 研究、拷贝与 T2 发明排产弹窗的预览主体。 */
import React from "react";
import { Trans, useTranslation } from "react-i18next";
import { fmtIsk } from "../../../lib/api";
import { RhineBadge } from "../../ui/RhineControls";
import { fmtDurShort } from "./shared";
import type { DecryptorCompareRow, ResearchPreviewResp } from "./researchTypes";

export const ResearchPreviewPanel: React.FC<{
  mode: "research_material" | "research_time" | "copying" | "invention";
  preview: ResearchPreviewResp | null;
  previewLoading: boolean;
  selectedDecRow: DecryptorCompareRow | null;
  decryptorTypeId: number | null;
  onSelectDecryptor: (id: number | null) => void;
}> = ({ mode, preview, previewLoading, selectedDecRow, decryptorTypeId, onSelectDecryptor }) => {
  const { t } = useTranslation();
  return (
  <>
        {/* 预览主体 */}
        {previewLoading ? (
          <div className="py-6 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            {t("dialogs.advanced.researchPreview.loading")}
          </div>
        ) : preview && !preview.ok ? (
          <div className="py-4 px-3 text-[var(--accent-yellow)] border border-dashed border-[var(--border)] rounded-[2px]">
            {preview.message || t("dialogs.advanced.researchPreview.fallbackError")}
          </div>
        ) : preview?.ok && mode === "invention" ? (
          <div className="space-y-2">
            {/* 摘要条 */}
            <div className="flex items-center gap-2.5 flex-wrap px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px]">
              <RhineBadge tone="primary">
                {t("dialogs.advanced.researchPreview.successRateBadge", {
                  rate: ((selectedDecRow?.success_rate ?? 0) * 100).toFixed(1),
                })}
              </RhineBadge>
              <RhineBadge tone="cyan">
                {t("dialogs.advanced.researchPreview.outputBadge", {
                  me: selectedDecRow?.output_me ?? 2,
                  te: selectedDecRow?.output_te ?? 4,
                  runs: selectedDecRow?.runs_per_bpc ?? 1,
                })}
              </RhineBadge>
              <RhineBadge tone="green">
                {t("dialogs.advanced.researchPreview.expectedOutputBadge", {
                  runs: (selectedDecRow?.expected_runs ?? 0).toFixed(1),
                  bpc: (selectedDecRow?.expected_bpc ?? 0).toFixed(1),
                })}
              </RhineBadge>
              <span className="text-[var(--text-secondary)]">
                <Trans
                  i18nKey="dialogs.advanced.researchPreview.jobAndTotalTime"
                  values={{
                    perJob: fmtDurShort(selectedDecRow?.time_per_job),
                    total: fmtDurShort(selectedDecRow?.total_time),
                  }}
                  components={{ bold: <b className="text-[var(--text-bright)]" /> }}
                />
              </span>
              {preview.skill_note && (
                <span className="text-[var(--text-secondary)]">
                  {t("dialogs.advanced.researchPreview.skillNote", { note: preview.skill_note })}
                </span>
              )}
              <span className="text-[var(--text-secondary)]">SCI {((preview.sci ?? 0) * 100).toFixed(2)}%</span>
            </div>

            {/* 9 行解码器横向利润对比表 */}
            <div className="max-h-56 overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[11px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2 py-1.5">{t("dialogs.advanced.researchPreview.colDecryptor")}</th>
                    <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.researchPreview.colSuccessRate")}</th>
                    <th className="px-2 py-1.5 text-center">ME/TE</th>
                    <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.researchPreview.colRunsPerBpc")}</th>
                    <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.researchPreview.colTotalCost")}</th>
                    <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.researchPreview.colInventionCostPerRun")}</th>
                    <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.researchPreview.colDownstreamProfitPerRun")}</th>
                    <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.researchPreview.colExpectedMargin")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {(preview.decryptor_comparison ?? []).map((row) => {
                    const active = row.decryptor_type_id === decryptorTypeId;
                    return (
                      <tr
                        key={String(row.decryptor_type_id ?? "none")}
                        onClick={() => onSelectDecryptor(row.decryptor_type_id)}
                        className={`cursor-pointer transition-colors ${
                          active ? "bg-[var(--primary)]/18" : "hover:bg-[var(--bg-hover)]/45"
                        }`}
                      >
                        <td className="px-2 py-1 text-[var(--text-bright)]">
                          {row.decryptor_name}
                          {row.recommended && (
                            <span className="ml-1.5 px-1 py-0 text-[10px] rounded-[2px] bg-[var(--accent-green)]/20 text-[var(--accent-green)]">
                              {t("dialogs.advanced.researchPreview.recommended")}
                            </span>
                          )}
                        </td>
                        <td className="px-2 py-1 text-right font-mono">{(row.success_rate * 100).toFixed(1)}%</td>
                        <td className="px-2 py-1 text-center font-mono text-[var(--text-secondary)]">
                          {row.output_me}/{row.output_te}
                        </td>
                        <td className="px-2 py-1 text-right font-mono">{row.runs_per_bpc}</td>
                        <td className="px-2 py-1 text-right font-mono">{fmtIsk(row.total_cost)}</td>
                        <td className="px-2 py-1 text-right font-mono text-[var(--accent-cyan)]">{fmtIsk(row.bpc_unit_cost)}</td>
                        <td
                          className={`px-2 py-1 text-right font-mono ${
                            !row.downstream_available
                              ? "text-[var(--text-secondary)]"
                              : row.expected_net_profit_per_run >= 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {row.downstream_available ? fmtIsk(row.expected_net_profit_per_run) : "—"}
                        </td>
                        <td
                          className={`px-2 py-1 text-right font-mono font-semibold ${
                            !row.downstream_available
                              ? "text-[var(--text-secondary)]"
                              : row.expected_margin_pct >= 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {row.downstream_available ? `${row.expected_margin_pct.toFixed(1)}%` : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        ) : preview?.ok ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.researchPreview.totalCostLabel")}
              </div>
              <div className="text-[13px] font-semibold font-mono text-[var(--text-bright)]">{fmtIsk(preview.total_cost ?? 0)}</div>
              <div className="text-[10px] text-[var(--text-secondary)]">SCI {((preview.sci ?? 0) * 100).toFixed(2)}%</div>
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {mode === "copying"
                  ? t("dialogs.advanced.researchPreview.copyCostPerRun")
                  : t("dialogs.advanced.researchPreview.researchCostPerLevel")}
              </div>
              <div className="text-[13px] font-semibold font-mono text-[var(--accent-cyan)]">
                {fmtIsk(preview.unit_research_cost ?? 0)}
              </div>
              {mode === "copying" && (
                <div className="text-[10px] text-[var(--text-secondary)]">
                  {t("dialogs.advanced.researchPreview.perCopyCost", {
                    cost: fmtIsk(preview.per_copy_cost ?? 0),
                  })}
                </div>
              )}
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.researchPreview.expectedDurationLabel")}
              </div>
              <div className="text-[13px] font-semibold font-mono text-[var(--primary)]">
                {fmtDurShort(preview.total_time)}
              </div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.researchPreview.perJobDuration", {
                  duration: fmtDurShort(preview.time_per_job),
                })}
              </div>
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.researchPreview.structureTimeModifier")}
              </div>
              <div className="text-[13px] font-semibold font-mono text-[var(--text-bright)]">
                ×{Number(preview.structure_time_mod ?? 1).toFixed(2)}
              </div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {mode === "copying"
                  ? t("dialogs.advanced.researchPreview.skillScience", {
                      level: preview.time_skills?.["科学原理"] ?? 0,
                    })
                  : mode === "research_material"
                  ? t("dialogs.advanced.researchPreview.skillMetallurgy", {
                      level: preview.time_skills?.["冶金学"] ?? 0,
                    })
                  : t("dialogs.advanced.researchPreview.skillResearch", {
                      level: preview.time_skills?.["研究概论"] ?? 0,
                    })}
              </div>
            </div>
          </div>
        ) : null}
  </>
  );
};
