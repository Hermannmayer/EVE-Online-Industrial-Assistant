/** LP 商店表格的右键菜单构建纯函数。 */

import type { TableContextItem } from "../../../../components/table/RhineDataTable";
import { fmtNum } from "../../../../lib/api";
import type { LpRow, LpStorePaneProps } from "../../types/lpStore";

export interface LpContextMenuActions {
  favoriteCorps: string[];
  onSelectItem?: LpStorePaneProps["onSelectItem"];
  onOpenBpcPanel: (row: LpRow) => void;
  onToggleFavCorp: (corpName: string) => void;
  onAskAi?: LpStorePaneProps["onAskAi"];
  onCopyMultibuy: (row: LpRow) => void;
}

export function buildLpContextMenu(row: LpRow, actions: LpContextMenuActions): TableContextItem<LpRow>[] {
  const { favoriteCorps, onSelectItem, onOpenBpcPanel, onToggleFavCorp, onAskAi, onCopyMultibuy } = actions;
  const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
  const isFav = favoriteCorps.includes(row.corp_name);
  const items: TableContextItem<LpRow>[] = [
    { label: "查看 K 线", onClick: () => onSelectItem?.(row.type_id, row.name) },
    { label: "复制 Multibuy", onClick: () => onCopyMultibuy(row) },
  ];
  if (isBpc) {
    items.push({ label: "拆料看缺口", onClick: () => onOpenBpcPanel(row) });
  }
  if (row.corp_name) {
    items.push({
      label: isFav ? `取消收藏「${row.corp_name}」` : `★ 收藏军团「${row.corp_name}」`,
      onClick: () => onToggleFavCorp(row.corp_name),
    });
  }
  if (onAskAi) {
    items.push({ label: "", separator: true });
    items.push({
      label: "问 AI 分析",
      onClick: () =>
        onAskAi(
          `请分析 LP 兑品「${row.name}」（军团 ${row.corp_name}，${row.lp_cost} LP，ISK/LP ${fmtNum(row.isk_per_lp, 0)}）的兑换建议`,
          [{ id: String(row.type_id), label: row.name, type: "item" }]
        ),
    });
  }
  return items;
}
