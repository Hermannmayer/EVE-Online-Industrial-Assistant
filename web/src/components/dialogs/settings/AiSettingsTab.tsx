/**
 * 系统设置对话框「AI」分组面板。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { apiGet } from "../../../lib/api";
import { PROTOCOL_OPTIONS } from "./helpers";
import type { AiSettingsController } from "./useAiSettings";

export const AiSettingsTab: React.FC<{ ai: AiSettingsController }> = ({ ai }) => {
  const { t } = useTranslation();
  const {
    aiProviders,
    aiProvider,
    setAiProvider,
    aiProtocol,
    setAiProtocol,
    aiBaseUrl,
    setAiBaseUrl,
    lastPresetUrl,
    setLastPresetUrl,
    aiModel,
    setAiModel,
    aiFastModel,
    setAiFastModel,
    aiModels,
    aiApiKey,
    setAiApiKey,
    aiKeyMasked,
    aiMaxTokens,
    setAiMaxTokens,
    aiTemp,
    setAiTemp,
    aiContextWindow,
    setAiContextWindow,
    aiTimeout,
    setAiTimeout,
    aiSupportsImage,
    setAiSupportsImage,
    aiAllowLan,
    setAiAllowLan,
    aiPriceIn,
    setAiPriceIn,
    aiPriceOut,
    setAiPriceOut,
    aiStatus,
    setAiStatus,
    aiStatusTone,
    setAiStatusTone,
    aiProviderHint,
    setAiProviderHint,
    aiFetchingModels,
    aiTesting,
    aiUsageText,
    promptPreviewVisible,
    promptPreviewText,
    activePreset,
    setAiDirty,
    handleModelSelect,
    detectLocal,
    fetchAiModels,
    testAiConnection,
    togglePromptPreview,
  } = ai;

  return (

              <div className="space-y-4">
                <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                  AI
                </div>

                {/* 卡片 1：连接与模型 */}
                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.aiSettings.connectionModel")}
                  </div>

                  <div className="grid grid-cols-[84px_1fr] gap-x-3 gap-y-2 items-center">
                    <span className="text-[var(--text-secondary)]">
                      {t("dialogs.settings.aiSettings.provider")}
                    </span>
                    <div className="flex items-center gap-2">
                      <select
                        value={aiProvider}
                        onChange={(e) => {
                          const pid = e.target.value;
                          setAiProvider(pid);
                          const hit = aiProviders.find((p) => p.id === pid);
                          if (hit) {
                            const curUrl = aiBaseUrl.trim();
                            const isKnownPreset =
                              !curUrl ||
                              curUrl === lastPresetUrl ||
                              aiProviders.some((item) => item.base_url && item.base_url === curUrl);
                            if (hit.base_url && isKnownPreset) {
                              setAiBaseUrl(hit.base_url);
                              setLastPresetUrl(hit.base_url);
                            }
                            if (hit.default_model && !aiModel.trim()) setAiModel(hit.default_model);
                            if (hit.fast_model && !aiFastModel.trim()) setAiFastModel(hit.fast_model);
                            if (hit.protocol !== undefined) setAiProtocol(hit.protocol);
                            if (hit.requires_key === false) {
                              setAiProviderHint("localNoKey");
                            } else if (hit.supports_model_list === false) {
                              setAiProviderHint("noModelList");
                            } else {
                              setAiProviderHint("");
                            }
                          }
                          setAiDirty(true);
                        }}
                        className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                      >
                        <option value="custom">{t("dialogs.settings.aiSettings.customProvider")}</option>
                        {aiProviders.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                      <RhineButton size="compact" onClick={() => void detectLocal()}>
                        {t("dialogs.settings.aiSettings.detectLocal")}
                      </RhineButton>
                    </div>

                    <span className="text-[var(--text-secondary)]">
                      {t("dialogs.settings.aiSettings.protocol")}
                    </span>
                    <select
                      value={aiProtocol}
                      onChange={(e) => {
                        setAiProtocol(e.target.value);
                        setAiDirty(true);
                      }}
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                    >
                      {PROTOCOL_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {t(opt.labelKey)}
                        </option>
                      ))}
                    </select>

                    <span className="text-[var(--text-secondary)]">Base URL</span>
                    <input
                      value={aiBaseUrl}
                      onChange={(e) => {
                        setAiBaseUrl(e.target.value);
                        setAiDirty(true);
                      }}
                      placeholder="https://api.deepseek.com/v1"
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                    />

                    <span className="text-[var(--text-secondary)]">API Key</span>
                    <input
                      type="password"
                      value={aiApiKey}
                      onChange={(e) => {
                        setAiApiKey(e.target.value);
                        setAiDirty(true);
                      }}
                      placeholder={
                        aiKeyMasked
                          ? t("dialogs.settings.aiSettings.keySavedPlaceholder", { masked: aiKeyMasked })
                          : activePreset?.requires_key === false
                          ? t("dialogs.settings.aiSettings.localNoKeyPlaceholder")
                          : "sk-…"
                      }
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                    />

                    <span className="text-[var(--text-secondary)]">
                      {t("dialogs.settings.aiSettings.mainModel")}
                    </span>
                    <div className="flex items-center gap-2">
                      <input
                        value={aiModel}
                        onChange={(e) => {
                          setAiModel(e.target.value);
                          setAiDirty(true);
                        }}
                        placeholder={t("dialogs.settings.aiSettings.modelPlaceholder")}
                        className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                      />
                      <select
                        value=""
                        disabled={aiModels.length === 0}
                        onChange={(e) => {
                          if (e.target.value) handleModelSelect(e.target.value);
                        }}
                        className="w-[116px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 disabled:opacity-45"
                      >
                        <option value="">{t("dialogs.settings.aiSettings.selectOption")}</option>
                        {aiModels.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                      <RhineButton size="compact" disabled={aiFetchingModels} onClick={() => void fetchAiModels()}>
                        {aiFetchingModels
                          ? t("dialogs.settings.aiSettings.fetchingModels")
                          : t("dialogs.settings.aiSettings.fetchModels")}
                      </RhineButton>
                    </div>

                    <span className="text-[var(--text-secondary)]">
                      {t("dialogs.settings.aiSettings.fastModel")}
                    </span>
                    <div className="flex items-center gap-2">
                      <input
                        value={aiFastModel}
                        onChange={(e) => {
                          setAiFastModel(e.target.value);
                          setAiDirty(true);
                        }}
                        placeholder={t("dialogs.settings.aiSettings.fastModelPlaceholder")}
                        className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                      />
                      <select
                        value=""
                        disabled={aiModels.length === 0}
                        onChange={(e) => {
                          if (e.target.value) {
                            setAiFastModel(e.target.value);
                            setAiDirty(true);
                          }
                        }}
                        className="w-[116px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 disabled:opacity-45"
                      >
                        <option value="">{t("dialogs.settings.aiSettings.selectOption")}</option>
                        {aiModels.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {aiProviderHint && (
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      {t(`dialogs.settings.aiSettings.providerHints.${aiProviderHint}`)}
                    </div>
                  )}
                </div>

                {/* 卡片 2：参数配置 */}
                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.aiSettings.parameters")}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                    <RhineInput
                      label={t("dialogs.settings.aiSettings.maxTokens")}
                      type="number"
                      min={64}
                      max={131072}
                      value={aiMaxTokens}
                      onChange={(e) => {
                        setAiMaxTokens(Number(e.target.value));
                        setAiDirty(true);
                      }}
                      className="w-full"
                    />
                    <RhineInput
                      label={t("dialogs.settings.aiSettings.temperature")}
                      type="number"
                      min={0}
                      max={2}
                      step={0.1}
                      value={aiTemp}
                      onChange={(e) => {
                        setAiTemp(Number(e.target.value));
                        setAiDirty(true);
                      }}
                      className="w-full"
                    />
                    <RhineInput
                      label={t("dialogs.settings.aiSettings.contextWindow")}
                      type="number"
                      min={0}
                      step={4096}
                      value={aiContextWindow}
                      onChange={(e) => {
                        setAiContextWindow(Number(e.target.value));
                        setAiDirty(true);
                      }}
                      className="w-full"
                    />
                    <RhineInput
                      label={t("dialogs.settings.aiSettings.requestTimeout")}
                      type="number"
                      min={10}
                      max={300}
                      step={5}
                      value={aiTimeout}
                      onChange={(e) => {
                        setAiTimeout(Number(e.target.value));
                        setAiDirty(true);
                      }}
                      className="w-full"
                    />
                    <RhineInput
                      label={t("dialogs.settings.aiSettings.inputPrice")}
                      type="number"
                      step={0.01}
                      min={0}
                      value={aiPriceIn}
                      onChange={(e) => {
                        setAiPriceIn(Number(e.target.value));
                        setAiDirty(true);
                      }}
                      className="w-full"
                    />
                    <RhineInput
                      label={t("dialogs.settings.aiSettings.outputPrice")}
                      type="number"
                      step={0.01}
                      min={0}
                      value={aiPriceOut}
                      onChange={(e) => {
                        setAiPriceOut(Number(e.target.value));
                        setAiDirty(true);
                      }}
                      className="w-full"
                    />
                  </div>
                  <div className="flex flex-wrap items-center gap-4 pt-0.5">
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={aiSupportsImage}
                        onChange={(e) => {
                          setAiSupportsImage(e.target.checked);
                          setAiDirty(true);
                        }}
                        className="accent-[var(--primary)]"
                      />
                      {t("dialogs.settings.aiSettings.supportsImage")}
                    </label>
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={aiAllowLan}
                        onChange={(e) => {
                          setAiAllowLan(e.target.checked);
                          setAiDirty(true);
                        }}
                        className="accent-[var(--primary)]"
                      />
                      {t("dialogs.settings.aiSettings.allowLan")}
                    </label>
                  </div>
                </div>

                {/* 卡片 3：用量与诊断 */}
                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                      {t("dialogs.settings.aiSettings.usageDiagnostics")}
                    </div>
                    <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                      {aiUsageText}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <RhineButton size="compact" disabled={aiTesting} onClick={() => void testAiConnection()}>
                      {aiTesting
                        ? t("dialogs.settings.aiSettings.testing")
                        : t("dialogs.settings.aiSettings.testConnection")}
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => void togglePromptPreview()}>
                      {promptPreviewVisible
                        ? t("dialogs.settings.aiSettings.hidePrompt")
                        : t("dialogs.settings.aiSettings.showPrompt")}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      onClick={async () => {
                        try {
                          const res = await apiGet<{ items?: unknown[]; tools?: unknown[] }>("/api/ai/tools");
                          const count = res.items?.length ?? res.tools?.length ?? 0;
                          setAiStatus(t("dialogs.settings.aiSettings.toolsOk", { count }));
                          setAiStatusTone("success");
                        } catch (err) {
                          setAiStatus(t("dialogs.settings.aiSettings.detectFailed", { error: String(err) }));
                          setAiStatusTone("error");
                        }
                      }}
                    >
                      {t("dialogs.settings.aiSettings.checkTools")}
                    </RhineButton>
                  </div>

                  {aiStatus && (
                    <div
                      className={
                        aiStatusTone === "error"
                          ? "text-[var(--accent-red)]"
                          : "text-[var(--accent-green)]"
                      }
                      style={{ fontSize: "var(--fs-sm)" }}
                    >
                      {aiStatus}
                    </div>
                  )}

                  {promptPreviewVisible && (
                    <textarea
                      readOnly
                      rows={6}
                      value={promptPreviewText}
                      className="w-full p-2 rounded-[2px] bg-[var(--bg-dark)] border border-[var(--border)] text-[var(--text-secondary)] font-mono selectable outline-none"
                      style={{ fontSize: "var(--fs-sm)" }}
                    />
                  )}

                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {t("dialogs.settings.aiSettings.footerNote")}
                  </div>
                </div>
              </div>

  );
};
