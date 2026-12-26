/** 工业制造域弹窗共享的时长格式化与活动判定辅助函数。 */

import i18n from "../../../i18n";

export function fmtDurationSec(sec: number): string {
  const total = Math.max(0, Math.round(sec));
  if (total === 0) return "0s";
  const d = Math.floor(total / 86400);
  const h = Math.floor((total % 86400) / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const parts: string[] = [];
  if (d > 0) parts.push(i18n.t("dialogs.industry.helpers.duration.days", { n: d }));
  if (h > 0) parts.push(i18n.t("dialogs.industry.helpers.duration.hours", { n: h }));
  if (m > 0) parts.push(i18n.t("dialogs.industry.helpers.duration.minutes", { n: m }));
  if (s > 0 && d === 0) parts.push(i18n.t("dialogs.industry.helpers.duration.seconds", { n: s }));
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
