/**
 * AI 设置高级卡片组件：本地模型探测、视觉开关、高级模型参数以及工具能力与审计日志卡片。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
import { RhineBadge, RhineButton, RhineInput, RhineSelect } from "../../ui/RhineControls";
import { PROTOCOL_OPTIONS } from "./helpers";
import type { AiSettingsController } from "./useAiSettings";

function describeTemperature(temp: number): string {
  if (temp <= 0.3) return i18n.t("dialogs.settings.aiSettings.tempStrict");
  if (temp <= 0.8) return i18n.t("dialogs.settings.aiSettings.tempBalanced");
  return i18n.t("dialogs.settings.aiSettings.tempCreative");
}

function groupToolNames(names: string[]): Array<{ label: string; count: number; items: string[] }> {
  const buckets: Array<{ label: string; prefixes: string[]; items: string[] }> = [
    { label: i18n.t("dialogs.settings.aiSettings.toolGroupIndustry"), prefixes: ["industry", "plan", "blueprint", "bp_", "prod", "manufacture", "queue"], items: [] },
    { label: i18n.t("dialogs.settings.aiSettings.toolGroupMarket"), prefixes: ["market", "price", "order", "trade", "arbitrage", "stale"], items: [] },
    { label: i18n.t("dialogs.settings.aiSettings.toolGroupContract"), prefixes: ["contract"], items: [] },
    { label: i18n.t("dialogs.settings.aiSettings.toolGroupCourier"), prefixes: ["courier", "haul", "freight", "shipping"], items: [] },
    { label: i18n.t("dialogs.settings.aiSettings.toolGroupUi"), prefixes: ["ui", "nav", "navigate", "page", "window", "view", "theme", "tab"], items: [] },
    { label: i18n.t("dialogs.settings.aiSettings.toolGroupEsi"), prefixes: ["esi", "waypoint", "open_window", "char", "character"], items: [] },
  ];
  const others: string[] = [];

  for (const name of names) {
    const low = name.toLowerCase();
    const hit = buckets.find((b) => b.prefixes.some((p) => low.startsWith(p) || low.includes(`_${p}`)));
    if (hit) hit.items.push(name);
    else others.push(name);
  }

  const out = buckets
    .filter((b) => b.items.length > 0)
    .map((b) => ({ label: b.label, count: b.items.length, items: b.items }));
  if (others.length > 0) {
    out.push({ label: i18n.t("dialogs.settings.aiSettings.toolGroupOther"), count: others.length, items: others });
  }
  return out;
}

function formatAuditTime(ts?: string): string {
  if (!ts) return "—";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString(i18n.language || "zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** 本地模型服务探测按钮：触发自动识别本机 Ollama / LM Studio 服务。 */
export const AiLocalDetectButton: React.FC<{ onDetect: () => Promise<void> | void }> = ({ onDetect }) => {
  const { t } = useTranslation();
  return (
    <RhineButton size="compact" onClick={() => void onDetect()} className="shrink-0">
      {t("dialogs.settings.aiSettings.detectLocalFull")}
    </RhineButton>
  );
};

/** 视觉能力开关与服务商补充提示块。 */
export const AiVisionCapabilityRow: React.FC<{
  supportsImage: boolean;
  providerHint: string;
  onToggleImage: (checked: boolean) => void;
}> = ({ supportsImage, providerHint, onToggleImage }) => {
  const { t } = useTranslation();
  return (
    <>
      <label className="flex items-start gap-2 pt-1.5 border-t border-[var(--border)]/60 cursor-pointer">
        <input
          type="checkbox"
          checked={supportsImage}
          onChange={(e) => onToggleImage(e.target.checked)}
          className="mt-0.5 accent-[var(--primary)]"
        />
        <span className="space-y-0.5">
          <span className="block text-[var(--text-primary)]">{t("dialogs.settings.aiSettings.allowImageTitle")}</span>
          <span className="block text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("dialogs.settings.aiSettings.allowImageDesc")}
          </span>
        </span>
      </label>

      {providerHint && (
        <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
          {providerHint === "localNoKey" && t("dialogs.settings.aiSettings.hintLocalNoKey")}
          {providerHint === "noModelList" && t("dialogs.settings.aiSettings.hintNoModelList")}
          {providerHint === "localDetected" && t("dialogs.settings.aiSettings.hintLocalDetected")}
        </div>
      )}
    </>
  );
};

