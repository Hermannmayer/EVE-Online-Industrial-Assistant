/**
 * 系统设置对话框「主题」分组面板。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";
import { ACCENT_PRESETS, type BgMode, type LogoStyle, type TransitionMode } from "../../../theme/tokens";

const BACKGROUND_MODES: [BgMode, string][] = [
  ["horizon", "dialogs.settings.themeSettings.background.horizon"],
  ["grid", "dialogs.settings.themeSettings.background.grid"],
  ["clean", "dialogs.settings.themeSettings.background.clean"],
];
const TRANSITION_MODES: [TransitionMode, string][] = [
  ["iris", "dialogs.settings.themeSettings.transition.iris"],
  ["glitch", "dialogs.settings.themeSettings.transition.glitch"],
  ["none", "dialogs.settings.themeSettings.transition.none"],
];
const LOGO_STYLES: [LogoStyle, string][] = [
  ["cell", "dialogs.settings.themeSettings.logo.cell"],
  ["plate", "dialogs.settings.themeSettings.logo.plate"],
];
const ACCENT_LABEL_KEYS: Record<string, string> = {
  orange: "dialogs.settings.themeSettings.accent.orange",
  green: "dialogs.settings.themeSettings.accent.green",
  blue: "dialogs.settings.themeSettings.accent.blue",
  crimson: "dialogs.settings.themeSettings.accent.crimson",
};

export const ThemeSettingsTab: React.FC = () => {
  const { t } = useTranslation();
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
                    {t("dialogs.settings.themeSettings.title")}
                  </div>
                  <span
                    className="px-2 py-0.5 rounded-full bg-[var(--accent-green)]/16 border border-[var(--accent-green)]/45 text-[var(--accent-green)]"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    {t("dialogs.settings.themeSettings.liveEffective")}
                  </span>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.themeSettings.appearanceMode")}
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    {[
                      {
                        id: "rhine-lab-dark" as const,
                        name: t("dialogs.settings.themeSettings.darkName"),
                        desc: t("dialogs.settings.themeSettings.darkDesc"),
                        bg: "#0d1015",
                        card: "#141820",
                        primary: "#ff6b2b",
                      },
                      {
                        id: "rhine-lab-light" as const,
                        name: t("dialogs.settings.themeSettings.lightName"),
                        desc: t("dialogs.settings.themeSettings.lightDesc"),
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
                    {t("dialogs.settings.themeSettings.visualsMotion")}
                  </div>

                  {/* 强调色 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">
                      {t("dialogs.settings.themeSettings.accentLabel")}
                    </span>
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
                          {t(ACCENT_LABEL_KEYS[p.id] ?? "dialogs.settings.themeSettings.accentLabel")}
                        </button>
                      );
                    })}
                  </div>

                  {/* 背景纹理 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">
                      {t("dialogs.settings.themeSettings.backgroundLabel")}
                    </span>
                    {BACKGROUND_MODES.map(([id, labelKey]) => {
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
                          {t(labelKey)}
                        </button>
                      );
                    })}
                  </div>

                  {/* 切页转场 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">
                      {t("dialogs.settings.themeSettings.transitionLabel")}
                    </span>
                    {TRANSITION_MODES.map(([id, labelKey]) => {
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
                          {t(labelKey)}
                        </button>
                      );
                    })}
                  </div>

                  {/* Logo 样式 */}
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="w-[72px] shrink-0 text-[var(--text-secondary)]">
                      {t("dialogs.settings.themeSettings.logoStyleLabel")}
                    </span>
                    {LOGO_STYLES.map(([id, labelKey]) => {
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
                          {t(labelKey)}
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
                      {t("dialogs.settings.themeSettings.splash")}
                    </label>
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={rhine.toast_enabled}
                        onChange={(e) => setRhineOption("toast_enabled", e.target.checked)}
                        className="accent-[var(--primary)]"
                      />
                      {t("dialogs.settings.themeSettings.toast")}
                    </label>
                    <div className="flex-1" />
                    <RhineButton size="compact" onClick={triggerTransitionPreview}>
                      {t("dialogs.settings.themeSettings.previewTransition")}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      variant="primary"
                      onClick={() =>
                        pushToast(
                          t("dialogs.settings.themeSettings.previewToastTitle"),
                          t("dialogs.settings.themeSettings.previewToastMessage"),
                          "info"
                        )
                      }
                    >
                      {t("dialogs.settings.themeSettings.previewToast")}
                    </RhineButton>
                  </div>
                </div>
              </div>

  );
};
