import { app, dialog } from "electron";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { randomUUID } from "node:crypto";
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

export class Sidecar {
  private child: ChildProcessWithoutNullStreams | null = null;
  private stopping = false;
  private restarts = 0;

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
    const tail = ["--host", "127.0.0.1", "--port", "0", "--token", token, "--parent-pid", String(process.pid)];
    if (app.isPackaged) {
      const backend = path.join(process.resourcesPath, "backend");
      const appDir = path.join(backend, "app");
      const site = path.join(backend, "site-packages");
      const command =
        process.platform === "win32"
          ? path.join(backend, "python", "python.exe")
          : path.join(backend, "python", "bin", "python3");
      return {
        command,
        args: [path.join(appDir, "api", "server.py"), ...tail],
        cwd: appDir,
        env: { ...process.env, PYTHONPATH: [site, appDir].join(path.delimiter) },
      };
    }
    const root = path.resolve(__dirname, "..", "..");
    const fallback = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
    return {
      command: process.env.EVE_PYTHON || fallback,
      args: ["api/server.py", ...tail],
      cwd: root,
      env: { ...process.env },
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
      let buffer = "";
      let stderrTail = "";
      const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        child.kill();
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
            if (message.ready === true && Number.isInteger(message.port)) {
              const port = Number(message.port);
              if (!settled) {
                settled = true;
                clearTimeout(timer);
                resolve({ url: `http://127.0.0.1:${port}`, port, token });
              }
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
    this.restarts += 1;
    console.error(`[sidecar] ${detail}；第 ${this.restarts} 次重启`);
    setTimeout(() => {
      this.start()
        .then((info) => {
          this.restarts = 0;
          this.options.onRestart?.(info);
        })
        .catch((error: unknown) => {
          dialog.showErrorBox("Sidecar 重启失败", error instanceof Error ? error.message : String(error));
          this.options.onFatal?.();
        });
    }, 1000);
  }

  stop(): void {
    this.stopping = true;
    const child = this.child;
    this.child = null;
    if (child && !child.killed) child.kill();
  }
}
