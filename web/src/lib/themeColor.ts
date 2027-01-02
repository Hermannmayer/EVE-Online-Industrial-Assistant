/**
 * 从当前根元素读取计算后 CSS 变量色值，用于 ECharts 等无法直接解析 var() 的渲染器。
 */

/** 读取 `:root` 计算后的 CSS 自定义属性值；无 DOM 或未定义时返回 fallback。 */
export function readThemeCssVar(name: string, fallback: string): string {
  if (typeof window === "undefined" || typeof document === "undefined") return fallback;
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return val || fallback;
}

/** 转义文本中的 HTML 特殊字符，防止拼接进 ECharts HTML tooltip 时发生注入。 */
export function escapeHtml(raw: unknown): string {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
