import { app } from "electron";
import { spawn, spawnSync, type ChildProcessWithoutNullStreams } from "node:child_process";
import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { showCrashDialogAndRecover, writeSidecarErrorLog } from "./crash-recovery";

export interface SidecarInfo { url: string; port: number; token: string; }
interface SidecarOptions {
  onRestart?: (info: SidecarInfo) => void;
  onFatal?: () => void;
  onCrash?: (detail: string) => void;
  onRecovering?: (attempt: number) => void;
}
/** 终止 Sidecar 及其子进程树：Windows 用 taskkill /T /F；POSIX 先 SIGTERM 后 SIGKILL。 */
function terminateTree(child: ChildProcessWithoutNullStreams): void {
  const pid = child.pid;
  if (!pid) { child.kill(); return; }
  if (process.platform === "win32") { spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"], { windowsHide: true }); return; }
  try { child.kill("SIGTERM"); } catch { return; }
  const t = setTimeout(() => {
    if (child.exitCode === null && child.signalCode === null) try { child.kill("SIGKILL"); } catch { /* exited */ }
  }, 500);
  t.unref();
}

const SQLITE_MAGIC = Buffer.from("SQLite format 3\0", "ascii");
async function hasSqliteMagicHeader(filePath: string): Promise<boolean> {
  const fh = await fs.promises.open(filePath, "r");
  try {
    const buf = Buffer.alloc(SQLITE_MAGIC.length);
    const { bytesRead } = await fh.read(buf, 0, SQLITE_MAGIC.length, 0);
    return bytesRead === SQLITE_MAGIC.length && buf.equals(SQLITE_MAGIC);
  } finally {
    await fh.close();
  }
}

export class Sidecar {
  private child: ChildProcessWithoutNullStreams | null = null;
  private info: SidecarInfo | null = null;
  private stopping = false;
  private restarts = 0;
  private restartTimer: NodeJS.Timeout | null = null;
  private stabilityTimer: NodeJS.Timeout | null = null;

  constructor(private readonly options: SidecarOptions = {}) {}

  get running(): boolean {
    return Boolean(this.child && this.child.exitCode === null && this.child.signalCode === null);
  }

  private async command(token: string, onStage?: (msg: string) => void): Promise<{
    command: string;
    args: string[];
    cwd: string;
    env: NodeJS.ProcessEnv;
  }> {
    const tail = ["--host", "127.0.0.1", "--port", "0", "--parent-pid", String(process.pid)];
    if (app.isPackaged) {
      const backend = path.join(process.resourcesPath, "backend");
      const appDir = path.join(backend, "app");
      const site = path.join(backend, "site-packages");
      const userDataDir = app.getPath("userData");
      await this.migrateLegacyAppData(appDir, userDataDir, onStage);
      onStage?.("正在启动本地数据引擎…");
      const command =
        process.platform === "win32"
          ? path.join(backend, "python", "python.exe")
          : path.join(backend, "python", "bin", "python3");
      return {
        command,
        args: [path.join(appDir, "api", "server.py"), ...tail],
        cwd: appDir,
        env: {
          ...process.env,
          EVE_API_TOKEN: token,
          EVE_ASSISTANT_APP_ROOT: userDataDir,
          PYTHONPATH: [site, appDir].join(path.delimiter),
        },
      };
    }
    onStage?.("正在启动本地数据引擎…");
    const root = path.resolve(__dirname, "..", "..");
    const fallback = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
    return {
      command: process.env.EVE_PYTHON || fallback,
      args: ["api/server.py", ...tail],
      cwd: root,
      env: { ...process.env, EVE_API_TOKEN: token },
    };
  }

  async start(onStage?: (msg: string) => void): Promise<SidecarInfo> {
    if (this.child) throw new Error("Sidecar 已在运行");
    this.stopping = false;
    const token = randomUUID();
    const spec = await this.command(token, onStage);
    if (this.stopping) throw new Error("Sidecar 启动已取消");
    const child = spawn(spec.command, spec.args, { cwd: spec.cwd, env: spec.env, windowsHide: true });
    this.child = child;
    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");

    return await new Promise<SidecarInfo>((resolve, reject) => {
      let settled = false;
      let readyReported = false;
      let buffer = "";
      let stderrTail = "";
      const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        this.stopping = true;
        terminateTree(child);
        reject(new Error(`Sidecar 启动超时（30s）${stderrTail ? `: ${stderrTail}` : ""}`));
      }, 30_000);

      const fail = (error: Error): void => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        reject(error);
      };

      child.on("error", (error) => fail(new Error(`无法启动 Python Sidecar: ${error.message}`)));
      child.stderr.on("data", (chunk: string) => {
        stderrTail = (stderrTail + chunk).slice(-4000);
      });
      child.stdout.on("data", (chunk: string) => {
        buffer += chunk;
        let newline = buffer.indexOf("\n");
        while (newline >= 0) {
          const line = buffer.slice(0, newline).trim();
          buffer = buffer.slice(newline + 1);
          newline = buffer.indexOf("\n");
          if (!line) continue;
          try {
            const message = JSON.parse(line) as { ready?: boolean; port?: number };
            if (message.ready === true && Number.isInteger(message.port) && !readyReported && !settled) {
              const port = Number(message.port);
              const info = { url: `http://127.0.0.1:${port}`, port, token };
              this.info = info;
              readyReported = true; settled = true; clearTimeout(timer);
              resolve(info);
            }
          } catch {
            console.log(`[sidecar] ${line}`);
          }
        }
      });
      child.on("exit", (code, signal) => {
        if (this.child === child) { this.child = null; this.info = null; }
        if (this.stopping) return;
        const detail = `Sidecar 意外退出（code=${code ?? "null"}, signal=${signal ?? "null"}）${stderrTail ? `\n${stderrTail}` : ""}`;
        writeSidecarErrorLog(detail);
        if (!settled) fail(new Error(detail));
        else this.restart(detail);
      });
    });
  }

  private restart(detail: string): void {
    this.options.onCrash?.(detail);
    if (this.restarts >= 3) {
      void showCrashDialogAndRecover("Sidecar 多次崩溃", detail).finally(() => this.options.onFatal?.());
      return;
    }
    if (this.stopping) return;
    this.restarts += 1;
    this.options.onRecovering?.(this.restarts);
    console.error(`[sidecar] ${detail}；第 ${this.restarts} 次重启`);
    if (this.restartTimer) clearTimeout(this.restartTimer);
    this.restartTimer = setTimeout(() => {
      this.restartTimer = null;
      if (this.stopping) return;
      this.start()
        .then((info) => {
          if (this.stabilityTimer) clearTimeout(this.stabilityTimer);
          this.stabilityTimer = setTimeout(() => { this.restarts = 0; this.stabilityTimer = null; }, 30_000);
          this.stabilityTimer.unref?.();
          this.options.onRestart?.(info);
        })
        .catch((error: unknown) => {
          const msg = error instanceof Error ? error.message : String(error);
          void showCrashDialogAndRecover("Sidecar 重启失败", msg).finally(() => this.options.onFatal?.());
        });
    }, 1000);
  }

  private async migrateLegacyAppData(legacyAppDir: string, userDataDir: string, onStage?: (msg: string) => void): Promise<void> {
    const marker = path.join(userDataDir, ".legacy-migrated");
    const targetUserDb = path.join(userDataDir, "database", "user.db");
    const legacyUserDb = path.join(legacyAppDir, "database", "user.db");
    if (fs.existsSync(marker) || !fs.existsSync(legacyUserDb)) return;
    if (fs.existsSync(targetUserDb)) { console.warn(`[sidecar] 目标 user.db 已存在但无迁移标记，跳过覆盖: ${targetUserDb}`); return; }
    onStage?.("正在迁移旧版数据，请稍候…");
    const tmpDir = path.join(userDataDir, ".migrate-tmp");
    const copyOpts = { recursive: true, force: false, errorOnExist: false, filter: (s: string) => !fs.lstatSync(s).isSymbolicLink() };
    const committed: Array<{ dst: string; backup?: string }> = [];
    try {
      await fs.promises.rm(tmpDir, { recursive: true, force: true });
      await fs.promises.mkdir(tmpDir, { recursive: true });
      const copied: string[] = [];
      for (const d of ["database", "data"]) {
        const src = path.join(legacyAppDir, d);
        if (fs.existsSync(src)) { await fs.promises.cp(src, path.join(tmpDir, d), copyOpts); copied.push(d); }
      }
      for (const side of ["user.db-wal", "user.db-shm"]) {
        const srcSide = path.join(legacyAppDir, "database", side);
        const dstSide = path.join(tmpDir, "database", side);
        if (fs.existsSync(srcSide) && !fs.lstatSync(srcSide).isSymbolicLink() && !fs.existsSync(dstSide)) {
          await fs.promises.copyFile(srcSide, dstSide);
        }
      }
      const tmpDb = path.join(tmpDir, "database", "user.db");
      if (!fs.existsSync(tmpDb) || (await fs.promises.stat(tmpDb)).size < SQLITE_MAGIC.length || !(await hasSqliteMagicHeader(tmpDb))) {
        throw new Error("迁移临时库校验失败（非有效 SQLite 数据库）");
      }
      for (const d of copied) {
        const dst = path.join(userDataDir, d);
        const stage = path.join(tmpDir, d);
        if (fs.existsSync(dst)) {
          const backup = path.join(tmpDir, `${d}.bak`);
          await fs.promises.cp(dst, backup, copyOpts);
          committed.push({ dst, backup });
          await fs.promises.cp(stage, dst, copyOpts);
        } else {
          await fs.promises.rename(stage, dst);
          committed.push({ dst });
        }
      }
      await fs.promises.writeFile(marker, new Date().toISOString(), "utf8");
      console.log(`[sidecar] 已自动迁移旧安装目录数据到 ${userDataDir}`);
    } catch (error) {
      for (const entry of committed.reverse()) {
        await fs.promises.rm(entry.dst, { recursive: true, force: true }).catch(() => {});
        if (entry.backup && fs.existsSync(entry.backup)) {
          await fs.promises.rename(entry.backup, entry.dst).catch(() => {});
        }
      }
      console.error("[sidecar] 迁移旧目录数据失败", error);
      throw error instanceof Error ? error : new Error(`迁移旧目录数据失败: ${String(error)}`);
    } finally {
      await fs.promises.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
    }
  }

  private clearTimers(): void {
    if (this.restartTimer) { clearTimeout(this.restartTimer); this.restartTimer = null; }
    if (this.stabilityTimer) { clearTimeout(this.stabilityTimer); this.stabilityTimer = null; }
  }
  async stopGraceful(timeoutMs = 700): Promise<void> {
    this.stopping = true; this.clearTimers();
    const child = this.child; const info = this.info; this.child = null; this.info = null;
    if (!child || child.exitCode !== null || child.signalCode !== null) return;
    if (info) {
      const exited = new Promise<void>((res) => {
        const done = () => { clearTimeout(t); res(); };
        const t = setTimeout(() => { child.removeListener("exit", done); res(); }, timeoutMs);
        child.once("exit", done);
      });
      try {
        await fetch(`${info.url}/api/system/shutdown`, { method: "POST", headers: { "X-App-Token": info.token }, signal: AbortSignal.timeout(Math.min(400, timeoutMs)) });
      } catch { /* ignore network errors during shutdown */ }
      await exited;
    }
    if (child.exitCode === null && child.signalCode === null) terminateTree(child);
  }
  stop(): void {
    this.stopping = true; this.clearTimers();
    const child = this.child; this.child = null; this.info = null;
    if (child && child.exitCode === null && child.signalCode === null) terminateTree(child);
  }
}
