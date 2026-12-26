/** 市场贸易套利页的纯函数：挂单变化、价格时效与市场树索引。 */

import { DASH } from "./constants";
import i18n from "../../i18n";
import type { MarketTreeNode, TreeIndex } from "./types";

/** 格式化 B 侧挂单变化（正数表示挂单减少，即有人吃单）。 */
export function formatOrderChange(perDay: number | null | undefined): string {
  if (perDay === null || perDay === undefined || Number.isNaN(Number(perDay))) return DASH;
  const n = Number(perDay);
  const arrow = n > 0 ? "↓" : n < 0 ? "↑" : "";
  const locale = i18n.language === "en-US" ? "en-US" : "zh-CN";
  return i18n.t("trade.helpers.perDay", {
    arrow,
    value: Math.abs(n).toLocaleString(locale, { maximumFractionDigits: 0 }),
  });
}

/** 将 UTC 时间戳字符串 `YYYY-MM-DD HH:MM:SS` 转为相对时间描述。 */
export function formatAgeText(ts: string | null | undefined): string {
  if (!ts) return i18n.t("trade.age.noPrice");
  const parsed = Date.parse(ts.includes("T") ? ts : `${ts.replace(" ", "T")}Z`);
  if (Number.isNaN(parsed)) return String(ts);
  const minutes = (Date.now() - parsed) / 60000;
  if (minutes < 2) return i18n.t("trade.age.justNow");
  if (minutes < 120) return i18n.t("trade.age.minutesAgo", { minutes: Math.round(minutes) });
  const hours = minutes / 60;
  if (hours < 48) return i18n.t("trade.age.hoursAgo", { hours: Math.round(hours) });
  return i18n.t("trade.age.daysAgo", { days: Math.round(hours / 24) });
}

/** 按深度优先构建扁平市场树，并返回子树 ID 查询方法。 */
export function buildTreeIndex(nodes: MarketTreeNode[]): TreeIndex {
  const childrenMap = new Map<number | null, MarketTreeNode[]>();
  const nodeMap = new Map<number, MarketTreeNode>();
  for (const n of nodes) {
    nodeMap.set(n.id, n);
    const list = childrenMap.get(n.parent_id) ?? [];
    list.push(n);
    childrenMap.set(n.parent_id, list);
  }
  for (const list of childrenMap.values()) {
    list.sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));
  }

  const ordered: TreeIndex["ordered"] = [];
  const walk = (parentId: number | null, depth: number) => {
    const children = childrenMap.get(parentId) ?? [];
    for (const child of children) {
      const hasChildren = (childrenMap.get(child.id)?.length ?? 0) > 0;
      ordered.push({ id: child.id, parent: child.parent_id, name: child.name, depth, hasChildren });
      if (hasChildren) walk(child.id, depth + 1);
    }
  };
  walk(null, 0);

  const getSubtreeIds = (rootId: number): number[] => {
    const out: number[] = [];
    const stack = [rootId];
    while (stack.length > 0) {
      const cur = stack.pop()!;
      out.push(cur);
      const kids = childrenMap.get(cur);
      if (kids) {
        for (const k of kids) stack.push(k.id);
      }
    }
    return out;
  };

  return { ordered, nodeMap, getSubtreeIds };
}
