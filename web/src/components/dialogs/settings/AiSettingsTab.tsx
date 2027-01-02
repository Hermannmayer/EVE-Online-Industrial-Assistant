/**
 * 系统设置对话框「AI」分组面板：状态总览条 + 模型连接、操控权限安全、高级参数与工具诊断四张卡片。
 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
import { openExternalUrl } from "../../../lib/desktop";
import { RhineBadge, RhineButton, RhineSelect } from "../../ui/RhineControls";
import {
  AiAdvancedParamsCard,
  AiDiagnosticsCard,
  AiLocalDetectButton,
  AiVisionCapabilityRow,
} from "./AiSettingsAdvancedCards";
import { inferLocalModelCapabilities } from "./helpers";
import type { AiCompactMode } from "./types";
import type { AiSettingsController } from "./useAiSettings";

const COMPACT_THRESHOLD_OPTIONS = [
  { value: "0.6", label: "60%" },
  { value: "0.7", label: "70%" },
  { value: "0.75", get label() { return i18n.t("dialogs.settings.aiSettings.compactThresholdRecommended"); } },
  { value: "0.85", label: "85%" },
];

const COMPACT_MODE_OPTIONS = [
  { value: "extractive", get label() { return i18n.t("dialogs.settings.aiSettings.compactModeExtractive"); } },
  { value: "fast_model", get label() { return i18n.t("dialogs.settings.aiSettings.compactModeFastModel"); } },
];

function formatContextWindow(tokens: number): string {
  if (!tokens || tokens <= 0) return i18n.t("dialogs.settings.aiSettings.contextAuto");
  if (tokens >= 1_000_000) {
    const m = tokens / 1_000_000;
    return `${Number.isInteger(m) ? m : m.toFixed(1)}M`;
  }
  if (tokens >= 1_000) return `${Math.round(tokens / 1_000)}K`;
  return String(tokens);
}

const EyeIcon: React.FC<{ off?: boolean }> = ({ off = false }) => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {off ? (
      <>
        <path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49" />
        <path d="M14.084 14.158a3 3 0 0 1-4.242-4.242" />
        <path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143" />
        <path d="m2 2 20 20" />
      </>
    ) : (
      <>
        <path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0" />
        <circle cx="12" cy="12" r="3" />
      </>
    )}
  </svg>
);

export const AiSettingsTab: React.FC<{ ai: AiSettingsController }> = ({ ai }) => {
  const { t } = useTranslation();
  const [showKey, setShowKey] = useState(false);

  const {
    aiProviders,
    aiProvider,
    setAiProvider,
    setAiProtocol,
    aiBaseUrl,
    setAiBaseUrl,
    setLastPresetUrl,
    aiModel,
    setAiModel,
    setAiFastModel,
    aiModels,
    setAiModels,
    aiApiKey,
    setAiApiKey,
    aiKeyMasked,
    aiHasApiKey,
    aiClearingKey,
    aiContextWindow,
    aiEffectiveContextWindow,
    aiSupportsImage,
    setAiSupportsImage,
    aiExecutionMode,
    setAiExecutionMode,
    aiAutoCompactEnabled,
    setAiAutoCompactEnabled,
    aiAutoCompactThreshold,
    setAiAutoCompactThreshold,
    aiCompactMode,
    setAiCompactMode,
    aiPopoutAlwaysOnTop,
    setAiPopoutAlwaysOnTop,
    aiPopoutCollapseSidebar,
    setAiPopoutCollapseSidebar,
    aiStatus,
    aiStatusTone,
    aiProviderHint,
    setAiProviderHint,
    aiFetchingModels,
    aiTesting,
    aiUsageText,
    activePreset,
    clearAiApiKey,
    setAiDirty,
    handleModelSelect,
    detectLocal,
    fetchAiModels,
    testAiConnection,
  } = ai;

  const isLocalNoKey = activePreset?.requires_key === false;
  const hasAnyKey = Boolean(aiApiKey.trim() || aiHasApiKey || aiKeyMasked);

  const readiness = useMemo(() => {
    if (isLocalNoKey && aiBaseUrl.trim() && aiModel.trim()) {
      return {
        label: t("dialogs.settings.aiSettings.statusLocalNoKey"),
        dotCls: "bg-[var(--accent-cyan)]",
        textCls: "text-[var(--accent-cyan)]",
      };
    }
    if (aiBaseUrl.trim() && aiModel.trim() && hasAnyKey) {
      return {
        label: t("dialogs.settings.aiSettings.statusReady"),
        dotCls: "bg-[var(--accent-green)]",
        textCls: "text-[var(--accent-green)]",
      };
    }
    return {
      label: t("dialogs.settings.aiSettings.statusUnconfigured"),
      dotCls: "bg-[var(--accent-yellow)]",
      textCls: "text-[var(--accent-yellow)]",
    };
  }, [isLocalNoKey, aiBaseUrl, aiModel, hasAnyKey, t]);

  const effectiveCtxTokens = useMemo(() => {
    if (aiContextWindow > 0) return aiContextWindow;
    if (aiEffectiveContextWindow > 0) return aiEffectiveContextWindow;
    return inferLocalModelCapabilities(aiModel, aiProvider).context_window;
  }, [aiContextWindow, aiEffectiveContextWindow, aiModel, aiProvider]);

  const providerOptions = useMemo(() => {
    const hasCustom = aiProviders.some((p) => p.id === "custom");
    const mapped = aiProviders.map((p) => ({ value: p.id, label: p.name }));
    return hasCustom
      ? mapped
      : [{ value: "custom", label: t("dialogs.settings.aiSettings.customProviderShort") }, ...mapped];
  }, [aiProviders, t]);

  const modelSelectOptions = useMemo(
    () => aiModels.map((m) => ({ value: m, label: m })),
    [aiModels]
  );

  const thresholdValue = useMemo(() => {
    const exact = COMPACT_THRESHOLD_OPTIONS.find((o) => Math.abs(Number(o.value) - aiAutoCompactThreshold) < 0.005);
    return exact ? exact.value : "0.75";
  }, [aiAutoCompactThreshold]);

  const handleProviderChange = (pid: string) => {
    setAiProvider(pid);
    const hit = aiProviders.find((p) => p.id === pid);
    if (hit && pid !== "custom") {
      if (hit.base_url) {
        setAiBaseUrl(hit.base_url);
        setLastPresetUrl(hit.base_url);
      }
      if (hit.default_model) setAiModel(hit.default_model);
      setAiFastModel(hit.fast_model ?? "");
      if (hit.protocol !== undefined) setAiProtocol(hit.protocol);
      if (hit.supports_image !== undefined) setAiSupportsImage(Boolean(hit.supports_image));
      setAiModels([]);
      if (hit.requires_key === false) {
        setAiProviderHint("localNoKey");
      } else if (hit.supports_model_list === false) {
        setAiProviderHint("noModelList");
      } else {
        setAiProviderHint("");
      }
    } else if (pid === "custom") {
      setAiProviderHint("");
    }
    setAiDirty(true);
  };

  return (
    <div className="space-y-3.5 pb-2">
      {/* 顶部：AI 就绪状态总览卡 */}
      <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`inline-flex items-center gap-1.5 font-semibold ${readiness.textCls}`} style={{ fontSize: "var(--fs-md)" }}>
                <span className={`inline-block w-2 h-2 rounded-full ${readiness.dotCls}`} />
                {readiness.label}
              </span>
              <span className="text-[var(--text-bright)] font-mono truncate max-w-[240px]" title={aiModel || t("dialogs.settings.aiSettings.noModelSelected")}>
                {aiModel.trim() || t("dialogs.settings.aiSettings.noMainModelSelected")}
              </span>
              <RhineBadge tone="neutral">{t("dialogs.settings.aiSettings.contextBadge", { value: formatContextWindow(effectiveCtxTokens) })}</RhineBadge>
              <RhineBadge tone={aiSupportsImage ? "cyan" : "neutral"}>
                {aiSupportsImage
                  ? t("dialogs.settings.aiSettings.visionSupported")
                  : t("dialogs.settings.aiSettings.textOnly")}
              </RhineBadge>
            </div>
            <div className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
              {aiUsageText || t("dialogs.settings.aiSettings.todayUsageEmpty")}
            </div>
          </div>

          <RhineButton
            variant="primary"
            size="compact"
            disabled={aiTesting}
            onClick={() => void testAiConnection()}
            className="shrink-0 px-3 py-1"
          >
            {aiTesting ? t("dialogs.settings.aiSettings.testing") : t("dialogs.settings.aiSettings.testConnection")}
          </RhineButton>
        </div>

        {aiStatus && (
          <div
            className={`pt-1.5 border-t border-[var(--border)]/60 ${
              aiStatusTone === "error" ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"
            }`}
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {aiStatus}
          </div>
        )}
      </div>

      {/* 卡片 1：模型连接（日常必配） */}
      <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
            {t("dialogs.settings.aiSettings.modelConnectionTitle")}
          </div>
          <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("dialogs.settings.aiSettings.dailyRequired")}
          </span>
        </div>

        <div className="grid grid-cols-[84px_1fr] gap-x-3 gap-y-2 items-center">
          <span className="text-[var(--text-secondary)]">{t("dialogs.settings.aiSettings.providerShort")}</span>
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <RhineSelect
              value={aiProvider}
              onChange={handleProviderChange}
              options={providerOptions}
              ariaLabel={t("dialogs.settings.aiSettings.selectProviderAria")}
              className="flex-1 min-w-[160px]"
            />
            {activePreset?.key_url && /^https?:\/\//i.test(activePreset.key_url) && (
              <a
                href={activePreset.key_url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => {
                  e.preventDefault();
                  void openExternalUrl(activePreset.key_url!);
                }}
                className="shrink-0 text-[var(--primary)] hover:underline whitespace-nowrap"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                {t("dialogs.settings.aiSettings.getApiKeyLink")}
              </a>
            )}
            <AiLocalDetectButton onDetect={detectLocal} />
          </div>

          <span className="text-[var(--text-secondary)]">Base URL</span>
          <input
            value={aiBaseUrl}
            onChange={(e) => {
              setAiBaseUrl(e.target.value);
              setAiDirty(true);
            }}
            placeholder="https://api.deepseek.com/v1"
            className="w-full h-[28px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />

          <span className="text-[var(--text-secondary)]">API Key</span>
          <div className="flex items-center gap-2 min-w-0">
            <div className="relative flex-1 min-w-0">
              <input
                type={showKey ? "text" : "password"}
                value={aiApiKey}
                disabled={isLocalNoKey}
                onChange={(e) => {
                  setAiApiKey(e.target.value);
                  setAiDirty(true);
                }}
                placeholder={
                  isLocalNoKey
                    ? t("dialogs.settings.aiSettings.localNoApiKeyShort")
                    : aiKeyMasked
                    ? t("dialogs.settings.aiSettings.keySavedShort", { masked: aiKeyMasked })
                    : "sk-…"
                }
                className="w-full h-[28px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] pl-2 pr-8 text-[var(--text-primary)] outline-none focus:border-[var(--primary)] disabled:opacity-55 disabled:cursor-not-allowed"
              />
              <button
                type="button"
                disabled={isLocalNoKey}
                onClick={() => setShowKey((v) => !v)}
                aria-label={showKey ? t("dialogs.settings.aiSettings.hideApiKey") : t("dialogs.settings.aiSettings.showApiKey")}
                title={showKey ? t("dialogs.settings.aiSettings.hideApiKey") : t("dialogs.settings.aiSettings.showApiKey")}
                className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <EyeIcon off={showKey} />
              </button>
            </div>
            <RhineButton
              size="compact"
              variant="danger"
              disabled={isLocalNoKey || aiClearingKey || (!aiHasApiKey && !aiKeyMasked && !aiApiKey)}
              onClick={() => void clearAiApiKey()}
              className="shrink-0 h-[28px]"
            >
              {aiClearingKey ? t("dialogs.settings.aiSettings.clearingKey") : t("dialogs.settings.aiSettings.clearKey")}
            </RhineButton>
          </div>

          <span className="text-[var(--text-secondary)]">{t("dialogs.settings.aiSettings.mainModel")}</span>
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <input
              value={aiModel}
              onChange={(e) => {
                setAiModel(e.target.value);
                setAiDirty(true);
              }}
              placeholder={t("dialogs.settings.aiSettings.modelInputPlaceholder")}
              className="flex-1 min-w-[140px] h-[28px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            />
            <RhineSelect
              value=""
              disabled={aiModels.length === 0}
              onChange={(val) => {
                if (val) handleModelSelect(val);
              }}
              options={modelSelectOptions}
              placeholder={
                aiModels.length > 0
                  ? t("dialogs.settings.aiSettings.modelListReady")
                  : t("dialogs.settings.aiSettings.modelListEmpty")
              }
              ariaLabel={t("dialogs.settings.aiSettings.selectMainModelAria")}
              className="w-[136px] shrink-0"
            />
            <RhineButton
              size="compact"
              disabled={aiFetchingModels}
              onClick={() => void fetchAiModels()}
              className="shrink-0 h-[28px]"
            >
              {aiFetchingModels ? t("dialogs.settings.aiSettings.fetchingModels") : t("dialogs.settings.aiSettings.fetchModels")}
            </RhineButton>
          </div>
        </div>

        <AiVisionCapabilityRow
          supportsImage={aiSupportsImage}
          providerHint={aiProviderHint}
          onToggleImage={(checked) => {
            setAiSupportsImage(checked);
            setAiDirty(true);
          }}
        />
      </div>

      {/* 卡片 2：操控权限、安全与交互 */}
      <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
        <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
          {t("dialogs.settings.aiSettings.controlSecurityTitle")}
        </div>

        <div className="space-y-1.5">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("dialogs.settings.aiSettings.defaultExecMode")}
          </div>
          <div className="inline-flex rounded-[2px] border border-[var(--border)] overflow-hidden bg-[var(--bg-surface-light)]">
            <button
              type="button"
              onClick={() => {
                setAiExecutionMode("confirm");
                setAiDirty(true);
              }}
              className={`px-3 py-1.5 cursor-pointer transition-colors border-r border-[var(--border)] ${
                aiExecutionMode === "confirm"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
              }`}
              style={{ fontSize: "var(--fs-sm)" }}
            >
              {t("dialogs.settings.aiSettings.execModeConfirm")}
            </button>
            <button
              type="button"
              onClick={() => {
                setAiExecutionMode("auto");
                setAiDirty(true);
              }}
              className={`px-3 py-1.5 cursor-pointer transition-colors ${
                aiExecutionMode === "auto"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
              }`}
              style={{ fontSize: "var(--fs-sm)" }}
            >
              {t("dialogs.settings.aiSettings.execModeAuto")}
            </button>
          </div>
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {aiExecutionMode === "confirm"
              ? t("dialogs.settings.aiSettings.execModeConfirmDesc")
              : t("dialogs.settings.aiSettings.execModeAutoDesc")}
          </div>
        </div>

        <div
          className="p-2.5 rounded-[2px] border border-[var(--accent-yellow)]/55 bg-[var(--accent-yellow)]/8 text-[var(--text-primary)] space-y-1"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <div className="font-semibold text-[var(--accent-yellow)]">{t("dialogs.settings.aiSettings.redLineTitle")}</div>
          <ul className="list-disc pl-4 space-y-0.5 text-[var(--text-secondary)]">
            <li>{t("dialogs.settings.aiSettings.redLine1")}</li>
            <li>{t("dialogs.settings.aiSettings.redLine2")}</li>
            <li>{t("dialogs.settings.aiSettings.redLine3")}</li>
          </ul>
        </div>

        <div className="pt-1 border-t border-[var(--border)]/60 space-y-2">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={aiAutoCompactEnabled}
              onChange={(e) => {
                setAiAutoCompactEnabled(e.target.checked);
                setAiDirty(true);
              }}
              className="accent-[var(--primary)]"
            />
            <span className="text-[var(--text-primary)]">{t("dialogs.settings.aiSettings.autoCompactLabel")}</span>
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pl-6">
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
                {t("dialogs.settings.aiSettings.compactTriggerThreshold")}
              </span>
              <RhineSelect
                value={thresholdValue}
                disabled={!aiAutoCompactEnabled}
                onChange={(val) => {
                  setAiAutoCompactThreshold(Number(val));
                  setAiDirty(true);
                }}
                options={COMPACT_THRESHOLD_OPTIONS}
                ariaLabel={t("dialogs.settings.aiSettings.compactTriggerThresholdAria")}
                className="flex-1"
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
                {t("dialogs.settings.aiSettings.compactMethod")}
              </span>
              <RhineSelect
                value={aiCompactMode}
                disabled={!aiAutoCompactEnabled}
                onChange={(val) => {
                  setAiCompactMode(val as AiCompactMode);
                  setAiDirty(true);
                }}
                options={COMPACT_MODE_OPTIONS}
                ariaLabel={t("dialogs.settings.aiSettings.compactMethodAria")}
                className="flex-1"
              />
            </div>
          </div>
        </div>

        <div className="pt-1.5 border-t border-[var(--border)]/60 flex flex-wrap items-center gap-5">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={aiPopoutAlwaysOnTop}
              onChange={(e) => {
                setAiPopoutAlwaysOnTop(e.target.checked);
                setAiDirty(true);
              }}
              className="accent-[var(--primary)]"
            />
            <span>{t("dialogs.settings.aiSettings.popoutAlwaysOnTop")}</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={aiPopoutCollapseSidebar}
              onChange={(e) => {
                setAiPopoutCollapseSidebar(e.target.checked);
                setAiDirty(true);
              }}
              className="accent-[var(--primary)]"
            />
            <span>{t("dialogs.settings.aiSettings.popoutCollapseSidebar")}</span>
          </label>
        </div>
      </div>

      <AiAdvancedParamsCard ai={ai} modelSelectOptions={modelSelectOptions} />
      <AiDiagnosticsCard ai={ai} />
    </div>
  );
};
