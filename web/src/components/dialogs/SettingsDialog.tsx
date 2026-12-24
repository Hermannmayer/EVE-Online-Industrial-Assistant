/**
 * 莱茵系统设置对话框：4 分组（常规 / 主题 / AI / 备份），1:1 复刻 SettingsDialog.qml。
 */

import React, { useEffect, useState } from "react";
import { RhineDialog } from "../ui/RhineDialog";
import { InitWizardDialog } from "./ExtendedDialogs";
import { RhineButton, RhineInput } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { ACCENT_PRESETS, type BgMode, type LogoStyle, type TransitionMode } from "../../theme/tokens";
import { apiGet, apiSend } from "../../lib/api";
import { isDesktopEnv, openToolWindow } from "../../lib/desktop";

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
  fast_model?: string;
  protocol?: string;
  supports_image?: boolean;
  context_window?: number;
  requires_key?: boolean;
  supports_model_list?: boolean;
}

interface AiConfigResp {
  configured: boolean;
  provider: string;
  protocol?: string;
  effective_protocol?: string;
  base_url: string;
  model: string;
  fast_model?: string;
  models: string[];
  api_key_masked: string;
  has_api_key: boolean;
  max_tokens: number;
  temperature: number;
  price_in: number;
  price_out: number;
  context_window: number;
  timeout?: number;
  supports_image: boolean;
  allow_lan: boolean;
  providers: AiProviderPreset[];
}

interface AiUsageResp {
  today_calls?: number;
  today_tokens?: number;
  today_cost?: number;
  input_tokens?: number;
  output_tokens?: number;
  usage_text?: string;
}

const PROTOCOL_OPTIONS = [
  { value: "", label: "自动（按供应商预设）" },
  { value: "openai_chat", label: "OpenAI Chat Completions" },
  { value: "openai_responses", label: "OpenAI Responses API" },
  { value: "anthropic_messages", label: "Anthropic Messages API" },
  { value: "local_http", label: "本地 HTTP 推理服务" },
];

const VISION_RE =
  /(?:^|[-_/.:])(?:gpt-4o|gpt-4\.1|gpt-5|o1|o3|o4|claude-3|claude-4|gemini|vl|vision|pixtral|llava|minicpm-v|qwen2\.5-vl|qwen3-vl|glm-4v|doubao-.*vision)(?:$|\b|[-_/.:])/i;
const CTX_SUFFIX_RE = /(?:^|[-_/.:])(\d+)(k|m)(?:$|[-_/.:])/i;

function inferLocalModelCapabilities(modelId: string, providerId: string): { supports_image: boolean; context_window: number } {
  const low = (modelId || "").trim().toLowerCase();
  let supports_image = VISION_RE.test(low);
  if (providerId === "ark" && !low.includes("doubao")) supports_image = false;

  let context_window = 0;
  const m = CTX_SUFFIX_RE.exec(low);
  if (m) {
    const num = Number(m[1]);
    const unit = m[2].toLowerCase();
    if (unit === "m" && num >= 1 && num <= 10) context_window = num * 1_000_000;
    else if (unit === "k" && num >= 8 && num <= 2048) context_window = num * 1_000;
  } else if (["gemini-1.5", "gemini-2.0", "gemini-2.5", "gemini-3", "gemini-pro", "gemini-flash", "gpt-4.1", "qwen-long"].some((k) => low.includes(k))) {
    context_window = low.includes("gpt-4.1") ? 1_047_576 : 1_000_000;
  } else if (low.includes("gpt-5")) {
    context_window = 400_000;
  } else if (["claude", "o3", "o4", "o1"].some((k) => low.includes(k))) {
    context_window = 200_000;
  } else if (["qwen3", "qwen-plus", "qwen-max", "qwen-turbo", "qwen2.5", "qwq"].some((k) => low.includes(k))) {
    context_window = 131_072;
  } else if (["deepseek", "gpt-4o", "kimi", "moonshot", "glm-4", "glm-z1", "doubao", "grok", "llama-3", "mistral"].some((k) => low.includes(k))) {
    context_window = 128_000;
  } else if (providerId === "gemini") {
    context_window = 1_000_000;
  }
  return { supports_image, context_window };
}

