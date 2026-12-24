/**
 * 莱茵系统设置对话框：4 分组（常规 / 主题 / AI 配置 / 备份与还原），1:1 复刻 SettingsDialog.qml。
 */

import React, { useEffect, useState } from "react";
import { RhineDialog } from "../ui/RhineDialog";
import { InitWizardDialog } from "./ExtendedDialogs";
import { RhineButton, RhineInput } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { ACCENT_PRESETS, type BgMode, type LogoStyle, type TransitionMode } from "../../theme/tokens";
import { apiGet, apiSend } from "../../lib/api";

interface BackupEntry {
  filename?: string;
  path?: string;
  mtime?: number | string;
  size?: number;
  size_kb?: number;
  created_at?: string;
}

type BackupItem = BackupEntry | string;

interface AiProviderPreset {
  id: string;
  name: string;
  base_url: string;
  default_model: string;
}

interface AiConfigResp {
  configured: boolean;
  provider: string;
  base_url: string;
  model: string;
  models: string[];
  api_key_masked: string;
  has_api_key: boolean;
  max_tokens: number;
  temperature: number;
  price_in: number;
  price_out: number;
  context_window: number;
  supports_image: boolean;
  allow_lan: boolean;
  providers: AiProviderPreset[];
}

export const SettingsDialog: React.FC = () => {
  const open = useShellStore((s) => s.activeDialog === "settings");
  const initialTab = useShellStore((s) => s.settingsInitialTab);
  const closeDialog = useShellStore((s) => s.closeDialog);
  const themeId = useShellStore((s) => s.themeId);
  const rhine = useShellStore((s) => s.rhine);
  const fontSize = useShellStore((s) => s.fontSize);
  const autoUpdateEnabled = useShellStore((s) => s.autoUpdateEnabled);
  const updateInterval = useShellStore((s) => s.updateInterval);
  const settingsRaw = useShellStore((s) => s.settingsRaw);
  const setThemeId = useShellStore((s) => s.setThemeId);
  const setRhineOption = useShellStore((s) => s.setRhineOption);
  const setFontSize = useShellStore((s) => s.setFontSize);
  const triggerTransitionPreview = useShellStore((s) => s.triggerTransitionPreview);
  const pushToast = useShellStore((s) => s.pushToast);

  const [tab, setTab] = useState(initialTab);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [intervalDraft, setIntervalDraft] = useState(updateInterval);
  const [fontDraft, setFontDraft] = useState(fontSize);
  const [autoDraft, setAutoDraft] = useState(autoUpdateEnabled);

  // Backup state
  const [backups, setBackups] = useState<BackupItem[]>([]);
  const [backupDir, setBackupDir] = useState("");
  const [autoBackup, setAutoBackup] = useState(true);
  const [backupKeep, setBackupKeep] = useState(10);

  // AI config state
  const [aiProviders, setAiProviders] = useState<AiProviderPreset[]>([]);
  const [aiProvider, setAiProvider] = useState("custom");
  const [aiBaseUrl, setAiBaseUrl] = useState("https://api.deepseek.com/v1");
  const [aiModel, setAiModel] = useState("deepseek-chat");
  const [aiModels, setAiModels] = useState<string[]>([]);
  const [aiApiKey, setAiApiKey] = useState("");
  const [aiKeyMasked, setAiKeyMasked] = useState("");
  const [aiMaxTokens, setAiMaxTokens] = useState(8192);
  const [aiTemp, setAiTemp] = useState(0.3);
  const [aiContextWindow, setAiContextWindow] = useState(0);
  const [aiSupportsImage, setAiSupportsImage] = useState(false);
  const [aiAllowLan, setAiAllowLan] = useState(false);
  const [aiPriceIn, setAiPriceIn] = useState(0);
  const [aiPriceOut, setAiPriceOut] = useState(0);
  const [aiStatus, setAiStatus] = useState("");
  const [aiTesting, setAiTesting] = useState(false);

  const generalDirty =
    intervalDraft !== updateInterval || fontDraft !== fontSize || autoDraft !== autoUpdateEnabled;

  useEffect(() => {
    if (!open) return;
    setTab(initialTab);
    setIntervalDraft(updateInterval);
    setFontDraft(fontSize);
    setAutoDraft(autoUpdateEnabled);
    setAutoBackup(Boolean(settingsRaw.backup_enabled ?? true));
    setBackupKeep(Number(settingsRaw.backup_keep ?? 10) || 10);
    setAiStatus("");
    setAiApiKey("");

    void apiGet<{ backup_dir: string; items: BackupItem[] }>("/api/system/backups")
      .then((res) => {
        setBackupDir(res.backup_dir || "");
        setBackups(res.items || []);
      })
      .catch(() => {});

    void apiGet<AiConfigResp>("/api/ai/config")
      .then((cfg) => {
        setAiProviders(cfg.providers || []);
        setAiProvider(cfg.provider || "custom");
        setAiBaseUrl(cfg.base_url || "");
        setAiModel(cfg.model || "");
        setAiModels(cfg.models || []);
        setAiKeyMasked(cfg.api_key_masked || "");
        setAiMaxTokens(cfg.max_tokens || 8192);
        setAiTemp(cfg.temperature ?? 0.3);
        setAiContextWindow(cfg.context_window || 0);
        setAiSupportsImage(Boolean(cfg.supports_image));
        setAiAllowLan(Boolean(cfg.allow_lan));
        setAiPriceIn(Number(cfg.price_in ?? 0));
        setAiPriceOut(Number(cfg.price_out ?? 0));
      })
      .catch(() => {});
  }, [open, initialTab]);

  const applyGeneral = async () => {
    try {
      setFontSize(fontDraft);
      await apiSend("PATCH", "/api/system/settings", {
        auto_update_enabled: autoDraft,
        update_interval: intervalDraft,
        font_size: fontDraft,
      });
      useShellStore.setState((st) => ({
        autoUpdateEnabled: autoDraft,
        updateInterval: intervalDraft,
        settingsRaw: { ...st.settingsRaw, auto_update_enabled: autoDraft, update_interval: intervalDraft, font_size: fontDraft },
      }));
      pushToast("系统设置", "常规设置已保存", "success");
    } catch (err) {
      pushToast("保存失败", String(err), "error");
    }
  };

  const applyAiConfig = async () => {
    await apiSend("PATCH", "/api/ai/config", {
      provider: aiProvider,
      base_url: aiBaseUrl,
      model: aiModel,
      models: aiModels,
      api_key: aiApiKey || undefined,
      max_tokens: aiMaxTokens,
      temperature: aiTemp,
      context_window: aiContextWindow,
      supports_image: aiSupportsImage,
      allow_lan: aiAllowLan,
      price_in: aiPriceIn,
      price_out: aiPriceOut,
    });
    useShellStore.setState((st) => ({ eventVersion: { ...st.eventVersion, settings_changed: (st.eventVersion.settings_changed || 0) + 1 } }));
    setAiApiKey("");
    setAiStatus("AI 配置已保存");
    pushToast("AI 配置", "已保存模型与供应商配置", "success");
  };

  const detectLocal = async () => {
    setAiStatus("正在探测本机 Ollama / LM Studio...");
    try {
      const res = await apiGet<{ items: { name?: string; base_url?: string; models?: string[] }[] }>(
        "/api/ai/detect-local"
      );
      if (res.items && res.items.length > 0) {
        const hit = res.items[0];
        if (hit.base_url) setAiBaseUrl(hit.base_url);
        if (hit.models && hit.models.length > 0) {
          setAiModels(hit.models);
          setAiModel(hit.models[0]);
        }
        setAiProvider("ollama");
        setAiStatus(`探测到本机服务：${hit.name || hit.base_url} (${hit.models?.length ?? 0} 个模型)`);
      } else {
        setAiStatus("未探测到本机运行的推理服务");
      }
    } catch (err) {
      setAiStatus(`探测失败: ${String(err)}`);
    }
  };

  const testAiConnection = async () => {
    setAiTesting(true);
    setAiStatus("正在测试连接...");
    try {
      const res = await apiSend<{ ok: boolean; models: string[]; message: string }>("POST", "/api/ai/test", {
        provider: aiProvider,
        base_url: aiBaseUrl,
        model: aiModel,
        api_key: aiApiKey || undefined,
        allow_lan: aiAllowLan,
      });
      if (res.models && res.models.length > 0) setAiModels(res.models);
      setAiStatus(res.message || (res.ok ? "连接成功" : "连接失败"));
    } catch (err) {
      setAiStatus(`测试异常: ${String(err)}`);
    } finally {
      setAiTesting(false);
    }
  };

  const saveBackupPolicy = async (nextAuto: boolean, nextKeep: number) => {
    setAutoBackup(nextAuto);
    setBackupKeep(nextKeep);
    try {
      await apiSend("PATCH", "/api/system/settings", {
        backup_enabled: nextAuto,
        backup_keep: nextKeep,
      });
      useShellStore.setState((st) => ({ settingsRaw: { ...st.settingsRaw, backup_enabled: nextAuto, backup_keep: nextKeep } }));
      pushToast("备份策略", "已更新自动备份配置", "success");
    } catch (err) {
      pushToast("备份策略保存失败", String(err), "error");
    }
  };

  const navTabs = ["常规", "主题", "AI 配置", "备份与还原"];

  return (
    <>
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="系统设置"
      subtitle="SYSTEM CONFIGURATION"
      width={840}
      height={600}
      footer={
        <>
          <RhineButton onClick={closeDialog}>关闭</RhineButton>
          {tab === 0 && (
            <RhineButton variant="primary" onClick={() => void applyGeneral()}>
              {generalDirty ? "应用并保存 *" : "应用并保存"}
            </RhineButton>
          )}
          {tab === 2 && (
            <RhineButton variant="primary" onClick={() => void applyAiConfig()}>
              保存 AI 配置
            </RhineButton>
          )}
        </>
      }
    >
      <div className="flex h-full gap-4">
        <div className="w-[156px] shrink-0 border-r border-[var(--border)] pr-3 flex flex-col gap-1">
          {navTabs.map((label, idx) => (
            <button
              key={label}
              type="button"
              onClick={() => setTab(idx)}
              className={`text-left px-3 py-2 text-[12px] rounded-[2px] border cursor-pointer transition-colors ${
                tab === idx
                  ? "bg-[var(--row-selected-bg)] border-[var(--primary)]/50 text-[var(--text-bright)] font-medium"
                  : "border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-auto pr-1 space-y-4">
          {tab === 0 && (
            <div className="space-y-4">
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                <div className="text-[12px] font-semibold text-[var(--text-bright)]">价格自动更新</div>
                <label className="flex items-center gap-2 text-[12px] cursor-pointer">
                  <input type="checkbox" checked={autoDraft} onChange={(e) => setAutoDraft(e.target.checked)} />
                  启用后台自动更新行情
                </label>
                <RhineInput
                  label="更新间隔（分钟，0=关闭）"
                  type="number"
                  min={0}
                  max={1440}
                  step={5}
                  value={intervalDraft}
                  onChange={(e) => setIntervalDraft(Number(e.target.value))}
                  className="w-24"
                />
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                <div className="text-[12px] font-semibold text-[var(--text-bright)]">界面字号</div>
                <RhineInput
                  label="全局基础字号（10~20 px）"
                  type="number"
                  min={10}
                  max={20}
                  value={fontDraft}
                  onChange={(e) => setFontDraft(Number(e.target.value))}
                  className="w-24"
                />
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2 text-[12px]">
                <div className="font-semibold text-[var(--text-bright)]">数据初始化与关于</div>
                <div className="text-[11px] text-[var(--text-secondary)]">
                  EVE 商人助手 // RHINE LAB TERMINAL v2.0（React 19 + WebView2 + FastAPI + DuckDB Parquet）
                </div>
                <div className="flex items-center gap-2 pt-1">
                  <RhineButton
                    size="compact"
                    onClick={async () => {
                      await apiSend("POST", "/api/system/data-sync/smart?force=false");
                      pushToast("数据初始化", "已启动智能数据同步任务", "info");
                    }}
                  >
                    执行数据初始化同步
                  </RhineButton>
                  <RhineButton size="compact" onClick={() => setWizardOpen(true)}>
                    打开初始化向导
                  </RhineButton>
                </div>
              </div>
            </div>
          )}

          {tab === 1 && (
            <div className="space-y-4">
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                <div className="flex items-center justify-between">
                  <div className="text-[12px] font-semibold text-[var(--text-bright)]">外观模式</div>
                  <span className="text-[11px] text-[var(--accent-green)]">实时生效</span>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  {[
                    { id: "rhine-lab-dark" as const, name: "深色主题", desc: "冷黑石板底 + 高对比橙色", bg: "#0d1015", card: "#141820" },
                    { id: "rhine-lab-light" as const, name: "浅色主题", desc: "暖白纸感底 + 炭黑墨水字", bg: "#f3f0e8", card: "#fcfbf7" },
                  ].map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setThemeId(item.id)}
                      className={`p-3 border rounded-[2px] text-left cursor-pointer transition-all ${
                        themeId === item.id ? "border-[var(--primary)] bg-[var(--row-selected-bg)]" : "border-[var(--border)] bg-[var(--bg-surface-light)]"
                      }`}
                    >
                      <div className="flex items-center gap-2 mb-2">
                        <span className="w-4 h-4 border border-[var(--border)]" style={{ background: item.bg }} />
                        <span className="w-4 h-4 border border-[var(--border)]" style={{ background: item.card }} />
                        <span className="w-4 h-4" style={{ background: "var(--primary)" }} />
                      </div>
                      <div className="text-[12px] font-semibold text-[var(--text-bright)]">{item.name}</div>
                      <div className="text-[11px] text-[var(--text-secondary)]">{item.desc}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                <div className="text-[12px] font-semibold text-[var(--text-bright)]">强调色预设</div>
                <div className="flex flex-wrap gap-2">
                  {ACCENT_PRESETS.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setRhineOption("accent", p.id)}
                      className={`inline-flex items-center gap-2 px-3 py-1.5 border rounded-[2px] text-[12px] cursor-pointer ${
                        rhine.accent === p.id ? "border-[var(--primary)] bg-[var(--row-selected-bg)]" : "border-[var(--border)]"
                      }`}
                    >
                      <span className="w-3 h-3 rounded-full" style={{ background: themeId === "rhine-lab-dark" ? p.dark : p.light }} />
                      {p.nameZh}
                    </button>
                  ))}
                </div>
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                <div className="text-[12px] font-semibold text-[var(--text-bright)]">莱茵视觉与动效</div>
                <div className="grid grid-cols-3 gap-3 text-[12px]">
                  <label className="flex flex-col gap-1">
                    <span className="text-[var(--text-secondary)]">背景纹理</span>
                    <select
                      value={rhine.bg_mode}
                      onChange={(e) => setRhineOption("bg_mode", e.target.value as BgMode)}
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                    >
                      <option value="horizon">地平线 (Horizon)</option>
                      <option value="grid">坐标网格 (Grid)</option>
                      <option value="clean">纯净 (Clean)</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-[var(--text-secondary)]">切页转场</span>
                    <select
                      value={rhine.transition}
                      onChange={(e) => setRhineOption("transition", e.target.value as TransitionMode)}
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                    >
                      <option value="iris">光圈 (Iris)</option>
                      <option value="glitch">故障扫描 (Glitch)</option>
                      <option value="none">关闭</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-[var(--text-secondary)]">Logo 样式</span>
                    <select
                      value={rhine.logo_style}
                      onChange={(e) => setRhineOption("logo_style", e.target.value as LogoStyle)}
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                    >
                      <option value="cell">呼吸光晕 (Cell)</option>
                      <option value="plate">切角铭牌 (Plate)</option>
                    </select>
                  </label>
                </div>
                <div className="flex flex-wrap items-center gap-4 pt-1">
                  <label className="flex items-center gap-1.5 text-[12px] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={rhine.splash_enabled}
                      onChange={(e) => setRhineOption("splash_enabled", e.target.checked)}
                    />
                    启用启动仪式动画
                  </label>
                  <label className="flex items-center gap-1.5 text-[12px] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={rhine.toast_enabled}
                      onChange={(e) => setRhineOption("toast_enabled", e.target.checked)}
                    />
                    启用浮窗通知
                  </label>
                  <RhineButton size="compact" onClick={triggerTransitionPreview}>预览转场</RhineButton>
                  <RhineButton size="compact" onClick={() => pushToast("通知预览", "莱茵浮窗通知系统运行正常", "info")}>
                    预览通知
                  </RhineButton>
                </div>
              </div>
            </div>
          )}

          {tab === 2 && (
            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3 text-[12px]">
              <div className="flex items-center justify-between">
                <div className="font-semibold text-[var(--text-bright)]">AI 供应商与模型配置</div>
                <RhineButton size="compact" onClick={() => void detectLocal()}>
                  探测本地服务
                </RhineButton>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">供应商预设</span>
                  <select
                    value={aiProvider}
                    onChange={(e) => {
                      const pid = e.target.value;
                      setAiProvider(pid);
                      const hit = aiProviders.find((p) => p.id === pid);
                      if (hit) {
                        if (hit.base_url) setAiBaseUrl(hit.base_url);
                        if (hit.default_model) setAiModel(hit.default_model);
                      }
                    }}
                    className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                  >
                    <option value="custom">自定义 (OpenAI 兼容)</option>
                    {aiProviders.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">主模型 ID</span>
                  <input
                    value={aiModel}
                    onChange={(e) => setAiModel(e.target.value)}
                    list="ai-model-options"
                    className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                  />
                  <datalist id="ai-model-options">
                    {aiModels.map((m) => (
                      <option key={m} value={m} />
                    ))}
                  </datalist>
                </label>
              </div>

              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">Base URL</span>
                <input
                  value={aiBaseUrl}
                  onChange={(e) => setAiBaseUrl(e.target.value)}
                  placeholder="https://api.deepseek.com/v1"
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                />
              </label>

              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">
                  API Key {aiKeyMasked ? `（当前已保存：${aiKeyMasked}，留空则不修改）` : "（本机回环可留空）"}
                </span>
                <input
                  type="password"
                  value={aiApiKey}
                  onChange={(e) => setAiApiKey(e.target.value)}
                  placeholder={aiKeyMasked ? "留空保持现有加密密钥" : "sk-..."}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                />
              </label>

              <div className="grid grid-cols-3 gap-3">
                <RhineInput
                  label="Max Tokens"
                  type="number"
                  min={256}
                  max={131072}
                  value={aiMaxTokens}
                  onChange={(e) => setAiMaxTokens(Number(e.target.value))}
                />
                <RhineInput
                  label="Temperature"
                  type="number"
                  min={0}
                  max={2}
                  step={0.1}
                  value={aiTemp}
                  onChange={(e) => setAiTemp(Number(e.target.value))}
                />
                <RhineInput
                  label="输入单价 ($/1M)"
                  type="number"
                  step={0.01}
                  min={0}
                  value={aiPriceIn}
                  onChange={(e) => setAiPriceIn(Number(e.target.value))}
                />
                <RhineInput
                  label="输出单价 ($/1M)"
                  type="number"
                  step={0.01}
                  min={0}
                  value={aiPriceOut}
                  onChange={(e) => setAiPriceOut(Number(e.target.value))}
                />
                <RhineInput
                  label="上下文窗口 (0=自动)"
                  type="number"
                  min={0}
                  step={4096}
                  value={aiContextWindow}
                  onChange={(e) => setAiContextWindow(Number(e.target.value))}
                />
              </div>

              <div className="flex items-center gap-4">
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={aiSupportsImage}
                    onChange={(e) => setAiSupportsImage(e.target.checked)}
                  />
                  模型支持图片输入（多模态）
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={aiAllowLan}
                    onChange={(e) => setAiAllowLan(e.target.checked)}
                  />
                  放行局域网私网地址
                </label>
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-1">
                <RhineButton variant="primary" disabled={aiTesting} onClick={() => void testAiConnection()}>
                  {aiTesting ? "测试中..." : "测试连接并拉取模型"}
                </RhineButton>
                <RhineButton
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
                  检测 AI 工具链
                </RhineButton>
              </div>
              {aiStatus && <div className="text-[11px] text-[var(--accent-green)]">{aiStatus}</div>}
            </div>
          )}

          {tab === 3 && (
            <div className="space-y-3 text-[12px]">
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                <div className="font-semibold text-[var(--text-bright)]">数据库备份（user.db）</div>
                <div className="text-[11px] text-[var(--text-secondary)] break-all">目录：{backupDir || "—"}</div>
                <div className="flex flex-wrap items-center gap-4">
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoBackup}
                      onChange={(e) => void saveBackupPolicy(e.target.checked, backupKeep)}
                    />
                    启动/退出自动备份
                  </label>
                  <label className="flex items-center gap-1.5">
                    <span className="text-[var(--text-secondary)]">保留份数：</span>
                    <select
                      value={backupKeep}
                      onChange={(e) => void saveBackupPolicy(autoBackup, Number(e.target.value))}
                      className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-0.5"
                    >
                      {[3, 5, 10, 20].map((n) => (
                        <option key={n} value={n}>
                          {n} 份
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="flex items-center gap-2 pt-1">
                  <RhineButton
                    variant="primary"
                    onClick={async () => {
                      await apiSend("POST", "/api/system/backups/create");
                      pushToast("备份成功", "已完成 user.db 即时备份", "success");
                      const res = await apiGet<{ backup_dir: string; items: BackupItem[] }>("/api/system/backups");
                      setBackups(res.items || []);
                    }}
                  >
                    立即备份
                  </RhineButton>
                  <RhineButton onClick={() => window.open("/api/system/backups/export", "_blank")}>导出 user.db</RhineButton>
                  <RhineButton onClick={() => void apiSend("POST", "/api/system/backups/open-dir")}>打开备份目录</RhineButton>
                </div>
              </div>
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                <div className="font-semibold text-[var(--text-bright)]">历史备份 ({backups.length})</div>
                {backups.length === 0 ? (
                  <div className="text-[var(--text-secondary)]">暂无历史备份</div>
                ) : (
                  backups.slice(0, 10).map((b, i) => {
                    const entryPath = typeof b === "string" ? b : b.path ?? "";
                    const entryName =
                      typeof b === "string"
                        ? b.split(/[\\/]/).pop() || b
                        : b.filename || entryPath.split(/[\\/]/).pop() || entryPath;
                    return (
                      <div key={entryPath || entryName || i} className="flex items-center justify-between py-1 border-b border-[var(--border)]/40 last:border-b-0">
                        <span className="truncate" title={entryPath}>{entryName}</span>
                        <RhineButton
                          size="compact"
                          disabled={!entryPath}
                          onClick={async () => {
                            if (!entryPath) return;
                            await apiSend("POST", "/api/system/backups/restore", { path: entryPath });
                            pushToast("还原成功", "请重启应用以刷新全部缓存", "warning");
                          }}
                        >
                          还原
                        </RhineButton>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </RhineDialog>
      <InitWizardDialog
        open={wizardOpen}
        onOpenChange={setWizardOpen}
        onOpenChar={() => {
          setWizardOpen(false);
          closeDialog();
          useShellStore.getState().openDialog("char-settings");
        }}
        onOpenHangar={() => {
          setWizardOpen(false);
          closeDialog();
          useShellStore.getState().openDialog("hangar-settings");
        }}
        onTriggerSync={async (domain) => {
          try {
            await apiSend("POST", `/api/system/data-sync/${domain}`);
            pushToast("已启动同步", `后台正在同步 ${domain}`, "info");
          } catch (e) {
            pushToast("启动同步失败", String(e), "error");
          }
        }}
      />
    </>
  );
};
