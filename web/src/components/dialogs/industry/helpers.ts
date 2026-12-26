/** 工业制造域弹窗共享的时长格式化与活动判定辅助函数。 */

export function fmtDurationSec(sec: number): string {
  const total = Math.max(0, Math.round(sec));
  if (total === 0) return "0s";
  const d = Math.floor(total / 86400);
  const h = Math.floor((total % 86400) / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const parts: string[] = [];
  if (d > 0) parts.push(`${d}天`);
  if (h > 0) parts.push(`${h}时`);
  if (m > 0) parts.push(`${m}分`);
  if (s > 0 && d === 0) parts.push(`${s}秒`);
  return parts.join("");
}

export function isResearchActivity(act: string): boolean {
  return (
    act === "copying" ||
    act === "invention" ||
    act === "research_material" ||
    act === "research_time" ||
    act === "researching_material_efficiency" ||
    act === "researching_time_efficiency"
  );
}