function formatBackupEntry(b: BackupItem): { path: string; name: string; meta: string } {
  if (typeof b === "string") {
    return { path: b, name: b.split(/[\\/]/).pop() || b, meta: "" };
  }
  const path = b.path ?? "";
  const name = b.filename || path.split(/[\\/]/).pop() || path;
  const kb = b.size_kb ?? (b.size ? Math.round(b.size / 1024) : 0);
  const metaParts: string[] = [];
  if (kb > 0) metaParts.push(kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} KB`);
  if (b.created_at) metaParts.push(b.created_at);
  else if (typeof b.mtime === "number" && b.mtime > 0) {
    metaParts.push(new Date(b.mtime * 1000).toLocaleString("zh-CN"));
  }
  return { path, name, meta: metaParts.join(" · ") };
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
  const [aboutVisible, setAboutVisible] = useState(false);

  // General drafts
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
  const [aiProtocol, setAiProtocol] = useState("");
  const [aiBaseUrl, setAiBaseUrl] = useState("https://api.deepseek.com/v1");
  const [lastPresetUrl, setLastPresetUrl] = useState("https://api.deepseek.com/v1");
  const [aiModel, setAiModel] = useState("deepseek-chat");
  const [aiFastModel, setAiFastModel] = useState("");
  const [aiModels, setAiModels] = useState<string[]>([]);
  const [aiApiKey, setAiApiKey] = useState("");
  const [aiKeyMasked, setAiKeyMasked] = useState("");
  const [aiMaxTokens, setAiMaxTokens] = useState(8192);
  const [aiTemp, setAiTemp] = useState(0.3);
  const [aiContextWindow, setAiContextWindow] = useState(0);
  const [aiTimeout, setAiTimeout] = useState(60);
  const [aiSupportsImage, setAiSupportsImage] = useState(false);
  const [aiAllowLan, setAiAllowLan] = useState(false);
  const [aiPriceIn, setAiPriceIn] = useState(1.0);
  const [aiPriceOut, setAiPriceOut] = useState(4.0);
  const [aiStatus, setAiStatus] = useState("");
  const [aiProviderHint, setAiProviderHint] = useState("");
  const [aiFetchingModels, setAiFetchingModels] = useState(false);
  const [aiTesting, setAiTesting] = useState(false);
  const [aiDirty, setAiDirty] = useState(false);
  const [aiUsageText, setAiUsageText] = useState("");
  const [promptPreviewVisible, setPromptPreviewVisible] = useState(false);
  const [promptPreviewText, setPromptPreviewText] = useState("");

  const generalDirty =
    intervalDraft !== updateInterval || fontDraft !== fontSize || autoDraft !== autoUpdateEnabled;
  const hasDirty = generalDirty || aiDirty;

  useEffect(() => {
    if (!open) return;
    setTab(initialTab);
    setAboutVisible(false);
    setIntervalDraft(updateInterval);
    setFontDraft(fontSize);
    setAutoDraft(autoUpdateEnabled);
    setAutoBackup(Boolean(settingsRaw.backup_enabled ?? true));
    setBackupKeep(Number(settingsRaw.backup_keep ?? 10) || 10);
    setAiStatus("");
    setAiProviderHint("");
    setAiApiKey("");
    setAiDirty(false);
    setPromptPreviewVisible(false);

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
        setAiProtocol(cfg.protocol || "");
        setAiBaseUrl(cfg.base_url || "");
        setLastPresetUrl(cfg.base_url || "");
        setAiModel(cfg.model || "");
        setAiFastModel(cfg.fast_model || "");
        setAiModels(cfg.models || []);
        setAiKeyMasked(cfg.api_key_masked || "");
        setAiMaxTokens(cfg.max_tokens || 8192);
        setAiTemp(cfg.temperature ?? 0.3);
        setAiContextWindow(cfg.context_window || 0);
        setAiTimeout(Number(cfg.timeout) > 0 ? Math.min(300, Math.max(10, Number(cfg.timeout))) : 60);
        setAiSupportsImage(Boolean(cfg.supports_image));
        setAiAllowLan(Boolean(cfg.allow_lan));
        setAiPriceIn(cfg.price_in !== undefined ? Number(cfg.price_in) : 1.0);
        setAiPriceOut(cfg.price_out !== undefined ? Number(cfg.price_out) : 4.0);
        setAiDirty(false);
      })
      .catch(() => {});

    void apiGet<AiUsageResp>("/api/ai/usage")
      .then((u) => {
        if (u.usage_text) setAiUsageText(u.usage_text);
        else {
          const calls = Number(u.today_calls ?? 0);
          const tok = Number(u.today_tokens ?? (Number(u.input_tokens ?? 0) + Number(u.output_tokens ?? 0)));
          const cost = Number(u.today_cost ?? 0);
          setAiUsageText(`今日 ${calls} 次 · ${tok} tok · ¥${cost.toFixed(3)}`);
        }
      })
      .catch(() => setAiUsageText(""));
  }, [open, initialTab]);

  const applyGeneral = async () => {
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
  };

  const applyAiConfig = async () => {
    await apiSend("PATCH", "/api/ai/config", {
      provider: aiProvider,
      protocol: aiProtocol,
      base_url: aiBaseUrl,
      model: aiModel,
      fast_model: aiFastModel,
      models: aiModels,
      api_key: aiApiKey || undefined,
      max_tokens: aiMaxTokens,
      temperature: aiTemp,
      context_window: aiContextWindow,
      timeout: Math.min(300, Math.max(10, Number(aiTimeout) || 60)),
      supports_image: aiSupportsImage,
      allow_lan: aiAllowLan,
      price_in: aiPriceIn,
      price_out: aiPriceOut,
    });
    useShellStore.setState((st) => ({
      eventVersion: { ...st.eventVersion, settings_changed: (st.eventVersion.settings_changed || 0) + 1 },
    }));
    setAiApiKey("");
    setAiDirty(false);
    setAiStatus("AI 配置已保存");
  };

  const applyAllDirty = async (): Promise<boolean> => {
    try {
      const tasks: Promise<void>[] = [];
      if (generalDirty) tasks.push(applyGeneral());
      if (aiDirty) tasks.push(applyAiConfig());
      if (tasks.length === 0) return true;
      await Promise.all(tasks);
      pushToast("系统设置", "修改已保存并生效", "success");
      return true;
    } catch (err) {
      pushToast("保存失败", String(err), "error");
      return false;
    }
  };

  const handleModelSelect = (nextModel: string) => {
    setAiModel(nextModel);
    setAiDirty(true);
    const cap = inferLocalModelCapabilities(nextModel, aiProvider);
    setAiSupportsImage(cap.supports_image);
    if (cap.context_window > 0 && aiContextWindow === 0) {
      setAiContextWindow(cap.context_window);
    }
  };

  const detectLocal = async () => {
    setAiStatus("正在检测本机 Ollama / LM Studio…");
    try {
      const res = await apiGet<{
        items: { provider?: string; id?: string; name?: string; base_url?: string; models?: string[] }[];
      }>("/api/ai/detect-local");
      if (res.items && res.items.length > 0) {
        const hit = res.items[0];
        const pid =
          hit.provider ||
          hit.id ||
          (String(hit.name || hit.base_url || "").toLowerCase().includes("lm") || String(hit.base_url || "").includes("1234")
            ? "lmstudio"
            : "ollama");
        setAiProvider(pid);
        setAiProtocol("local_http");
        if (hit.base_url) {
          setAiBaseUrl(hit.base_url);
          setLastPresetUrl(hit.base_url);
        }
        if (hit.models && hit.models.length > 0) {
          setAiModels(hit.models);
          if (!aiModel.trim()) {
            setAiModel(hit.models[0]);
          }
        }
        setAiProviderHint("本地服务无需 API Key；如在局域网其他机器，请勾选「允许局域网地址」。");
        setAiStatus(`已检测到 ${hit.name || (pid === "lmstudio" ? "LM Studio" : "Ollama")}（${hit.models?.length ?? 0} 个本地模型）`);
        setAiDirty(true);
      } else {
        setAiStatus("未检测到本机 Ollama (11434) 或 LM Studio (1234)");
      }
    } catch (err) {
      setAiStatus(`探测失败: ${String(err)}`);
    }
  };

  const fetchAiModels = async () => {
    setAiFetchingModels(true);
    setAiStatus("正在获取模型列表…");
    try {
      let res: { ok?: boolean; models?: string[]; message?: string };
      try {
        res = await apiSend<{ ok?: boolean; models?: string[]; message?: string }>("POST", "/api/ai/models", {
          provider: aiProvider,
          protocol: aiProtocol,
          base_url: aiBaseUrl,
          api_key: aiApiKey || undefined,
          allow_lan: aiAllowLan,
        });
      } catch {
        res = await apiSend<{ ok?: boolean; models?: string[]; message?: string }>("POST", "/api/ai/test", {
          provider: aiProvider,
          base_url: aiBaseUrl,
          model: aiModel,
          api_key: aiApiKey || undefined,
          allow_lan: aiAllowLan,
        });
      }
      const list = res.models || [];
      if (list.length > 0) {
        setAiModels(list);
        if (!aiModel.trim()) {
          setAiModel(list[0]);
          setAiDirty(true);
        }
      }
      setAiStatus(res.message || `已获取 ${list.length} 个模型`);
    } catch (err) {
      setAiStatus(`获取模型失败: ${String(err)}`);
    } finally {
      setAiFetchingModels(false);
    }
  };

  const testAiConnection = async () => {
    setAiTesting(true);
    setAiStatus("正在测试连接…");
    try {
      const res = await apiSend<{ ok: boolean; models?: string[]; message?: string }>("POST", "/api/ai/test", {
        provider: aiProvider,
        protocol: aiProtocol,
        base_url: aiBaseUrl,
        model: aiModel,
        api_key: aiApiKey || undefined,
        allow_lan: aiAllowLan,
      });
      if (res.models && res.models.length > 0 && aiModels.length === 0) {
        setAiModels(res.models);
      }
      setAiStatus(res.message || (res.ok ? "连接成功" : "连接失败"));
    } catch (err) {
      setAiStatus(`测试异常: ${String(err)}`);
    } finally {
      setAiTesting(false);
    }
  };

  const togglePromptPreview = async () => {
    const next = !promptPreviewVisible;
    setPromptPreviewVisible(next);
    if (next && !promptPreviewText) {
      try {
        const res = await apiGet<{ system_prompt?: string; prompt?: string; content?: string; text?: string }>(
          "/api/ai/prompt-preview"
        );
        setPromptPreviewText(res.system_prompt || res.prompt || res.content || res.text || "");
      } catch (err) {
        setPromptPreviewText(`加载 Prompt 预览失败：${String(err)}`);
      }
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
      useShellStore.setState((st) => ({
        settingsRaw: { ...st.settingsRaw, backup_enabled: nextAuto, backup_keep: nextKeep },
      }));
      pushToast("备份策略", "已更新自动备份配置", "success");
    } catch (err) {
      pushToast("备份策略保存失败", String(err), "error");
    }
  };

  const navTabs = [
    { idx: 0, label: "常规", dirty: generalDirty },
    { idx: 1, label: "主题", dirty: false },
    { idx: 2, label: "AI", dirty: aiDirty },
    { idx: 3, label: "备份", dirty: false },
  ];

  const activePreset = aiProviders.find((p) => p.id === aiProvider);

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={(v) => !v && closeDialog()}
        title="系统设置"
        subtitle="SYSTEM CONFIGURATION"
        width={860}
        height={620}
        footer={
          <>
            <RhineButton onClick={() => void applyAllDirty()} disabled={!hasDirty}>
              {hasDirty ? "应用 *" : "应用"}
            </RhineButton>
            <RhineButton onClick={closeDialog}>取消</RhineButton>
            <RhineButton
              variant="primary"
              onClick={async () => {
                const ok = await applyAllDirty();
                if (ok) closeDialog();
              }}
            >
              确定
            </RhineButton>
          </>
        }
      >
        <div className="flex h-full gap-4" style={{ fontSize: "var(--fs-base)" }}>
          {/* 左侧导航栏 */}
          <div className="w-[156px] shrink-0 border-r border-[var(--border)] pr-3 flex flex-col gap-1">
            {navTabs.map((item) => {
              const active = tab === item.idx;
              return (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => setTab(item.idx)}
                  className={`relative flex items-center justify-between text-left px-3 py-2 rounded-[2px] border cursor-pointer transition-colors ${
                    active
                      ? "bg-[var(--row-selected-bg)] border-[var(--primary)]/40 text-[var(--text-bright)] font-semibold"
                      : "border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                  }`}
                  style={{ fontSize: "var(--fs-md)" }}
                >
                  {active && (
                    <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-[1px] bg-[var(--primary)]" />
                  )}
                  <span>{item.label}</span>
                  {item.dirty && <span className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] shrink-0" />}
                </button>
              );
            })}
            <div className="flex-1" />
            {hasDirty && (
              <div
                className="flex items-center justify-center gap-1.5 h-7 rounded-[2px] bg-[var(--primary)]/14 border border-[var(--primary)]/35 text-[var(--text-bright)]"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-[var(--primary)]" />
                有未保存修改
              </div>
            )}
          </div>

          {/* 右侧内容区 */}
          <div className="flex-1 overflow-auto pr-1 space-y-4">
            {/* 0: 常规 */}
            {tab === 0 && (
              <div className="space-y-4">
                <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                  常规
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    价格自动更新
                  </div>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoDraft}
                      onChange={(e) => setAutoDraft(e.target.checked)}
                      className="accent-[var(--primary)]"
                    />
                    启用自动更新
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
                    <RhineButton
                      size="compact"
                      onClick={async () => {
                        await apiSend("POST", "/api/system/data-sync/smart?force=false");
                        pushToast("数据初始化", "已启动智能数据同步任务", "info");
                      }}
                    >
                      执行数据初始化同步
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
            )}

            {/* 1: 主题 */}
            {tab === 1 && (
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
            )}

            {/* 2: AI */}
            {tab === 2 && (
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
            )}

            {/* 3: 备份 */}
            {tab === 3 && (
              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                    备份
                  </div>
                  <span
                    className="px-2 py-0.5 rounded-full bg-[var(--accent-green)]/16 border border-[var(--accent-green)]/45 text-[var(--accent-green)]"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    实时生效
                  </span>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    自动备份
                  </div>
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    仅备份用户数据（计划 / 机库 / 库存 / 蓝图 / ESI 令牌），不含行情与 SDE 缓存。
                  </div>
                  <div className="text-[var(--text-secondary)] break-all" style={{ fontSize: "var(--fs-sm)" }}>
                    目录：{backupDir || "—"}
                  </div>
                  <div className="flex flex-wrap items-center gap-4">
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={autoBackup}
                        onChange={(e) => void saveBackupPolicy(e.target.checked, backupKeep)}
                        className="accent-[var(--primary)]"
                      />
                      每天自动备份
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
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <RhineButton
                      variant="primary"
                      size="compact"
                      onClick={async () => {
                        await apiSend("POST", "/api/system/backups/create");
                        pushToast("备份成功", "已完成 user.db 即时备份", "success");
                        const res = await apiGet<{ backup_dir: string; items: BackupItem[] }>("/api/system/backups");
                        setBackups(res.items || []);
                      }}
                    >
                      立即备份
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => window.open("/api/system/backups/export", "_blank")}>
                      导出数据…
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => void apiSend("POST", "/api/system/backups/open-dir")}>
                      打开备份目录
                    </RhineButton>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    还原备份 ({backups.length})
                  </div>
                  {backups.length === 0 ? (
                    <div className="text-[var(--text-secondary)]">暂无历史备份</div>
                  ) : (
                    backups.slice(0, 12).map((b, i) => {
                      const entry = formatBackupEntry(b);
                      return (
                        <div
                          key={entry.path || entry.name || i}
                          className="flex items-center justify-between gap-2 py-1 border-b border-[var(--border)]/40 last:border-b-0"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[var(--text-primary)]" title={entry.path}>
                              {entry.name}
                            </div>
                            {entry.meta && (
                              <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                                {entry.meta}
                              </div>
                            )}
                          </div>
                          <RhineButton
                            size="compact"
                            disabled={!entry.path}
                            onClick={async () => {
                              if (!entry.path) return;
                              const ok = window.confirm(
                                `确定要将备份「${entry.name}」还原并覆盖当前 user.db 吗？此操作不可撤销。`
                              );
                              if (!ok) return;
                              await apiSend("POST", "/api/system/backups/restore", { path: entry.path });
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
