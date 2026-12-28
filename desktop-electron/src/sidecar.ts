import { app, dialog } from "electron";
import { spawn, spawnSync, type ChildProcessWithoutNullStreams } from "node:child_process";
import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export interface SidecarInfo {
  url: string;
  port: number;
  token: string;
}

interface SidecarOptions {
  onRestart?: (info: SidecarInfo) => void;
  onFatal?: () => void;
}

/**
 * 探测 Sidecar 健康检查端点：最多 10 次、每次间隔 100ms、单次请求 1s 超时。
 * 返回是否收到 HTTP 200。
 */
async function waitForHealth(port: number): Promise<boolean> {
  const url = `http://127.0.0.1:${port}/api/health`;
  for (let attempt = 0; attempt < 10; attempt += 1) {
    const controller = new AbortController();
    const requestTimer = setTimeout(() => controller.abort(), 1000);
    try {
      const response = await fetch(url, { signal: controller.signal });
      await response.text();
      if (response.status === 200) return true;
    } catch {
    } finally {
      clearTimeout(requestTimer);
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  return false;
}

/**
 * 终止 Sidecar 及其子进程树：Windows 通过 taskkill /T /F 同步清理；
 * POSIX 先发 SIGTERM，500ms 后仍未退出再发 SIGKILL。无返回值，副作用为向进程发送终止信号。
 */
function terminateTree(child: ChildProcessWithoutNullStreams): void {
  const pid = child.pid;
  if (!pid) {
    child.kill();
    return;
  }
  if (process.platform === "win32") {
    spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"], { windowsHide: true });
    return;
  }
  try {
    child.kill("SIGTERM");
  } catch {
    return;
  }
  const forceTimer = setTimeout(() => {
    if (child.exitCode === null && child.signalCode === null) {
      try {
        child.kill("SIGKILL");
      } catch {
        // 进程在宽限期结束后已自行退出。
      }
    }
  }, 500);
  forceTimer.unref();
}

export class Sidecar {
  private child: ChildProcessWithoutNullStreams | null = null;
  private stopping = false;
  private restarts = 0;
  private restartTimer: NodeJS.Timeout | null = null;
  private stabilityTimer: NodeJS.Timeout | null = null;

  constructor(private readonly options: SidecarOptions = {}) {}

  get running(): boolean {
    return Boolean(this.child && !this.child.killed);
  }

  private command(token: string): {
    command: string;
    args: string[];
    cwd: string;
    env: NodeJS.ProcessEnv;
  } {
    const tail = ["--host", "127.0.0.1", "--port", "0", "--parent-pid", String(process.pid)];
    if (app.isPackaged) {
      const backend = path.join(process.resourcesPath, "backend");
      const appDir = path.join(backend, "app");
      const site = path.join(backend, "site-packages");
      const userDataDir = app.getPath("userData");
      this.migrateLegacyAppData(appDir, userDataDir);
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
    const root = path.resolve(__dirname, "..", "..");
    const fallback = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
    return {
      command: process.env.EVE_PYTHON || fallback,
      args: ["api/server.py", ...tail],
      cwd: root,
      env: { ...process.env, EVE_API_TOKEN: token },
    };
  }

  async start(): Promise<SidecarInfo> {
    if (this.child) throw new Error("Sidecar 已在运行");
    this.stopping = false;
    const token = randomUUID();
    const spec = this.command(token);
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

      const confirmReady = async (port: number): Promise<void> => {
        const healthy = await waitForHealth(port);
        if (settled) return;
        if (!healthy) {
          this.stopping = true;
          terminateTree(child);
          fail(new Error(`Sidecar 已报告就绪但 /api/health 未返回 200（port=${port}）${stderrTail ? `: ${stderrTail}` : ""}`));
          return;
        }
        settled = true;
        clearTimeout(timer);
        resolve({ url: `http://127.0.0.1:${port}`, port, token });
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
              readyReported = true;
              void confirmReady(port);
            }
          } catch {
            console.log(`[sidecar] ${line}`);
          }
        }
      });
      child.on("exit", (code, signal) => {
        if (this.child === child) this.child = null;
        if (this.stopping) return;
        const detail = `Sidecar 意外退出（code=${code ?? "null"}, signal=${signal ?? "null"}）${stderrTail ? `\n${stderrTail}` : ""}`;
        if (!settled) fail(new Error(detail));
        else this.restart(detail);
      });
    });
  }

  private restart(detail: string): void {
    if (this.restarts >= 3) {
      dialog.showErrorBox("Sidecar 多次崩溃", detail);
      this.options.onFatal?.();
      return;
    }
    if (this.stopping) return;
    this.restarts += 1;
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
          dialog.showErrorBox("Sidecar 重启失败", error instanceof Error ? error.message : String(error));
          this.options.onFatal?.();
        });
    }, 1000);
  }

  private migrateLegacyAppData(legacyAppDir: string, userDataDir: string): void {
    const marker = path.join(userDataDir, ".legacy-migrated");
    const targetUserDb = path.join(userDataDir, "database", "user.db");
    const legacyUserDb = path.join(legacyAppDir, "database", "user.db");
    if (fs.existsSync(marker) || fs.existsSync(targetUserDb) || !fs.existsSync(legacyUserDb)) return;
    const stageDir = path.join(userDataDir, ".legacy-migration-stage");
    try {
      fs.rmSync(stageDir, { recursive: true, force: true });
      fs.mkdirSync(stageDir, { recursive: true });
      for (const d of ["database", "data"]) {
        const src = path.join(legacyAppDir, d);
        if (fs.existsSync(src)) fs.cpSync(src, path.join(stageDir, d), { recursive: true, force: true });
      }
      for (const d of ["database", "data"]) {
        const stg = path.join(stageDir, d);
        if (fs.existsSync(stg)) fs.cpSync(stg, path.join(userDataDir, d), { recursive: true, force: false, errorOnExist: false });
      }
      fs.writeFileSync(marker, new Date().toISOString(), "utf8");
      console.log(`[sidecar] 已自动迁移旧安装目录数据到 ${userDataDir}`);
    } catch (error) {
      console.error("[sidecar] 迁移旧目录数据失败", error);
    } finally {
      fs.rmSync(stageDir, { recursive: true, force: true });
    }
  }

  stop(): void {
    this.stopping = true;
    if (this.restartTimer) { clearTimeout(this.restartTimer); this.restartTimer = null; }
    if (this.stabilityTimer) { clearTimeout(this.stabilityTimer); this.stabilityTimer = null; }
    const child = this.child;
    this.child = null;
    if (child && child.exitCode === null && child.signalCode === null) terminateTree(child);
  }
}
