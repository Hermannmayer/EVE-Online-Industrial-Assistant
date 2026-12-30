/** 桌面端唯一生命周期状态机仲裁器：统一收敛启动、托盘驻留、Sidecar 崩溃恢复与优雅退出路径。 */

export type LifecycleState = "BOOTING" | "READY" | "HIDDEN_IN_TRAY" | "DRAINING" | "TERMINATED" | "SIDECAR_CRASHED" | "RECOVERING";
export type ShutdownReason = "window_close" | "tray_exit" | "window_all_closed" | "before_quit" | "updater_install" | "sidecar_fatal" | "boot_failed" | "signal";
export interface BeforeQuitEventLike { preventDefault: () => void; }
export interface LifecycleDeps {
  prepareQuit: () => void;
  hideMain: () => void;
  destroyAll: () => void;
  destroyTray: () => void;
  unregisterHotkeys: () => void;
  unregisterIpc: () => void;
  isSidecarRunning: () => boolean;
  stopSidecarGraceful: () => Promise<void>;
  stopSidecarForce: () => void;
  quitApp: () => void;
}

export class LifecycleCoordinator {
  private state: LifecycleState = "BOOTING";
  private lastReason: ShutdownReason | null = null;
  private gracefulDone = false;
  private cleanedUp = false;
  constructor(private readonly deps: LifecycleDeps) {}

  getState(): LifecycleState { return this.state; }
  getLastShutdownReason(): ShutdownReason | null { return this.lastReason; }
  isDrainingOrTerminated(): boolean { return this.state === "DRAINING" || this.state === "TERMINATED"; }
  markReady(): void { if (!this.isDrainingOrTerminated()) this.state = "READY"; }
  markHiddenToTray(): void { if (!this.isDrainingOrTerminated()) this.state = "HIDDEN_IN_TRAY"; }
  markRestoredFromTray(): void { if (!this.isDrainingOrTerminated()) this.state = "READY"; }
  markSidecarCrashed(): void { if (!this.isDrainingOrTerminated()) this.state = "SIDECAR_CRASHED"; }
  markBootFailed(): void { if (!this.isDrainingOrTerminated()) { this.state = "SIDECAR_CRASHED"; this.lastReason = "boot_failed"; } }
  markSidecarRecovering(): void { if (!this.isDrainingOrTerminated()) this.state = "RECOVERING"; }
  markSidecarRecovered(): void { if (!this.isDrainingOrTerminated()) this.state = "READY"; }

  requestShutdown(reason: ShutdownReason): void {
    if (this.isDrainingOrTerminated()) return;
    this.state = "DRAINING";
    this.lastReason = reason;
    this.deps.prepareQuit();
    this.deps.destroyTray();
    this.deps.quitApp();
  }

  handleBeforeQuit(event: BeforeQuitEventLike): void {
    if (!this.isDrainingOrTerminated()) {
      this.state = "DRAINING";
      this.lastReason = this.lastReason ?? "before_quit";
    }
    this.deps.prepareQuit();
    this.deps.destroyTray();
    if (this.deps.isSidecarRunning() && !this.gracefulDone) {
      event.preventDefault();
      this.gracefulDone = true;
      this.deps.hideMain();
      void this.deps.stopSidecarGraceful().finally(() => {
        this.deps.destroyAll();
        this.deps.quitApp();
      });
    }
  }

  handleWillQuit(): void {
    if (this.cleanedUp) return;
    this.cleanedUp = true;
    this.state = "TERMINATED";
    this.deps.unregisterHotkeys();
    this.deps.unregisterIpc();
    this.deps.stopSidecarForce();
    this.deps.destroyAll();
    this.deps.destroyTray();
  }
}
