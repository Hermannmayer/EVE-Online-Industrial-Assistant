/** 关注列表面板的列表项右键菜单。 */

import React from "react";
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
}) => (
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
              label: "设置买价阈值",
              icon: "bell",
              onClick: () => onOpenThreshold(ctxMenu.item, "buy"),
            },
            {
              key: "sell-th",
              label: "设置卖价阈值",
              icon: "bell",
              onClick: () => onOpenThreshold(ctxMenu.item, "sell"),
            },
            {
              key: "copy-mb",
              label: "复制 Multibuy",
              icon: "copy",
              onClick: () => void onCopyMultibuy(ctxMenu.item, 1),
            },
            ...(onOpenItemDetail
              ? [
                  {
                    key: "detail",
                    label: "打开详情抽屉",
                    icon: "chart-line",
                    onClick: () =>
                      onOpenItemDetail(ctxMenu.item.type_id, ctxMenu.item.name, ctxMenu.item.region_id),
                  },
                ]
              : []),
            { key: "div-1", divider: true },
            {
              key: "delete",
              label: "删除",
              icon: "trash",
              danger: true,
              onClick: () => onRequestDelete(ctxMenu.item),
            },
          ] satisfies RhineMenuItem[])
        : []
    }
  />
);
