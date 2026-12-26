/** 详情页左上区域，展示五个默认贸易中心的卖单与买单价格。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineCard } from "../../../components/ui/RhineControls";
import { fmtExact, fmtInt, tokenToCssColor } from "../format";
import type { ItemDetailResp } from "../types";

export interface HubPricePanelProps {
  detail: ItemDetailResp | null;
}

export const HubPricePanel: React.FC<HubPricePanelProps> = ({ detail }) => {
  const { t } = useTranslation();

  return (
    <RhineCard title={t("query.hub.title")} className="h-full mr-1 mb-1" rhineFrame>
      <div className="flex flex-col h-full text-[12px]">
        <div className="grid grid-cols-[68px_1fr_1fr] px-2 h-6 items-center border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] shrink-0">
          <span>{t("query.hub.hub")}</span>
          <span className="text-right">{t("query.hub.sell")}</span>
          <span className="text-right">{t("query.hub.buy")}</span>
        </div>
        <div className="flex-1 min-h-0 overflow-auto divide-y divide-[var(--border)]/30">
          {(detail?.hub_prices ?? []).map((row) => {
            const rowTitle = row.fetch_time
              ? t("query.hub.tooltipWithUpdated", {
                  hub: row.hub,
                  empire: row.empire,
                  sellVolume: fmtInt(row.sell_volume),
                  buyVolume: fmtInt(row.buy_volume),
                  time: row.fetch_time,
                })
              : t("query.hub.tooltip", {
                  hub: row.hub,
                  empire: row.empire,
                  sellVolume: fmtInt(row.sell_volume),
                  buyVolume: fmtInt(row.buy_volume),
                });
            return (
            <div
              key={row.hub}
              title={rowTitle}
              className="grid grid-cols-[68px_1fr_1fr] px-2 h-11 items-center gap-1"
            >
              <div className="flex items-center gap-1.5 min-w-0">
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{ background: tokenToCssColor(row.empire_token) }}
                />
                <span
                  className={`truncate ${
                    row.best_sell
                      ? "text-[var(--accent-green)] font-bold"
                      : row.best_buy
                      ? "font-bold text-[var(--text-bright)]"
                      : "text-[var(--text-primary)]"
                  }`}
                  title={rowTitle}
                >
                  {row.hub}
                </span>
              </div>

              <div className="relative h-7 flex items-center justify-end pr-1.5 overflow-hidden">
                {row.sell_pos > 0 && (
                  <div
                    className="absolute right-0 h-3.5 rounded-[2px] bg-[var(--accent-red)]/30"
                    style={{ width: `${Math.max(2, row.sell_pos * 100)}%` }}
                  />
                )}
                <span
                  className={`relative tabular-nums ${
                    row.best_sell
                      ? "text-[var(--accent-green)] font-bold"
                      : "text-[var(--text-primary)]"
                  }`}
                >
                  {row.sell_price > 0 ? fmtExact(row.sell_price) : "—"}
                </span>
              </div>

              <div className="relative h-7 flex items-center justify-end pr-1.5 overflow-hidden">
                {row.buy_pos > 0 && (
                  <div
                    className="absolute right-0 h-3.5 rounded-[2px] bg-[var(--accent-green)]/30"
                    style={{ width: `${Math.max(2, row.buy_pos * 100)}%` }}
                  />
                )}
                <span
                  className={`relative tabular-nums ${
                    row.best_buy
                      ? "text-[var(--accent-red)] font-bold"
                      : "text-[var(--text-primary)]"
                  }`}
                >
                  {row.buy_price > 0 ? fmtExact(row.buy_price) : "—"}
                </span>
              </div>
            </div>
            );
          })}
        </div>
      </div>
    </RhineCard>
  );
};
