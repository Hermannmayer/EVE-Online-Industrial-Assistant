/**
 * LauncherWindow 的展示常量与格式化辅助函数。
 */

export function fmtHms(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

export const LAUNCHER_CATEGORIES = [
  { value: "", labelKey: "windows.launcher.categories.all" },
  { value: "manufacturing", labelKey: "windows.launcher.categories.manufacturing" },
  { value: "reaction", labelKey: "windows.launcher.categories.reaction" },
  { value: "research", labelKey: "windows.launcher.categories.research" },
  { value: "copying", labelKey: "windows.launcher.categories.copying" },
  { value: "invention", labelKey: "windows.launcher.categories.invention" },
];

export const LINE_COLORS: Record<string, string> = {
  manufacturing: "var(--primary)",
  research: "var(--accent-cyan)",
  science: "var(--accent-cyan)",
  reaction: "var(--accent-green)",
};

export function statusTokenToColor(token: string): string {
  if (token === "ACCENT_RED") return "var(--accent-red)";
  if (token === "ACCENT_GREEN") return "var(--accent-green)";
  if (token === "ACCENT_YELLOW") return "var(--accent-yellow)";
  return "var(--primary)";
}
