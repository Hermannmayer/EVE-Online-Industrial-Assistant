/** Sidecar 启动失败/连续崩溃时的日志落盘与原生诊断恢复弹窗。 */
import { app, dialog, shell } from "electron";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export function assistantHomeDir(): string {
  return path.join(os.homedir(), ".eve-assistant");
}

export function assistantLogDir(): string {
  return path.join(assistantHomeDir(), "logs");
}

/** 轻量脱敏：防止崩溃弹窗文本或 fallback 报告泄露用户路径或 API Key。 */
export function redactCrashDetail(text: string): string {
  return text
    .replace(/([A-Za-z]:\\Users\\)[^\\/\r\n"']+/g, "$1<USER>")
    .replace(/(\/home\/|\/Users\/)[^/\r\n"']+/g, "$1<USER>")
    .replace(/sk-[A-Za-z0-9_-]+/g, "[REDACTED_API_KEY]")
    .replace(/(Bearer|Basic)\s+\S+/gi, "$1 [REDACTED]")
    .replace(/\b(?:dpapi|b64|keyring):[A-Za-z0-9+/=._:-]+/gi, "[REDACTED_SECRET]");
}

/** 将 Sidecar 最近错误落盘到 ~/.eve-assistant/logs/sidecar_last_error.log。 */
export function writeSidecarErrorLog(detail: string): string {
  const logDir = assistantLogDir();
  const target = path.join(logDir, "sidecar_last_error.log");
  try {
    fs.mkdirSync(logDir, { recursive: true });
    const content = `[${new Date().toISOString()}]\n${redactCrashDetail(detail)}\n`;
    fs.writeFileSync(target, content, "utf8");
  } catch {
    // 落盘失败不阻塞弹窗展示
  }
  return target;
}

function resolvePythonBundleCmd(): { command: string; argsPrefix: string[]; cwd: string; env: NodeJS.ProcessEnv } {
  if (app.isPackaged) {
    const backend = path.join(process.resourcesPath, "backend");
    const appDir = path.join(backend, "app");
    const site = path.join(backend, "site-packages");
    const command = process.platform === "win32"
      ? path.join(backend, "python", "python.exe")
      : path.join(backend, "python", "bin", "python3");
    return {
      command,
      argsPrefix: ["-m", "services.infra.diagnostic_bundle"],
      cwd: appDir,
      env: { ...process.env, EVE_ASSISTANT_APP_ROOT: app.getPath("userData"), PYTHONPATH: [site, appDir].join(path.delimiter) },
    };
  }
  const root = path.resolve(__dirname, "..", "..");
  const fallback = process.platform === "win32"
    ? path.join(root, ".venv", "Scripts", "python.exe")
    : path.join(root, ".venv", "bin", "python");
  return { command: process.env.EVE_PYTHON || fallback, argsPrefix: ["-m", "services.infra.diagnostic_bundle"], cwd: root, env: process.env };
}

function exportFallbackReport(detail: string): string {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const outDir = app.getPath("desktop") || app.getPath("userData");
  const zipPath = path.join(outDir, `eve-diag-${stamp}.zip`);
  const spec = resolvePythonBundleCmd();
  const proc = spawnSync(spec.command, [...spec.argsPrefix, "--out", zipPath, "--mode", "electron_fallback"], {
    cwd: spec.cwd,
    env: spec.env,
    windowsHide: true,
    timeout: 15_000,
  });
  if (proc.status === 0 && fs.existsSync(zipPath)) return zipPath;
  const txtPath = path.join(outDir, `eve-diag-${stamp}.txt`);
  fs.writeFileSync(txtPath, `EVE Online Industrial Assistant Crash Report\n${new Date().toISOString()}\n\n${redactCrashDetail(detail)}\n`, "utf8");
  return txtPath;
}

/** 展示可恢复的原生错误对话框：支持导出诊断包、打开日志目录或退出。 */
export async function showCrashDialogAndRecover(title: string, detail: string): Promise<void> {
  writeSidecarErrorLog(detail);
  const res = await dialog.showMessageBox({
    type: "error",
    title,
    message: title,
    detail: redactCrashDetail(detail).slice(0, 1200),
    buttons: ["导出诊断包", "打开日志目录", "退出"],
    defaultId: 0,
    cancelId: 2,
    noLink: true,
  });
  if (res.response === 0) {
    try {
      const exported = exportFallbackReport(detail);
      shell.showItemInFolder(exported);
    } catch {
      // 兜底导出异常时不抛未捕获错误
    }
  } else if (res.response === 1) {
    const dir = assistantLogDir();
    fs.mkdirSync(dir, { recursive: true });
    await shell.openPath(dir);
  }
}
