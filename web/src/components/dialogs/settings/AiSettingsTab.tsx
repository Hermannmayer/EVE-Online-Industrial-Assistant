/**
 * 系统设置对话框「AI」分组面板。
 */

import React from "react";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { apiGet } from "../../../lib/api";
import { PROTOCOL_OPTIONS } from "./helpers";
import type { AiSettingsController } from "./useAiSettings";

export const AiSettingsTab: React.FC<{ ai: AiSettingsController }> = ({ ai }) => {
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
                    连接与模型
                  </div>

                  <div className="grid grid-cols-[84px_1fr] gap-x-3 gap-y-2 items-center">
                    <span className="text-[var(--text-secondary)]">供应商</span>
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
                              setAiProviderHint("本地模型免密钥运行；如服务在局域网其他机器，请勾选「允许局域网地址」。");
                            } else if (hit.supports_model_list === false) {
                              setAiProviderHint("该供应商可能不提供 /models 接口，可直接填写模型名。");
                            } else {
                              setAiProviderHint("");
                            }
                          }
                          setAiDirty(true);
                        }}
                        className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                      >
                        <option value="custom">自定义 (OpenAI 兼容)</option>
                        {aiProviders.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                      <RhineButton size="compact" onClick={() => void detectLocal()}>
                        检测本地模型
                      </RhineButton>
                    </div>

                    <span className="text-[var(--text-secondary)]">协议驱动</span>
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
                          {opt.label}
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
                          ? `已存 ${aiKeyMasked}（留空不改）`
                          : activePreset?.requires_key === false
                          ? "本地服务无需 API Key"
                          : "sk-…"
                      }
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                    />

                    <span className="text-[var(--text-secondary)]">主模型</span>
                    <div className="flex items-center gap-2">
                      <input
                        value={aiModel}
                        onChange={(e) => {
                          setAiModel(e.target.value);
                          setAiDirty(true);
                        }}
                        placeholder="手动输入或从列表选择"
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
                        <option value="">选择 ▾</option>
                        {aiModels.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                      <RhineButton size="compact" disabled={aiFetchingModels} onClick={() => void fetchAiModels()}>
                        {aiFetchingModels ? "获取中…" : "获取模型"}
                      </RhineButton>
                    </div>

                    <span className="text-[var(--text-secondary)]">轻量模型</span>
                    <div className="flex items-center gap-2">
                      <input
                        value={aiFastModel}
                        onChange={(e) => {
                          setAiFastModel(e.target.value);
                          setAiDirty(true);
                        }}
                        placeholder="留空同主模型"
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
                        <option value="">选择 ▾</option>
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
                      {aiProviderHint}
                    </div>
                  )}
                </div>

                {/* 卡片 2：参数配置 */}
                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    参数配置
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                    <RhineInput
                      label="输出上限"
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
                      label="温度"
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
                    <RhineInput
                      label="请求超时 (秒)"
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
                      label="输入价 (¥/百万)"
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
                      label="输出价 (¥/百万)"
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
                      支持图片输入（多模态）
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
                      允许局域网地址
                    </label>
                  </div>
                </div>

                {/* 卡片 3：用量与诊断 */}
                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                      用量与诊断
                    </div>
                    <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                      {aiUsageText}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <RhineButton size="compact" disabled={aiTesting} onClick={() => void testAiConnection()}>
                      {aiTesting ? "测试中…" : "测试连接"}
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => void togglePromptPreview()}>
                      {promptPreviewVisible ? "收起 Prompt" : "预览 Prompt"}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      onClick={async () => {
                        try {
                          const res = await apiGet<{ items?: unknown[]; tools?: unknown[] }>("/api/ai/tools");
                          const count = res.items?.length ?? res.tools?.length ?? 0;
                          setAiStatus(`AI 工具注册正常，当前可用只读工具数：${count}`);
                        } catch (err) {
                          setAiStatus(`检测失败: ${String(err)}`);
                        }
                      }}
                    >
                      检测工具链
                    </RhineButton>
                  </div>

                  {aiStatus && (
                    <div
                      className={
                        /失败|异常|错误/.test(aiStatus)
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
                    默认只读，写操作需经确认。密钥按系统账户加密保存。
                  </div>
                </div>
              </div>

  );
};
