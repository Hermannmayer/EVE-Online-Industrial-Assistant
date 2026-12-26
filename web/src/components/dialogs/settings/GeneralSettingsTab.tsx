/**
 * 系统设置对话框「常规」分组面板。
 */

import React from "react";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { isDesktopEnv, openToolWindow } from "../../../lib/desktop";
import type { GeneralSettingsController } from "./useGeneralSettings";

export const GeneralSettingsTab: React.FC<{
  general: GeneralSettingsController;
  setWizardOpen: React.Dispatch<React.SetStateAction<boolean>>;
}> = ({ general, setWizardOpen }) => {
  const { fontDraft, setFontDraft, aboutVisible, setAboutVisible } = general;

  return (

              <div className="space-y-4">
                <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                  常规
                </div>

                <div className="px-3 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-secondary)]">
                  行情拉取区域、自动更新开关与分域数据同步已统一收口至顶栏右侧「数据同步中心」面板。
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    界面字号
                  </div>
                  <div className="flex items-center gap-2">
                    <RhineInput
                      label="全局字号（px）"
                      type="number"
                      min={10}
                      max={20}
                      value={fontDraft}
                      onChange={(e) => setFontDraft(Number(e.target.value))}
                      className="w-24"
                    />
                    <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      范围 10–20 px
                    </span>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    工具
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <RhineButton
                      size="compact"
                      onClick={() => {
                        if (isDesktopEnv()) {
                          void openToolWindow("init-wizard", "/window/init-wizard", "数据初始化", 720, 580, true);
                        } else {
                          setWizardOpen(true);
                        }
                      }}
                    >
                      打开初始化向导
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => setAboutVisible((v) => !v)}>
                      {aboutVisible ? "收起关于" : "关于"}
                    </RhineButton>
                  </div>

                  {aboutVisible && (
                    <div
                      className="mt-2 p-3 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] space-y-1 text-[var(--text-secondary)]"
                      style={{ fontSize: "var(--fs-sm)" }}
                    >
                      <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-base)" }}>
                        EVE 商人助手 // RHINE LAB TERMINAL v2.0
                      </div>
                      <div>架构：React 19 + WebView2 / Browser + FastAPI + SQLite + DuckDB Parquet</div>
                      <div>数据源：EVE SDE 静态数据、ESI 实时行情/工业/技能接口、本地历史 K 线归档</div>
                      <div>说明：本地只读优先；所有 AI 提案写入与机库变更均须用户显式确认。</div>
                    </div>
                  )}
                </div>
              </div>

  );
};
