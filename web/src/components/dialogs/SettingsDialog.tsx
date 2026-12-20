/**
 * 莱茵系统设置对话框：4 分组（常规 / 主题 / AI / 备份），1:1 复刻 SettingsDialog.qml。
 */

import React, { useEffect, useState } from "react";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineButton, RhineInput } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { ACCENT_PRESETS, type BgMode, type LogoStyle, type TransitionMode } from "../../theme/tokens";
import { apiGet, apiSend } from "../../lib/api";

interface BackupEntry {
  filename?: string;
  path?: string;
  size_kb?: number;
  created_at?: string;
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
  const setThemeId = useShellStore((s) => s.setThemeId);
  const setRhineOption = useShellStore((s) => s.setRhineOption);
  const setFontSize = useShellStore((s) => s.setFontSize);
  const triggerTransitionPreview = useShellStore((s) => s.triggerTransitionPreview);
  const pushToast = useShellStore((s) => s.pushToast);

  const [tab, setTab] = useState(initialTab);
  const [intervalDraft, setIntervalDraft] = useState(updateInterval);
  const [fontDraft, setFontDraft] = useState(fontSize);
  const [autoDraft, setAutoDraft] = useState(autoUpdateEnabled);
  const [backups, setBackups] = useState<BackupEntry[]>([]);
  const [backupDir, setBackupDir] = useState("");
  const [aiStatus, setAiStatus] = useState("");

  useEffect(() => {
    if (!open) return;
    setTab(initialTab);
    setIntervalDraft(updateInterval);
    setFontDraft(fontSize);
    setAutoDraft(autoUpdateEnabled);
    void apiGet<{ backup_dir: string; items: BackupEntry[] }>("/api/system/backups")
      .then((res) => {
        setBackupDir(res.backup_dir || "");
        setBackups(res.items || []);
      })
      .catch(() => {});
  }, [open, initialTab, updateInterval, fontSize, autoUpdateEnabled]);

  const applyGeneral = async () => {
    setFontSize(fontDraft);
    await apiSend("PATCH", "/api/system/settings", {
      auto_update_enabled: autoDraft,
      update_interval: intervalDraft,
      font_size: fontDraft,
    });
    useShellStore.setState({ autoUpdateEnabled: autoDraft, updateInterval: intervalDraft });
    pushToast("系统设置", "常规设置已保存", "success");
  };

  const navTabs = ["常规", "主题", "AI 配置", "备份与还原"];

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="系统设置"
      subtitle="SYSTEM CONFIGURATION"
      width={820}
      height={580}
      footer={
        <>
          <RhineButton onClick={closeDialog}>关闭</RhineButton>
          {tab === 0 && (
            <RhineButton variant="primary" onClick={() => void applyGeneral()}>
              应用并保存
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
                <div className="flex items-center gap-4 pt-1">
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
              <div className="font-semibold text-[var(--text-bright)]">AI 助手配置</div>
              <div className="text-[var(--text-secondary)]">
                AI 供应商、Base URL、API Key 加密存储与模型参数均沿用本地 settings.json 中的 ai 配置段（兼容现有桌面版配置）。
              </div>
              <div className="flex items-center gap-2">
                <RhineButton
                  variant="primary"
                  onClick={async () => {
                    try {
                      const res = await apiGet<{ tools?: unknown[] }>("/api/ai/tools");
                      setAiStatus(`AI 工具注册正常，当前可用工具数：${res.tools?.length ?? 0}`);
                    } catch (err) {
                      setAiStatus(`检测失败: ${String(err)}`);
                    }
                  }}
                >
                  检测 AI 工具链
                </RhineButton>
                {aiStatus && <span className="text-[var(--accent-green)]">{aiStatus}</span>}
              </div>
            </div>
          )}

          {tab === 3 && (
            <div className="space-y-3 text-[12px]">
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
                <div className="font-semibold text-[var(--text-bright)]">数据库备份（user.db）</div>
                <div className="text-[11px] text-[var(--text-secondary)] break-all">目录：{backupDir || "—"}</div>
                <div className="flex items-center gap-2 pt-1">
                  <RhineButton
                    variant="primary"
                    onClick={async () => {
                      await apiSend("POST", "/api/system/backups/create");
                      pushToast("备份成功", "已完成 user.db 即时备份", "success");
                      const res = await apiGet<{ backup_dir: string; items: BackupEntry[] }>("/api/system/backups");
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
                  backups.slice(0, 10).map((b, i) => (
                    <div key={b.path ?? b.filename ?? i} className="flex items-center justify-between py-1 border-b border-[var(--border)]/40 last:border-b-0">
                      <span className="truncate">{b.filename ?? b.path}</span>
                      <RhineButton
                        size="compact"
                        onClick={async () => {
                          if (!b.path) return;
                          await apiSend("POST", "/api/system/backups/restore", { path: b.path });
                          pushToast("还原成功", "请重启应用以刷新全部缓存", "warning");
                        }}
                      >
                        还原
                      </RhineButton>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};
