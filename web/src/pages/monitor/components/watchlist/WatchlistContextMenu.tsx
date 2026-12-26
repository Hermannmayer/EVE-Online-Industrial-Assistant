/** 关注列表面板的列表项右键菜单。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineContextMenu, type RhineMenuItem } from "../../../../components/ui/RhineContextMenu";
import type { ContextMenuState, WatchItem } from "../../types/watchlist";

export interface WatchlistContextMenuProps {
  ctxMenu: ContextMenuState | null;
  onClose: () => void;
  onOpenThreshold: (item: WatchItem, kind: "buy" | "sell") => void;
  onCopyMultibuy: (item: { name: string }, qty?: number) => Promise<void>;
  onOpenItemDetail?: (typeId: number, name: string, regionId?: number) => void;
  onRequestDelete: (item: WatchItem) => void;
}

export const WatchlistContextMenu: React.FC<WatchlistContextMenuProps> = ({
  ctxMenu,
  onClose,
  onOpenThreshold,
  onCopyMultibuy,
  onOpenItemDetail,
  onRequestDelete,
}) => {
  const { t } = useTranslation();
  return (
  <RhineContextMenu
    open={Boolean(ctxMenu)}
    x={ctxMenu?.x ?? 0}
    y={ctxMenu?.y ?? 0}
    onClose={onClose}
    items={
      ctxMenu
        ? ([
            {
              key: "buy-th",
              label: t("monitor.watchlist.threshold.setBuy"),
              icon: "bell",
              onClick: () => onOpenThreshold(ctxMenu.item, "buy"),
            },
            {
              key: "sell-th",
              label: t("monitor.watchlist.threshold.setSell"),
              icon: "bell",
              onClick: () => onOpenThreshold(ctxMenu.item, "sell"),
            },
            {
              key: "copy-mb",
              label: t("monitor.common.copyMultibuy"),
              icon: "copy",
              onClick: () => void onCopyMultibuy(ctxMenu.item, 1),
            },
            ...(onOpenItemDetail
              ? [
                  {
                    key: "detail",
                    label: t("monitor.common.openDetailDrawer"),
                    icon: "chart-line",
                    onClick: () =>
                      onOpenItemDetail(ctxMenu.item.type_id, ctxMenu.item.name, ctxMenu.item.region_id),
                  },
                ]
              : []),
            { key: "div-1", divider: true },
            {
              key: "delete",
              label: t("monitor.watchlist.delete"),
              icon: "trash",
              danger: true,
              onClick: () => onRequestDelete(ctxMenu.item),
            },
          ] satisfies RhineMenuItem[])
        : []
    }
  />
  );
};
