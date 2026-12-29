/** 关注列表面板左侧的枢纽筛选、排序、列表与底部操作栏。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type {
  KeyboardEvent as ReactKeyboardEvent,
  MouseEvent as ReactMouseEvent,
  RefObject,
} from "react";
import { RhineButton, RhineSelect } from "../../../../components/ui/RhineControls";
import { fmtIsk } from "../../../../lib/api";
import type { HubOption, WatchItem } from "../../types/watchlist";
import { SORT_OPTIONS, fmtDistBadge, fmtPct, pctClass } from "./watchlistFormat";

export interface WatchlistLeftPaneProps {
  items: WatchItem[];
  hubs: HubOption[];
  loading: boolean;
  filterRegion: string;
  sortKey: string;
  selectedId: number | null;
  activeItem: WatchItem | null;
  listRef: RefObject<HTMLDivElement | null>;
  onFilterRegionChange: (value: string) => void;
  onSortKeyChange: (value: string) => void;
  onSelect: (id: number) => void;
  onOpenThreshold: (item: WatchItem, kind: "buy" | "sell") => void;
  onItemContextMenu: (ev: ReactMouseEvent<HTMLDivElement>, item: WatchItem) => void;
  onListKeyDown: (e: ReactKeyboardEvent<HTMLDivElement>) => void;
  onRefresh: () => void;
  onCheckAlerts?: () => void;
  checkingAlerts?: boolean;
  onDeleteActive: () => void;
}

export const WatchlistLeftPane: React.FC<WatchlistLeftPaneProps> = ({
  items,
  hubs,
  loading,
  filterRegion,
  sortKey,
  selectedId,
  activeItem,
  listRef,
  onFilterRegionChange,
  onSortKeyChange,
  onSelect,
  onOpenThreshold,
  onItemContextMenu,
  onListKeyDown,
  onRefresh,
  onCheckAlerts,
  checkingAlerts = false,
  onDeleteActive,
}) => {
  const { t } = useTranslation();
  return (
  <div className="h-full flex flex-col bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[2px] min-h-0">
    <div className="p-2 border-b border-[var(--border)]/70 flex flex-col gap-1.5 shrink-0">
      <div className="flex items-center gap-1.5">
        <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.watchlist.hub")}
        </span>
        <RhineSelect
          size="compact"
          value={filterRegion}
          onChange={onFilterRegionChange}
          options={[
            { value: "all", label: t("monitor.watchlist.allHubs") },
            ...hubs.map((h) => ({ value: h.name, label: h.name })),
          ]}
          className="flex-1 min-w-0"
        />
      </div>
      <div className="flex items-center gap-1.5">
        <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.watchlist.sortLabel")}
        </span>
        <RhineSelect
          size="compact"
          value={sortKey}
          onChange={onSortKeyChange}
          options={SORT_OPTIONS.map((opt) => ({
            value: opt.value,
            label: t(opt.labelKey),
          }))}
          className="flex-1 min-w-0"
        />
      </div>
    </div>

    <div
      ref={listRef}
      tabIndex={0}
      onKeyDown={onListKeyDown}
      className="flex-1 min-h-0 overflow-auto outline-none"
    >
      {loading && items.length === 0 ? (
        <div className="py-10 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
          {t("monitor.common.loading")}
        </div>
      ) : items.length === 0 ? (
        <div className="py-10 px-3 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
          {t("monitor.watchlist.emptyList")}
        </div>
      ) : (
        items.map((it) => {
          const isSel = it.id === selectedId;
          const buyBadge = fmtDistBadge(t, "buy", it.buy_dist_pct, it.alert_side === "buy" || it.alert_side === "both");
          const sellBadge = fmtDistBadge(t, "sell", it.sell_dist_pct, it.alert_side === "sell" || it.alert_side === "both");
          return (
            <div
              key={it.id}
              onClick={() => onSelect(it.id)}
              onDoubleClick={() => onOpenThreshold(it, "buy")}
              onContextMenu={(ev) => onItemContextMenu(ev, it)}
              className={`relative flex items-center gap-2 px-2 py-1.5 border-b border-[var(--border)]/60 cursor-pointer select-none transition-colors ${
                isSel
                  ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)]"
                  : it.alert_triggered
                  ? "bg-[var(--accent-yellow)]/12 hover:bg-[var(--row-hover-bg)]"
                  : "hover:bg-[var(--row-hover-bg)]"
              }`}
            >
              <span
                aria-hidden="true"
                className={`absolute left-0 top-0 bottom-0 ${
                  isSel
                    ? "w-[3px] bg-[var(--primary)]"
                    : it.alert_triggered
                    ? "w-[3px] bg-[var(--accent-yellow)]"
                    : "w-0"
                }`}
              />
              <img
                src={it.icon_url || `/api/icons/${it.type_id}.png`}
                alt=""
                className="w-6 h-6 shrink-0 rounded-[2px] bg-[var(--bg-dark)] object-contain"
                onError={(e) => {
                  (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                }}
              />
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-1 min-w-0">
                  <span className="truncate font-medium" style={{ fontSize: "var(--fs-base)" }}>
                    {it.name}
                  </span>
                  {it.region && (
                    <span
                      className="shrink-0 px-1 rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-dark)]"
                      style={{ fontSize: "10px" }}
                    >
                      {it.region}
                    </span>
                  )}
                  {buyBadge && (
                    <span
                      className="shrink-0 px-1 rounded-[2px] border border-[var(--accent-green)]/70 text-[var(--accent-green)] bg-[var(--bg-surface-light)] font-semibold"
                      style={{ fontSize: "var(--fs-xs)" }}
                    >
                      {buyBadge}
                    </span>
                  )}
                  {sellBadge && (
                    <span
                      className="shrink-0 px-1 rounded-[2px] border border-[var(--accent-yellow)]/70 text-[var(--accent-yellow)] bg-[var(--bg-surface-light)] font-semibold"
                      style={{ fontSize: "var(--fs-xs)" }}
                    >
                      {sellBadge}
                    </span>
                  )}
                </div>
                <div
                  className="flex items-center justify-between gap-2 text-[var(--text-secondary)] tabular-nums"
                  style={{ fontSize: "var(--fs-sm)" }}
                >
                  <span className="truncate">
                    {t("monitor.watchlist.pricesBuySell", {
                      buy: fmtIsk(it.last_buy_price),
                      sell: fmtIsk(it.last_sell_price),
                    })}
                  </span>
                  <span className={`shrink-0 font-semibold ${pctClass(it.added_chg_pct)}`}>
                    {fmtPct(it.added_chg_pct)}
                  </span>
                </div>
              </div>
            </div>
          );
        })
      )}
    </div>

    <div
      className="shrink-0 px-2 py-1 border-t border-[var(--border)]/70 flex items-center justify-between text-[var(--text-secondary)]"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <span>{t("monitor.watchlist.totalItems", { count: items.length })}</span>
      <div className="flex items-center gap-1">
        {onCheckAlerts && (
          <RhineButton
            size="compact"
            disabled={checkingAlerts}
            onClick={onCheckAlerts}
            title={t("monitor.watchlist.alertBanner.checkNow")}
          >
            {checkingAlerts ? t("monitor.watchlist.alertBanner.checking") : t("monitor.watchlist.alerts.title")}
          </RhineButton>
        )}
        <RhineButton size="compact" onClick={onRefresh} title={t("monitor.watchlist.refreshList")}>
          {t("monitor.common.refresh")}
        </RhineButton>
        <RhineButton
          size="compact"
          variant="danger"
          disabled={!activeItem}
          onClick={onDeleteActive}
        >
          {t("monitor.watchlist.delete")}
        </RhineButton>
      </div>
    </div>
  </div>
  );
};
