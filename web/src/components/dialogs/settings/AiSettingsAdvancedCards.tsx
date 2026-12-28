/**
 * AI 设置高级卡片组件：本地模型探测、视觉开关、高级模型参数以及工具能力与审计日志卡片。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineInput, RhineSelect } from "../../ui/RhineControls";
import { PROTOCOL_OPTIONS } from "./helpers";
import type { AiSettingsController } from "./useAiSettings";

function describeTemperature(temp: number): string {
  if (temp <= 0.3) return "严谨算账";
  if (temp <= 0.8) return "均衡分析";
  return "发散创意";
}

function groupToolNames(names: string[]): Array<{ label: string; count: number; items: string[] }> {
  const buckets: Array<{ label: string; prefixes: string[]; items: string[] }> = [
    { label: "工业", prefixes: ["industry", "plan", "blueprint", "bp_", "prod", "manufacture", "queue"], items: [] },
    { label: "市场", prefixes: ["market", "price", "order", "trade", "arbitrage", "stale"], items: [] },
    { label: "合同", prefixes: ["contract"], items: [] },
    { label: "快递", prefixes: ["courier", "haul", "freight", "shipping"], items: [] },
    { label: "界面遥控", prefixes: ["ui", "nav", "navigate", "page", "window", "view", "theme", "tab"], items: [] },
    { label: "ESI 联动", prefixes: ["esi", "waypoint", "open_window", "char", "character"], items: [] },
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
    out.push({ label: "其他", count: others.length, items: others });
  }
  return out;
}

function formatAuditTime(ts?: string): string {
  if (!ts) return "—";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** 本地模型服务探测按钮：触发自动识别本机 Ollama / LM Studio 服务。 */
export const AiLocalDetectButton: React.FC<{ onDetect: () => Promise<void> | void }> = ({ onDetect }) => (
  <RhineButton size="compact" onClick={() => void onDetect()} className="shrink-0">
    探测本地 Ollama/LM Studio
  </RhineButton>
);

/** 视觉能力开关与服务商补充提示块。 */
export const AiVisionCapabilityRow: React.FC<{
  supportsImage: boolean;
  providerHint: string;
  onToggleImage: (checked: boolean) => void;
}> = ({ supportsImage, providerHint, onToggleImage }) => (
  <>
    <label className="flex items-start gap-2 pt-1.5 border-t border-[var(--border)]/60 cursor-pointer">
      <input
        type="checkbox"
        checked={supportsImage}
        onChange={(e) => onToggleImage(e.target.checked)}
        className="mt-0.5 accent-[var(--primary)]"
      />
      <span className="space-y-0.5">
        <span className="block text-[var(--text-primary)]">允许截图粘贴（视觉支持）</span>
        <span className="block text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
          开启后可在 AI 对话框直接 Ctrl+V 粘贴截图
        </span>
      </span>
    </label>

    {providerHint && (
      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
        {providerHint === "localNoKey" && "当前为本地服务预设，无需填写 API Key。"}
        {providerHint === "noModelList" && "该服务商不支持自动拉取模型列表，请手动输入模型名称。"}
        {providerHint === "localDetected" && "已自动填入本地服务地址，保存后即可使用。"}
      </div>
    )}
  </>
);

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
            ? `${t(opt.labelKey)}（当前：${aiEffectiveProtocol}）`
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
        <span>高级模型参数</span>
        <span className="text-[var(--text-secondary)] font-normal" style={{ fontSize: "var(--fs-sm)" }}>
          协议、快模型、温度与计费
        </span>
      </summary>
      <div className="px-3 pb-3 pt-2 border-t border-[var(--border)]/60 space-y-3">
        <div className="grid grid-cols-[96px_1fr] gap-x-3 gap-y-2 items-center">
          <span className="text-[var(--text-secondary)]">协议驱动</span>
          <RhineSelect
            value={aiProtocol}
            onChange={(val) => {
              setAiProtocol(val);
              setAiDirty(true);
            }}
            options={protocolOptions}
            ariaLabel="选择 API 协议驱动"
            className="w-full"
          />

          <span className="text-[var(--text-secondary)]">轻量快模型</span>
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <input
                value={aiFastModel}
                onChange={(e) => {
                  setAiFastModel(e.target.value);
                  setAiDirty(true);
                }}
                placeholder="留空则沿用主模型"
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
                placeholder="选择"
                ariaLabel="从已拉取列表选择轻量快模型"
                className="w-[120px] shrink-0"
              />
            </div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              用于自动压缩摘要与会话命名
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
              label="上下文窗口"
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
              0 = 自动探测
            </div>
          </div>
          <RhineInput
            label="超时（秒）"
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
            label="输入单价(¥/M)"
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
            label="输出单价(¥/M)"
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
          <span>允许连接局域网私网地址（如 192.168.x.x）</span>
        </label>
      </div>
    </details>
  );
};

/** 卡片 4：工具能力与诊断（默认折叠），含工具分组、System Prompt 预览与操作审计日志。 */
export const AiDiagnosticsCard: React.FC<{ ai: AiSettingsController }> = ({ ai }) => {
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
        <span>工具能力与诊断</span>
        <span className="text-[var(--text-secondary)] font-normal" style={{ fontSize: "var(--fs-sm)" }}>
          工具分组、System Prompt 与审计日志
        </span>
      </summary>
      <div className="px-3 pb-3 pt-2 border-t border-[var(--border)]/60 space-y-3">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <div className="text-[var(--text-primary)] font-medium">
              可用工具：{aiToolsLoading ? "加载中…" : `${aiToolNames.length} 个`}
            </div>
            <div className="flex items-center gap-2">
              <RhineButton size="compact" disabled={aiToolsLoading} onClick={() => void loadDiagnostics()}>
                刷新
              </RhineButton>
              <RhineButton size="compact" onClick={() => void togglePromptPreview()}>
                {promptPreviewVisible ? "隐藏 System Prompt" : "查看 System Prompt"}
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
          <div className="text-[var(--text-primary)] font-medium">最近操作审计日志</div>
          {aiAuditLoading ? (
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              加载审计日志中…
            </div>
          ) : aiAuditItems.length === 0 ? (
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              暂无操作审计记录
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
                    {item.kind || "操作"}
                  </RhineBadge>
                  <span className="flex-1 min-w-0 truncate text-[var(--text-secondary)]" title={item.note || ""}>
                    {item.note || "—"}
                  </span>
                  {item.undone && (
                    <RhineBadge tone="yellow" className="shrink-0">
                      已撤销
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
