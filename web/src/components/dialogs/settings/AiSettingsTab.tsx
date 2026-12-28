/**
 * 系统设置对话框「AI」分组面板：状态总览条 + 模型连接、操控权限安全、高级参数与工具诊断四张卡片。
 */

import React, { useMemo, useState } from "react";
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
  { value: "0.75", label: "75%（推荐）" },
  { value: "0.85", label: "85%" },
];

const COMPACT_MODE_OPTIONS = [
  { value: "extractive", label: "零费结构化提取" },
  { value: "fast_model", label: "轻量快模型智能摘要" },
];

function formatContextWindow(tokens: number): string {
  if (!tokens || tokens <= 0) return "自动";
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
        label: "本地免密",
        dotCls: "bg-[var(--accent-cyan)]",
        textCls: "text-[var(--accent-cyan)]",
      };
    }
    if (aiBaseUrl.trim() && aiModel.trim() && hasAnyKey) {
      return {
        label: "已就绪",
        dotCls: "bg-[var(--accent-green)]",
        textCls: "text-[var(--accent-green)]",
      };
    }
    return {
      label: "未配置",
      dotCls: "bg-[var(--accent-yellow)]",
      textCls: "text-[var(--accent-yellow)]",
    };
  }, [isLocalNoKey, aiBaseUrl, aiModel, hasAnyKey]);

  const effectiveCtxTokens = useMemo(() => {
    if (aiContextWindow > 0) return aiContextWindow;
    if (aiEffectiveContextWindow > 0) return aiEffectiveContextWindow;
    return inferLocalModelCapabilities(aiModel, aiProvider).context_window;
  }, [aiContextWindow, aiEffectiveContextWindow, aiModel, aiProvider]);

  const providerOptions = useMemo(() => {
    const hasCustom = aiProviders.some((p) => p.id === "custom");
    const mapped = aiProviders.map((p) => ({ value: p.id, label: p.name }));
    return hasCustom ? mapped : [{ value: "custom", label: "自定义服务商" }, ...mapped];
  }, [aiProviders]);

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
              <span className="text-[var(--text-bright)] font-mono truncate max-w-[240px]" title={aiModel || "未选择模型"}>
                {aiModel.trim() || "未选择主模型"}
              </span>
              <RhineBadge tone="neutral">{`上下文 ${formatContextWindow(effectiveCtxTokens)}`}</RhineBadge>
              <RhineBadge tone={aiSupportsImage ? "cyan" : "neutral"}>
                {aiSupportsImage ? "支持截图识别" : "仅文本"}
              </RhineBadge>
            </div>
            <div className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
              {aiUsageText || "今日用量：暂无记录"}
            </div>
          </div>

          <RhineButton
            variant="primary"
            size="compact"
            disabled={aiTesting}
            onClick={() => void testAiConnection()}
            className="shrink-0 px-3 py-1"
          >
            {aiTesting ? "测试中…" : "测试连接"}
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
            模型连接
          </div>
          <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            日常必配
          </span>
        </div>

        <div className="grid grid-cols-[84px_1fr] gap-x-3 gap-y-2 items-center">
          <span className="text-[var(--text-secondary)]">服务商</span>
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <RhineSelect
              value={aiProvider}
              onChange={handleProviderChange}
              options={providerOptions}
              ariaLabel="选择 AI 服务商"
              className="flex-1 min-w-[160px]"
            />
            {activePreset?.key_url && (
              <a
                href={activePreset.key_url}
                target="_blank"
                rel="noopener noreferrer"
                className="shrink-0 text-[var(--primary)] hover:underline whitespace-nowrap"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                获取 API Key ↗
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
                    ? "本地服务无需 API Key"
                    : aiKeyMasked
                    ? `已保存（${aiKeyMasked}），留空保留原密钥`
                    : "sk-…"
                }
                className="w-full h-[28px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] pl-2 pr-8 text-[var(--text-primary)] outline-none focus:border-[var(--primary)] disabled:opacity-55 disabled:cursor-not-allowed"
              />
              <button
                type="button"
                disabled={isLocalNoKey}
                onClick={() => setShowKey((v) => !v)}
                aria-label={showKey ? "隐藏 API Key" : "显示 API Key"}
                title={showKey ? "隐藏 API Key" : "显示 API Key"}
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
              {aiClearingKey ? "清除中…" : "清除密钥"}
            </RhineButton>
          </div>

          <span className="text-[var(--text-secondary)]">主模型</span>
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <input
              value={aiModel}
              onChange={(e) => {
                setAiModel(e.target.value);
                setAiDirty(true);
              }}
              placeholder="输入或从右侧选择模型名"
              className="flex-1 min-w-[140px] h-[28px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            />
            <RhineSelect
              value=""
              disabled={aiModels.length === 0}
              onChange={(val) => {
                if (val) handleModelSelect(val);
              }}
              options={modelSelectOptions}
              placeholder={aiModels.length > 0 ? "已拉取列表" : "暂无列表"}
              ariaLabel="从已拉取列表选择主模型"
              className="w-[136px] shrink-0"
            />
            <RhineButton
              size="compact"
              disabled={aiFetchingModels}
              onClick={() => void fetchAiModels()}
              className="shrink-0 h-[28px]"
            >
              {aiFetchingModels ? "拉取中…" : "拉取模型"}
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
          操控权限、安全与交互
        </div>

        <div className="space-y-1.5">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            默认执行模式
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
              分级确认（推荐）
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
              Copilot 自动执行
            </button>
          </div>
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {aiExecutionMode === "confirm"
              ? "读取与查询自动执行；写库、改配置及游戏内操作先弹窗由你确认。"
              : "常规查询与小批量修改自动执行；涉及安全红线的操作仍会强制弹窗确认。"}
          </div>
        </div>

        <div
          className="p-2.5 rounded-[2px] border border-[var(--accent-yellow)]/55 bg-[var(--accent-yellow)]/8 text-[var(--text-primary)] space-y-1"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <div className="font-semibold text-[var(--accent-yellow)]">安全红线（不可绕过）</div>
          <ul className="list-disc pl-4 space-y-0.5 text-[var(--text-secondary)]">
            <li>删除数据、单次批量改 &gt;10 条、游戏内 ESI 操作（设航点/开窗）即使开启自动模式也强制人工确认；</li>
            <li>绝不申请任何花钱/交易/签合同/资产写权限；</li>
            <li>所有写库操作支持一键撤销并保留审计记录。</li>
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
            <span className="text-[var(--text-primary)]">上下文自动压缩</span>
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pl-6">
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
                触发阈值
              </span>
              <RhineSelect
                value={thresholdValue}
                disabled={!aiAutoCompactEnabled}
                onChange={(val) => {
                  setAiAutoCompactThreshold(Number(val));
                  setAiDirty(true);
                }}
                options={COMPACT_THRESHOLD_OPTIONS}
                ariaLabel="自动压缩触发阈值"
                className="flex-1"
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
                压缩方式
              </span>
              <RhineSelect
                value={aiCompactMode}
                disabled={!aiAutoCompactEnabled}
                onChange={(val) => {
                  setAiCompactMode(val as AiCompactMode);
                  setAiDirty(true);
                }}
                options={COMPACT_MODE_OPTIONS}
                ariaLabel="自动压缩方式"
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
            <span>独立窗口默认置顶</span>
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
            <span>弹出独立窗口时自动收起侧栏</span>
          </label>
        </div>
      </div>

      <AiAdvancedParamsCard ai={ai} modelSelectOptions={modelSelectOptions} />
      <AiDiagnosticsCard ai={ai} />
    </div>
  );
};
