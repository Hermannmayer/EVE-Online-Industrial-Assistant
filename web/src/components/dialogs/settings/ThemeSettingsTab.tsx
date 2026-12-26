/**
 * 系统设置对话框「主题」分组面板。
 */

import React from "react";
import { RhineButton } from "../../ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";
import { ACCENT_PRESETS, type BgMode, type LogoStyle, type TransitionMode } from "../../../theme/tokens";

export const ThemeSettingsTab: React.FC = () => {
  const themeId = useShellStore((s) => s.themeId);
  const rhine = useShellStore((s) => s.rhine);
  const setThemeId = useShellStore((s) => s.setThemeId);
  const setRhineOption = useShellStore((s) => s.setRhineOption);
  const triggerTransitionPreview = useShellStore((s) => s.triggerTransitionPreview);
  const pushToast = useShellStore((s) => s.pushToast);

  return (

              <div className="space-y-4">
                <div className="flex items-center gap-2">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                    主题
                  </div>
                  <span
                    className="px-2 py-0.5 rounded-full bg-[var(--accent-green)]/16 border border-[var(--accent-green)]/45 text-[var(--accent-green)]"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    实时生效
                  </span>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    外观模式
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    {[
                      {
                        id: "rhine-lab-dark" as const,
                        name: "深色主题",
                        desc: "冷黑石板底 + 高对比橙色",
                        bg: "#0d1015",
                        card: "#141820",
                        primary: "#ff6b2b",
                      },
                      {
                        id: "rhine-lab-light" as const,
                        name: "浅色主题",
                        desc: "暖白纸感底 + 炭黑墨水字",
                        bg: "#f3f0e8",
                        card: "#fcfbf7",
                        primary: "#e85a1c",
                      },
                    ].map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => setThemeId(item.id)}
                        className={`p-3 border rounded-[2px] text-left cursor-pointer transition-all ${
                          themeId === item.id
                            ? "border-[var(--primary)] bg-[var(--row-selected-bg)]"
                            : "border-[var(--border)] bg-[var(--bg-surface-light)]"
                        }`}
                      >
                        <div className="flex items-center gap-2 mb-2">
                          <span className="w-4 h-4 border border-[var(--border)]" style={{ background: item.bg }} />
                          <span className="w-4 h-4 border border-[var(--border)]" style={{ background: item.card }} />
                          <span className="w-4 h-4" style={{ background: item.primary }} />
                        </div>
                        <div className="font-semibold text-[var(--text-bright)]">{item.name}</div>
                        <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                          {item.desc}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    视觉与动效
                  </div>

                  {/* 强调色 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">强调色</span>
                    {ACCENT_PRESETS.map((p) => {
                      const active = rhine.accent === p.id;
                      const swatch = themeId === "rhine-lab-dark" ? p.dark : p.light;
                      return (
                        <button
                          key={p.id}
                          type="button"
                          onClick={() => setRhineOption("accent", p.id)}
                          className={`inline-flex items-center gap-1.5 px-2.5 h-7 border rounded-[2px] cursor-pointer ${
                            active ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] border-2" : "bg-[var(--bg-surface)] border-[var(--border)] text-[var(--text-primary)]"
                          }`}
                          style={{ borderColor: active ? swatch : undefined, fontSize: "var(--fs-sm)" }}
                        >
                          <span className="w-2.5 h-2.5 rounded-[1px]" style={{ background: swatch }} />
                          {p.nameZh}
                        </button>
                      );
                    })}
                  </div>

                  {/* 背景纹理 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">背景纹理</span>
                    {(
                      [
                        ["horizon", "地平线"],
                        ["grid", "网格"],
                        ["clean", "纯净"],
                      ] as [BgMode, string][]
                    ).map(([id, label]) => {
                      const active = rhine.bg_mode === id;
                      return (
                        <button
                          key={id}
                          type="button"
                          onClick={() => setRhineOption("bg_mode", id)}
                          className={`px-3 h-7 border rounded-[2px] cursor-pointer ${
                            active
                              ? "bg-[var(--bg-surface-light)] border-2 border-[var(--primary)] text-[var(--text-bright)]"
                              : "bg-[var(--bg-surface)] border-[var(--border)] text-[var(--text-primary)] hover:border-[var(--primary)]/50"
                          }`}
                          style={{ fontSize: "var(--fs-sm)" }}
                        >
                          {label}
                        </button>
                      );
                    })}
                  </div>

                  {/* 切页转场 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">切页转场</span>
                    {(
                      [
                        ["iris", "光圈"],
                        ["glitch", "故障"],
                        ["none", "关闭"],
                      ] as [TransitionMode, string][]
                    ).map(([id, label]) => {
                      const active = rhine.transition === id;
                      return (
                        <button
                          key={id}
                          type="button"
                          onClick={() => setRhineOption("transition", id)}
                          className={`px-3 h-7 border rounded-[2px] cursor-pointer ${
                            active
                              ? "bg-[var(--bg-surface-light)] border-2 border-[var(--primary)] text-[var(--text-bright)]"
                              : "bg-[var(--bg-surface)] border-[var(--border)] text-[var(--text-primary)] hover:border-[var(--primary)]/50"
                          }`}
                          style={{ fontSize: "var(--fs-sm)" }}
                        >
                          {label}
                        </button>
                      );
                    })}
                  </div>

                  {/* Logo 样式 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">Logo 样式</span>
                    {(
                      [
                        ["cell", "光晕"],
                        ["plate", "铭牌"],
                      ] as [LogoStyle, string][]
                    ).map(([id, label]) => {
                      const active = rhine.logo_style === id;
                      return (
                        <button
                          key={id}
                          type="button"
                          onClick={() => setRhineOption("logo_style", id)}
                          className={`px-3 h-7 border rounded-[2px] cursor-pointer ${
                            active
                              ? "bg-[var(--bg-surface-light)] border-2 border-[var(--primary)] text-[var(--text-bright)]"
                              : "bg-[var(--bg-surface)] border-[var(--border)] text-[var(--text-primary)] hover:border-[var(--primary)]/50"
                          }`}
                          style={{ fontSize: "var(--fs-sm)" }}
                        >
                          {label}
                        </button>
                      );
                    })}
                  </div>

                  <div className="flex flex-wrap items-center gap-4 pt-1">
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={rhine.splash_enabled}
                        onChange={(e) => setRhineOption("splash_enabled", e.target.checked)}
                        className="accent-[var(--primary)]"
                      />
                      启动动画
                    </label>
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={rhine.toast_enabled}
                        onChange={(e) => setRhineOption("toast_enabled", e.target.checked)}
                        className="accent-[var(--primary)]"
                      />
                      浮窗通知
                    </label>
                    <div className="flex-1" />
                    <RhineButton size="compact" onClick={triggerTransitionPreview}>
                      预览转场
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      variant="primary"
                      onClick={() => pushToast("浮窗通知", "视觉与动效设置已生效", "info")}
                    >
                      预览通知
                    </RhineButton>
                  </div>
                </div>
              </div>

  );
};
