/** Electron 本地 app://eve 自定义协议：直读 web/dist、注入持久化主题并代理本地图标缓存。 */
import { protocol } from "electron";
import fs from "node:fs";
import path from "node:path";

export const APP_SCHEME = "app";
export const APP_ORIGIN = "app://eve";
export const APP_URL = "app://eve/";

/** 解析 URL 的源：自定义 app:// 协议在 WHATWG URL 中 origin 为 "null"，显式归一为 app://host。 */
export function safeOrigin(rawUrl: string): string {
  try {
    const u = new URL(rawUrl);
    return u.protocol === `${APP_SCHEME}:` ? `${u.protocol}//${u.host}` : u.origin;
  } catch { return ""; }
}

const MIME_MAP: Record<string, string> = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
  ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon",
  ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf",
};
const VALID_ACCENTS = new Set(["orange", "green", "blue", "crimson"]);
let themeCache: { path: string; mtimeMs: number; style: { themeId: string; accent: string; bg: string } } | null = null;
const normalizeTarget = (distDir: string, pathname: string): { distRoot: string; rel: string; target: string; indexFile: string } | null => {
  const distRoot = path.resolve(distDir); let rel = "";
  try { rel = decodeURIComponent(pathname).replace(/^\/+/, ""); } catch { return null; }
  if (rel.startsWith("api/")) return null;
  const target = path.resolve(distRoot, rel);
  return target !== distRoot && !target.startsWith(distRoot + path.sep) ? null : { distRoot, rel, target, indexFile: path.join(distRoot, "index.html") };
};
/** 在 app.whenReady() 之前注册 app:// 为标准安全协议，支持 Fetch 与 localStorage。 */
export function registerAppScheme(): void {
  protocol.registerSchemesAsPrivileged([{ scheme: APP_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true } }]);
}
/** 读取持久化主题设置（按 settingsPath + mtimeMs 缓存），返回首帧背景色、theme id 与强调色。 */
export function readThemeStyle(userDataDir: string): { themeId: string; accent: string; bg: string } {
  const settingsPath = [
    process.env.EVE_ASSISTANT_APP_ROOT ? path.join(process.env.EVE_ASSISTANT_APP_ROOT, "data", "settings.json") : "",
    path.join(userDataDir, "data", "settings.json"), path.resolve(__dirname, "..", "..", "data", "settings.json"), path.join(userDataDir, "settings.json"),
  ].find((p) => p && fs.existsSync(p));
  if (!settingsPath) return { themeId: "rhine-lab-dark", accent: "orange", bg: "#0d1015" };
  let mtimeMs = -1; try { mtimeMs = fs.statSync(settingsPath).mtimeMs; } catch { /* ignore */ }
  if (themeCache && themeCache.path === settingsPath && themeCache.mtimeMs === mtimeMs) return themeCache.style;
  let themeId = "rhine-lab-dark", accent = "orange";
  try {
    const s = JSON.parse(fs.readFileSync(settingsPath, "utf8")) as { theme?: string; rhine?: { accent?: string } };
    if (String(s.theme ?? "").includes("light")) themeId = "rhine-lab-light";
    if (VALID_ACCENTS.has(String(s.rhine?.accent ?? ""))) accent = String(s.rhine?.accent);
  } catch { /* 读取失败回退默认暗色 */ }
  return (themeCache = { path: settingsPath, mtimeMs, style: { themeId, accent, bg: themeId === "rhine-lab-light" ? "#f3f0e8" : "#0d1015" } }).style;
}

const injectThemeHtml = (html: string, userDataDir: string): string => {
  const { themeId, accent, bg } = readThemeStyle(userDataDir);
  const p = html.replace('data-theme="rhine-lab-dark"', `data-theme="${themeId}"`).replace('data-accent="orange"', `data-accent="${accent}"`);
  return p.includes("</head>") ? p.replace("</head>", `<style id="rhine-boot-bg">html,body,#root{background-color:${bg};}</style></head>`) : p;
};
/** 读取 index.html 并注入持久化主题属性与首帧背景色，消除启动闪白。 */
export const renderThemedIndexHtml = (indexPath: string, userDataDir: string): string => injectThemeHtml(fs.readFileSync(indexPath, "utf8"), userDataDir);
const safeRealFile = (root: string, candidate: string): string | null => {
  try {
    const realRoot = fs.realpathSync(root);
    const realTarget = fs.realpathSync(candidate);
    return (realTarget === realRoot || realTarget.startsWith(realRoot + path.sep)) && fs.statSync(realTarget).isFile() ? realTarget : null;
  } catch { return null; }
};
/** 严格解析 dist 静态资源路径（防路径穿越与符号链接逃逸）；非 /api/ 非 /assets/ 缺失时回退 index.html。 */
export function resolveDistFile(distDir: string, pathname: string): { file: string; isIndex: boolean } | null {
  const norm = normalizeTarget(distDir, pathname);
  if (!norm) return null;
  const hit = norm.rel ? safeRealFile(norm.distRoot, norm.target) : null;
  if (hit) return { file: hit, isIndex: hit === path.join(fs.realpathSync(norm.distRoot), "index.html") };
  if (norm.rel.startsWith("assets/")) return null;
  const idx = safeRealFile(norm.distRoot, norm.indexFile);
  return idx ? { file: idx, isIndex: true } : null;
}
async function resolveDistFileAsync(distDir: string, pathname: string): Promise<{ file: string; isIndex: boolean } | null> {
  return resolveDistFile(distDir, pathname);
}
/** 注册 app://eve 协议处理器，静态资源与图标异步直读本地缓存并回退 Sidecar。 */
export function registerAppProtocol(distDir: string, userDataDir: string, getBackendUrl: () => string, appDir?: string): void {
  protocol.handle(APP_SCHEME, async (req) => {
    const url = new URL(req.url);
    const iconMatch = /^\/api\/icons\/(\d+)\.png$/.exec(url.pathname);
    if (iconMatch) {
      for (const dir of [path.join(userDataDir, "data", "caches", "icons"), ...(appDir ? [path.join(appDir, "data", "caches", "icons")] : [])]) try { return new Response(await fs.promises.readFile(path.join(dir, `${iconMatch[1]}.png`)), { headers: { "Content-Type": "image/png", "Cache-Control": "public, max-age=86400" } }); } catch { /* next */ }
      const backend = getBackendUrl();
      if (backend) try { return await fetch(`${backend}${url.pathname}`); } catch { return new Response("icon unavailable", { status: 404 }); }
      return new Response("icon not found", { status: 404 });
    }
    if (url.pathname.startsWith("/api/")) return new Response("not found", { status: 404 });
    const resolved = await resolveDistFileAsync(distDir, url.pathname);
    if (!resolved) return new Response("not found", { status: 404 });
    const body = resolved.isIndex ? injectThemeHtml(await fs.promises.readFile(resolved.file, "utf8"), userDataDir) : await fs.promises.readFile(resolved.file);
    const headers: Record<string, string> = resolved.isIndex ? { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } : { "Content-Type": MIME_MAP[path.extname(resolved.file).toLowerCase()] ?? "application/octet-stream" };
    return new Response(body, { headers });
  });
}