/** 卡片 3：高级模型参数（默认折叠），覆盖协议驱动、快模型、温度、窗口与计费。 */
export const AiAdvancedParamsCard: React.FC<{
  ai: AiSettingsController;
  modelSelectOptions: Array<{ value: string; label: string }>;
}> = ({ ai, modelSelectOptions }) => {
  const { t } = useTranslation();
  const {
    aiProtocol,
    setAiProtocol,
    aiEffectiveProtocol,
    aiFastModel,
    setAiFastModel,
    aiModels,
    aiMaxTokens,
    setAiMaxTokens,
    aiTemp,
    setAiTemp,
    aiContextWindow,
    setAiContextWindow,
    aiTimeout,
    setAiTimeout,
    aiAllowLan,
    setAiAllowLan,
    aiPriceIn,
    setAiPriceIn,
    aiPriceOut,
    setAiPriceOut,
    setAiDirty,
  } = ai;

  const protocolOptions = useMemo(
    () =>
      PROTOCOL_OPTIONS.map((opt) => ({
        value: opt.value,
        label:
          opt.value === "" && aiEffectiveProtocol
            ? t("dialogs.settings.aiSettings.protocolCurrent", {
                label: t(opt.labelKey),
                current: aiEffectiveProtocol,
              })
            : t(opt.labelKey),
      })),
    [t, aiEffectiveProtocol]
  );

  return (
    <details className="group bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
      <summary
        className="px-3 py-2.5 cursor-pointer select-none flex items-center justify-between text-[var(--text-bright)] font-semibold hover:bg-[var(--bg-hover)]/40"
        style={{ fontSize: "var(--fs-md)" }}
      >
        <span>{t("dialogs.settings.aiSettings.advancedParamsTitle")}</span>
        <span className="text-[var(--text-secondary)] font-normal" style={{ fontSize: "var(--fs-sm)" }}>
          {t("dialogs.settings.aiSettings.advancedParamsSubtitle")}
        </span>
      </summary>
      <div className="px-3 pb-3 pt-2 border-t border-[var(--border)]/60 space-y-3">
        <div className="grid grid-cols-[96px_1fr] gap-x-3 gap-y-2 items-center">
          <span className="text-[var(--text-secondary)]">{t("dialogs.settings.aiSettings.protocol")}</span>
          <RhineSelect
            value={aiProtocol}
            onChange={(val) => {
              setAiProtocol(val);
              setAiDirty(true);
            }}
            options={protocolOptions}
            ariaLabel={t("dialogs.settings.aiSettings.selectProtocolAria")}
            className="w-full"
          />

          <span className="text-[var(--text-secondary)]">{t("dialogs.settings.aiSettings.fastModelShort")}</span>
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <input
                value={aiFastModel}
                onChange={(e) => {
                  setAiFastModel(e.target.value);
                  setAiDirty(true);
                }}
                placeholder={t("dialogs.settings.aiSettings.fastModelPlaceholderNew")}
                className="flex-1 h-[28px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              />
              <RhineSelect
                value=""
                disabled={aiModels.length === 0}
                onChange={(val) => {
                  if (val) {
                    setAiFastModel(val);
                    setAiDirty(true);
                  }
                }}
                options={modelSelectOptions}
                placeholder={t("dialogs.settings.aiSettings.selectPlaceholder")}
                ariaLabel={t("dialogs.settings.aiSettings.selectFastModelAria")}
                className="w-[120px] shrink-0"
              />
            </div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.settings.aiSettings.fastModelHint")}
            </div>
          </div>

          <span className="text-[var(--text-secondary)]">Temperature</span>
          <div className="flex items-center gap-3">
            <input
              type="range"
              min={0}
              max={1.5}
              step={0.1}
              value={Math.min(1.5, Math.max(0, Number(aiTemp) || 0))}
              onChange={(e) => {
                setAiTemp(Number(e.target.value));
                setAiDirty(true);
              }}
              className="flex-1 accent-[var(--primary)] cursor-pointer"
            />
            <span className="w-[34px] text-right font-mono tabular-nums text-[var(--text-primary)]">
              {(Number(aiTemp) || 0).toFixed(1)}
            </span>
            <RhineBadge tone={aiTemp <= 0.3 ? "cyan" : aiTemp <= 0.8 ? "green" : "yellow"} className="shrink-0">
              {describeTemperature(Number(aiTemp) || 0)}
            </RhineBadge>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
          <RhineInput
            label="Max Tokens"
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
          <div className="space-y-0.5">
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
            <div className="text-[var(--text-secondary)] pl-1" style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.settings.aiSettings.contextWindowAutoHint")}
            </div>
          </div>
          <RhineInput
            label={t("dialogs.settings.aiSettings.timeoutLabel")}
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
            label={t("dialogs.settings.aiSettings.inputPriceShort")}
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
            label={t("dialogs.settings.aiSettings.outputPriceShort")}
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

        <label className="flex items-center gap-2 cursor-pointer pt-0.5">
          <input
            type="checkbox"
            checked={aiAllowLan}
            onChange={(e) => {
              setAiAllowLan(e.target.checked);
              setAiDirty(true);
            }}
            className="accent-[var(--primary)]"
          />
          <span>{t("dialogs.settings.aiSettings.allowLanDesc")}</span>
        </label>
      </div>
    </details>
  );
};

