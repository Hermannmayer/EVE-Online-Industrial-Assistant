/** 全局快捷键注册、去抖、冲突检测与生命周期清理模块。 */
import { globalShortcut } from "electron";
import fs from "node:fs";
import path from "node:path";

export const DEFAULT_APPRAISAL_HOTKEY = "CommandOrControl+Shift+E";
const TRIGGER_DEBOUNCE_MS = 500;

export interface HotkeyStatus {
  accelerator: string;
  registered: boolean;
  conflict: boolean;
}

/** 从 userData/data/settings.json 读取 appraisal_hotkey；未配置返回默认值，空字符串表示禁用。 */
export function readAppraisalHotkeySetting(userDataDir: string): string {
  const candidates = [
    path.join(userDataDir, "data", "settings.json"),
    path.resolve(__dirname, "..", "..", "data", "settings.json"),
  ];
  for (const file of candidates) {
    try {
      if (!fs.existsSync(file)) continue;
      const parsed = JSON.parse(fs.readFileSync(file, "utf8")) as { appraisal_hotkey?: unknown };
      if (typeof parsed.appraisal_hotkey === "string") {
        return parsed.appraisal_hotkey.trim();
      }
    } catch {
      // ignore invalid settings file
    }
  }
  return DEFAULT_APPRAISAL_HOTKEY;
}

export class HotkeyManager {
  private accelerator = "";
  private registered = false;
  private conflict = false;
  private lastTriggerAt = 0;
  private onTrigger: (() => void) | null = null;

  registerAppraisal(rawAccelerator: string, onTrigger: () => void): HotkeyStatus {
    this.onTrigger = onTrigger;
    const next = String(rawAccelerator ?? "").trim();
    if (this.accelerator) {
      try {
        globalShortcut.unregister(this.accelerator);
      } catch {
        // ignore
      }
    }
    this.accelerator = next;
    this.registered = false;
    this.conflict = false;
    if (!next) return this.getStatus();

    try {
      const ok = globalShortcut.register(next, () => {
        const now = Date.now();
        if (now - this.lastTriggerAt < TRIGGER_DEBOUNCE_MS) return;
        this.lastTriggerAt = now;
        this.onTrigger?.();
      });
      this.registered = ok;
      this.conflict = !ok;
      if (!ok) console.warn(`[hotkeys] 全局快捷键注册冲突或无效: ${next}`);
    } catch (error) {
      this.conflict = true;
      console.warn(`[hotkeys] 全局快捷键注册失败: ${next}`, error);
    }
    return this.getStatus();
  }

  rebindAppraisal(rawAccelerator: string): HotkeyStatus {
    return this.registerAppraisal(rawAccelerator, this.onTrigger ?? (() => {}));
  }

  getStatus(): HotkeyStatus {
    return {
      accelerator: this.accelerator,
      registered: this.registered,
      conflict: this.conflict,
    };
  }

  unregisterAll(): void {
    try {
      globalShortcut.unregisterAll();
    } catch {
      // ignore shutdown error
    }
    this.registered = false;
    this.conflict = false;
  }
}
