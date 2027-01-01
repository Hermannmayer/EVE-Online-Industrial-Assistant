/**
 * 项目开源元信息单一真相源：统一维护 GitHub 仓库地址、作者署名、许可证、版本解析与推荐文案。
 */

export const PROJECT_AUTHOR = "Hermannmayer";
export const PROJECT_REPO_SLUG = "Hermannmayer/EVE-Online-Industrial-Assistant";
export const PROJECT_LICENSE = "MIT";

export const PROJECT_URLS = {
  repo: "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant",
  releases: "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases",
  issues: "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues",
  newIssue: "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues/new",
} as const;

/**
 * 解析用于界面展示的应用版本号：优先使用后端返回的 app_version，其次使用构建 fallback；
 * 对空值或开发占位值 "0.0.0" 返回空串。
 */
export function resolveDisplayVersion(
  settingsRaw?: Record<string, unknown>,
  fallback?: string
): string {
  const backendVer =
    typeof settingsRaw?.app_version === "string" ? settingsRaw.app_version.trim() : "";
  const raw = backendVer || String(fallback ?? "").trim();
  const normalized = raw.replace(/^v/i, "");
  if (!normalized || normalized === "0.0.0") return "";
  return normalized;
}

/**
 * 生成适合分享到群聊或社区的一键推荐文案（包含 GitHub 仓库直达链接）。
 */
export function buildShareSnippet(template: string): string {
  return template.includes("{{url}}")
    ? template.replace(/\{\{url\}\}/g, PROJECT_URLS.repo)
    : `${template.trim()} ${PROJECT_URLS.repo}`.trim();
}
