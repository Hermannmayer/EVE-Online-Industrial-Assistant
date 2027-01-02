/** 窗口几何/置顶状态持久化与多屏坐标计算辅助模块。 */
import type { Rectangle } from "electron";
import fs from "node:fs";
import path from "node:path";

export interface SavedToolWindowState {
  width: number;
  height: number;
  x?: number;
  y?: number;
  onTop?: boolean;
}

export interface SavedState {
  width: number;
  height: number;
  x?: number;
  y?: number;
  maximized?: boolean;
  onTop?: boolean;
  trayHibernate?: boolean;
  toolWindows?: Record<string, SavedToolWindowState>;
}

export const DEFAULT_WINDOW_STATE: SavedState = {
  width: 1400,
  height: 800,
  maximized: false,
  onTop: false,
};

/** 将主窗口坐标与尺寸夹紧在目标屏幕 workArea 内。 */
export function clampMainBounds(state: SavedState, work: Rectangle): Rectangle {
  const width = Math.min(state.width, work.width);
  const height = Math.min(state.height, work.height);
  const rawX = state.x ?? work.x + (work.width - width) / 2;
  const rawY = state.y ?? work.y + (work.height - height) / 2;
  return {
    x: Math.round(Math.min(Math.max(rawX, work.x), work.x + work.width - width)),
    y: Math.round(Math.min(Math.max(rawY, work.y), work.y + work.height - height)),
    width,
    height,
  };
}

/** 计算工具窗初始尺寸与坐标；无存档坐标时默认在当前屏幕 workArea 居中。 */
export function resolveToolBounds(
  savedTool: SavedToolWindowState | undefined,
  reqWidth: number,
  reqHeight: number,
  workArea: Rectangle,
  useCursorDisplay = false,
): { width: number; height: number; x?: number; y?: number } {
  const targetW = Math.max(340, Number(savedTool?.width ?? reqWidth) || 760);
  const targetH = Math.max(260, Number(savedTool?.height ?? reqHeight) || 620);
  const width = Math.min(targetW, workArea.width);
  const height = Math.min(targetH, workArea.height);
  if (!useCursorDisplay && savedTool && Number.isFinite(savedTool.x) && Number.isFinite(savedTool.y)) {
    return {
      width,
      height,
      x: Math.round(Math.min(Math.max(savedTool.x!, workArea.x), workArea.x + workArea.width - width)),
      y: Math.round(Math.min(Math.max(savedTool.y!, workArea.y), workArea.y + workArea.height - height)),
    };
  }
  return {
    width,
    height,
    x: Math.round(workArea.x + (workArea.width - width) / 2),
    y: Math.round(workArea.y + (workArea.height - height) / 2),
  };
}

/** 管理 window-state.json 的读取、防抖合并与原子落盘。 */
export class WindowStateStore {
  state: SavedState = { ...DEFAULT_WINDOW_STATE };
  private saveTimer: NodeJS.Timeout | null = null;

  constructor(private readonly stateFile: string) {
    this.state = this.read();
  }

  read(): SavedState {
    try {
      const raw = JSON.parse(fs.readFileSync(this.stateFile, "utf8")) as SavedState;
      if (Number.isFinite(raw.width) && Number.isFinite(raw.height)) {
        return { ...DEFAULT_WINDOW_STATE, ...raw };
      }
    } catch {
      // 首次启动或文件损坏时使用默认尺寸。
    }
    return { ...DEFAULT_WINDOW_STATE };
  }

  writeAtomic(): void {
    const tmp = `${this.stateFile}.${process.pid}.tmp`;
    try {
      fs.mkdirSync(path.dirname(this.stateFile), { recursive: true });
      fs.writeFileSync(tmp, JSON.stringify(this.state, null, 2), "utf8");
      fs.renameSync(tmp, this.stateFile);
    } catch (error) {
      try {
        fs.rmSync(tmp, { force: true });
      } catch {
        // ignore cleanup error
      }
      throw error;
    }
  }

  scheduleSave(getMainSnapshot: () => Partial<SavedState> | null): void {
    if (this.saveTimer) clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => {
      const snap = getMainSnapshot();
      if (snap) this.state = { ...this.state, ...snap };
      try {
        this.writeAtomic();
      } catch (error) {
        console.error("[window-state] 保存失败", error);
      }
    }, 200);
    this.saveTimer.unref?.();
  }

  getToolState(key: string): SavedToolWindowState | undefined {
    return this.state.toolWindows?.[key];
  }

  updateToolBounds(key: string, bounds: Rectangle, onTop: boolean): void {
    this.state.toolWindows = {
      ...(this.state.toolWindows ?? {}),
      [key]: { ...bounds, onTop },
    };
  }

  flush(snapshot: Partial<SavedState> | null): void {
    if (this.saveTimer) {
      clearTimeout(this.saveTimer);
      this.saveTimer = null;
    }
    if (snapshot) this.state = { ...this.state, ...snapshot };
    try {
      this.writeAtomic();
    } catch {
      // 退出期持久化失败不阻塞进程清理。
    }
  }
}