/** 卡片 4：工具能力与诊断（默认折叠），含工具分组、System Prompt 预览与操作审计日志。 */
export const AiDiagnosticsCard: React.FC<{ ai: AiSettingsController }> = ({ ai }) => {
  const { t } = useTranslation();
  const {
    aiToolNames,
    aiToolsLoading,
    aiToolsLoaded,
    promptPreviewVisible,
    promptPreviewText,
    aiAuditItems,
    aiAuditLoading,
    loadDiagnostics,
    togglePromptPreview,
  } = ai;

  const toolGroups = useMemo(() => groupToolNames(aiToolNames), [aiToolNames]);

  return (
    <details
      className="group bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
      onToggle={(e) => {
        if ((e.currentTarget as HTMLDetailsElement).open && !aiToolsLoaded && !aiToolsLoading) {
          void loadDiagnostics();
        }
      }}
    >
      <summary
        className="px-3 py-2.5 cursor-pointer select-none flex items-center justify-between text-[var(--text-bright)] font-semibold hover:bg-[var(--bg-hover)]/40"
        style={{ fontSize: "var(--fs-md)" }}
      >
        <span>{t("dialogs.settings.aiSettings.diagnosticsTitle")}</span>
        <span className="text-[var(--text-secondary)] font-normal" style={{ fontSize: "var(--fs-sm)" }}>
          {t("dialogs.settings.aiSettings.diagnosticsSubtitle")}
        </span>
      </summary>
      <div className="px-3 pb-3 pt-2 border-t border-[var(--border)]/60 space-y-3">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <div className="text-[var(--text-primary)] font-medium">
              {t("dialogs.settings.aiSettings.availableToolsLabel", {
                value: aiToolsLoading
                  ? t("dialogs.settings.aiSettings.loadingEllipsis")
                  : t("dialogs.settings.aiSettings.toolsCount", { count: aiToolNames.length }),
              })}
            </div>
            <div className="flex items-center gap-2">
              <RhineButton size="compact" disabled={aiToolsLoading} onClick={() => void loadDiagnostics()}>
                {t("dialogs.settings.aiSettings.refresh")}
              </RhineButton>
              <RhineButton size="compact" onClick={() => void togglePromptPreview()}>
                {promptPreviewVisible
                  ? t("dialogs.settings.aiSettings.hideSystemPrompt")
                  : t("dialogs.settings.aiSettings.showSystemPrompt")}
              </RhineButton>
            </div>
          </div>
          {toolGroups.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {toolGroups.map((g) => (
                <RhineBadge key={g.label} tone="neutral">
                  {`${g.label} ${g.count}`}
                </RhineBadge>
              ))}
            </div>
          )}
        </div>

        {promptPreviewVisible && (
          <textarea
            readOnly
            rows={6}
            value={promptPreviewText}
            className="w-full p-2 rounded-[2px] bg-[var(--bg-dark)] border border-[var(--border)] text-[var(--text-secondary)] font-mono selectable outline-none"
            style={{ fontSize: "var(--fs-sm)" }}
          />
        )}

        <div className="space-y-1.5 pt-1 border-t border-[var(--border)]/60">
          <div className="text-[var(--text-primary)] font-medium">{t("dialogs.settings.aiSettings.recentAuditLogs")}</div>
          {aiAuditLoading ? (
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.settings.aiSettings.loadingAuditLogs")}
            </div>
          ) : aiAuditItems.length === 0 ? (
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.settings.aiSettings.noAuditLogs")}
            </div>
          ) : (
            <div className="max-h-[180px] overflow-y-auto border border-[var(--border)] rounded-[2px] divide-y divide-[var(--border)]/60">
              {aiAuditItems.slice(0, 30).map((item, idx) => (
                <div
                  key={`${item.ts || "audit"}-${idx}`}
                  className="px-2.5 py-1.5 flex items-center gap-2 text-[var(--text-primary)]"
                  style={{ fontSize: "var(--fs-sm)" }}
                >
                  <span className="shrink-0 text-[var(--text-secondary)] tabular-nums w-[82px]">
                    {formatAuditTime(item.ts)}
                  </span>
                  <RhineBadge tone="primary" className="shrink-0">
                    {item.kind || t("dialogs.settings.aiSettings.auditActionDefault")}
                  </RhineBadge>
                  <span className="flex-1 min-w-0 truncate text-[var(--text-secondary)]" title={item.note || ""}>
                    {item.note || "—"}
                  </span>
                  {item.undone && (
                    <RhineBadge tone="yellow" className="shrink-0">
                      {t("dialogs.settings.aiSettings.auditUndone")}
                    </RhineBadge>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </details>
  );
};
