/** 研究、拷贝与 T2 发明排产弹窗的预览主体。 */
import React from "react";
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
}> = ({ mode, preview, previewLoading, selectedDecRow, decryptorTypeId, onSelectDecryptor }) => (
  <>
        {/* 预览主体 */}
        {previewLoading ? (
          <div className="py-6 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            正在按 SDE 与角色技能测算预期成功率、时长与解码器收益...
          </div>
        ) : preview && !preview.ok ? (
          <div className="py-4 px-3 text-[var(--accent-yellow)] border border-dashed border-[var(--border)] rounded-[2px]">
            {preview.message || "无法解析该物品的科研配方"}
          </div>
        ) : preview?.ok && mode === "invention" ? (
          <div className="space-y-2">
            {/* 摘要条 */}
            <div className="flex items-center gap-2.5 flex-wrap px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px]">
              <RhineBadge tone="primary">
                成功率 {((selectedDecRow?.success_rate ?? 0) * 100).toFixed(1)}%
              </RhineBadge>
              <RhineBadge tone="cyan">
                产物 ME{selectedDecRow?.output_me ?? 2} / TE{selectedDecRow?.output_te ?? 4} · {selectedDecRow?.runs_per_bpc ?? 1}流/张
              </RhineBadge>
              <RhineBadge tone="green">
                期望产出 {(selectedDecRow?.expected_runs ?? 0).toFixed(1)} 流程（{(selectedDecRow?.expected_bpc ?? 0).toFixed(1)} 张）
              </RhineBadge>
              <span className="text-[var(--text-secondary)]">
                单次时长 <b className="text-[var(--text-bright)]">{fmtDurShort(selectedDecRow?.time_per_job)}</b> · 总工期{" "}
                <b className="text-[var(--text-bright)]">{fmtDurShort(selectedDecRow?.total_time)}</b>
              </span>
              {preview.skill_note && <span className="text-[var(--text-secondary)]">技能: {preview.skill_note}</span>}
              <span className="text-[var(--text-secondary)]">SCI {((preview.sci ?? 0) * 100).toFixed(2)}%</span>
            </div>

            {/* 9 行解码器横向利润对比表 */}
            <div className="max-h-56 overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[11px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2 py-1.5">解码器方案（点击选用）</th>
                    <th className="px-2 py-1.5 text-right">成功率</th>
                    <th className="px-2 py-1.5 text-center">ME/TE</th>
                    <th className="px-2 py-1.5 text-right">流/张</th>
                    <th className="px-2 py-1.5 text-right">总投入</th>
                    <th className="px-2 py-1.5 text-right">单流发明费</th>
                    <th className="px-2 py-1.5 text-right">下游预期利润/流</th>
                    <th className="px-2 py-1.5 text-right">预期利润率</th>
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
                              推荐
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
              <div className="text-[10px] text-[var(--text-secondary)]">总投入（材料+安装费）</div>
              <div className="text-[13px] font-semibold font-mono text-[var(--text-bright)]">{fmtIsk(preview.total_cost ?? 0)}</div>
              <div className="text-[10px] text-[var(--text-secondary)]">SCI {((preview.sci ?? 0) * 100).toFixed(2)}%</div>
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {mode === "copying" ? "单流程拷贝费" : "单级研究费"}
              </div>
              <div className="text-[13px] font-semibold font-mono text-[var(--accent-cyan)]">
                {fmtIsk(preview.unit_research_cost ?? 0)}
              </div>
              {mode === "copying" && (
                <div className="text-[10px] text-[var(--text-secondary)]">单份 {fmtIsk(preview.per_copy_cost ?? 0)}</div>
              )}
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">预期单次 / 总时长</div>
              <div className="text-[13px] font-semibold font-mono text-[var(--primary)]">
                {fmtDurShort(preview.total_time)}
              </div>
              <div className="text-[10px] text-[var(--text-secondary)]">单次 {fmtDurShort(preview.time_per_job)}</div>
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">建筑时间修正</div>
              <div className="text-[13px] font-semibold font-mono text-[var(--text-bright)]">
                ×{Number(preview.structure_time_mod ?? 1).toFixed(2)}
              </div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {mode === "copying"
                  ? `科学原理 L${preview.time_skills?.["科学原理"] ?? 0}`
                  : mode === "research_material"
                  ? `冶金学 L${preview.time_skills?.["冶金学"] ?? 0}`
                  : `研究概论 L${preview.time_skills?.["研究概论"] ?? 0}`}
              </div>
            </div>
          </div>
        ) : null}
  </>
);
