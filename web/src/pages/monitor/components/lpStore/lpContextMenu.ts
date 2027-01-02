/** LP 商店表格的右键菜单构建纯函数。 */

import type { TFunction } from "i18next";
import type { TableContextItem } from "../../../../components/table/RhineDataTable";
import { fmtNum } from "../../../../lib/api";
import type { LpRow, LpStorePaneProps } from "../../types/lpStore";

export interface LpContextMenuActions {
  favoriteCorps: string[];
  onSelectItem?: LpStorePaneProps["onSelectItem"];
  onOpenBpcPanel: (row: LpRow) => void;
  onOpenCorpStations?: (corpId: number, corpName: string) => void;
  onToggleFavCorp: (corpName: string) => void;
  onAskAi?: LpStorePaneProps["onAskAi"];
  onCopyMultibuy: (row: LpRow) => void;
}

export function buildLpContextMenu(
  row: LpRow,
  actions: LpContextMenuActions,
  t: TFunction
): TableContextItem<LpRow>[] {
  const { favoriteCorps, onSelectItem, onOpenBpcPanel, onOpenCorpStations, onToggleFavCorp, onAskAi, onCopyMultibuy } = actions;
  const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
  const targetTid = isBpc && row.product_type_id && row.product_type_id > 0 ? row.product_type_id : row.type_id;
  const targetName = isBpc && row.product_name ? row.product_name : row.name;
  const isFav = favoriteCorps.includes(row.corp_name);
  const items: TableContextItem<LpRow>[] = [
    { label: t("monitor.lp.viewKline"), onClick: () => onSelectItem?.(targetTid, targetName) },
    { label: t("monitor.common.copyMultibuy"), onClick: () => onCopyMultibuy(row) },
  ];
  if (isBpc) {
    items.push({ label: t("monitor.lp.openBpcBreakdown"), onClick: () => onOpenBpcPanel(row) });
  }
  if (onOpenCorpStations && row.corp_id > 0) {
    items.push({
      label: t("monitor.lp.viewExchangeStationsForCorp", { name: row.corp_name }),
      onClick: () => onOpenCorpStations(row.corp_id, row.corp_name),
    });
  }
  if (row.corp_name) {
    items.push({
      label: isFav
        ? t("monitor.lp.unfavoriteCorp", { name: row.corp_name })
        : t("monitor.lp.favoriteCorpStar", { name: row.corp_name }),
      onClick: () => onToggleFavCorp(row.corp_name),
    });
  }
  if (onAskAi) {
    items.push({ label: "", separator: true });
    items.push({
      label: t("monitor.lp.askAiAnalyze"),
      onClick: () =>
        onAskAi(
          t("monitor.lp.aiPromptContextMenu", {
            name: row.name,
            corp: row.corp_name,
            lpCost: row.lp_cost,
            iskPerLp: fmtNum(row.isk_per_lp, 0),
          }),
          [{ id: String(row.type_id), label: row.name, type: "item" }]
        ),
    });
  }
  return items;
}
