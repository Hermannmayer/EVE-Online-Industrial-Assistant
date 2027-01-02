/**
 * 蹲站做市右侧实时订单簿抽屉（买/卖前 8 档 + 近 1h 竞争高亮 + 四位有效数字推荐价一键复制）。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { copyToClipboard } from "../../../lib/desktop";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { useShellStore } from "../../../stores/useShellStore";
import type { StationOrderbookResponse, StationTradingRow } from "../types";

export interface OrderbookDrawerProps {
  regionId: number;
  hubName: string;
  row: StationTradingRow | null;
  onClose: () => void;
}

export const OrderbookDrawer: React.FC<OrderbookDrawerProps> = ({ regionId, hubName, row, onClose }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [data, setData] = useState<StationOrderbookResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!row) {
      setData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    void fetchCached(
      ["commerce", "station-orderbook", regionId, row.type_id],
      () =>
        apiGet<StationOrderbookResponse>(
          `/api/commerce/station-trading/orderbook/${regionId}/${row.type_id}`
        ),
      STALE_TIME.MARKET
    )
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch(() => {
        if (!cancelled) setData(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [regionId, row]);

  if (!row) return null;

  const copyVal = (label: string, val: string) => {
    void copyToClipboard(val);
    pushToast(t("trade.station.orderbook.copiedTitle"), `${label}: ${val}`, "success");
  };

  const addToList = async (listType: "station_buy" | "station_sell") => {
    const targetPrice =
      listType === "station_buy" ? data?.rec_buy_price || row.rec_buy_price : data?.rec_sell_price || row.rec_sell_price;
    try {
      await apiSend("POST", "/api/commerce/trade/cart/items", {
        type_id: row.type_id,
        name: row.zh_name || row.name,
        en_name: row.en_name,
        src_region: hubName,
        dst_region: hubName,
        from_mode: listType === "station_buy" ? "buy" : "sell",
        to_mode: listType === "station_buy" ? "sell" : "buy",
        buy_price: row.rec_buy_price,
        sell_price: row.rec_sell_price,
        spread: row.unit_net_profit,
        net_profit: row.unit_net_profit,
        volume: row.volume,
        qty: row.suggested_qty,
        list_type: listType,
        target_price: targetPrice,
        cost_basis: row.rec_buy_price,
        breakeven_price: row.rec_sell_price,
        jumps: 0,
      });
      pushToast(
        t("trade.station.orderbook.addedTitle"),
        `${row.name} (${listType === "station_buy" ? t("trade.station.orderbook.scopeBuy") : t("trade.station.orderbook.scopeSell")})`,
        "success"
      );
    } catch (err) {
      pushToast(t("trade.station.orderbook.addFailedTitle"), String(err), "error");
    }
  };

  const compBadge =
    data?.competition_tag === "fierce"
      ? { tone: "red" as const, text: t("trade.station.orderbook.compIntense", { count: data.competition_1h }) }
      : data?.competition_tag === "active"
      ? { tone: "yellow" as const, text: t("trade.station.orderbook.compActive", { count: data.competition_1h }) }
      : { tone: "green" as const, text: t("trade.station.orderbook.compMild", { count: data?.competition_1h ?? 0 }) };

  return (
    <div className="w-[340px] max-w-full shrink-0 h-full flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden">
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border)]">
        <div className="flex items-center gap-2 min-w-0">
          <ItemIcon typeId={row.type_id} url={row.icon_url} size={24} />
          <div className="min-w-0">
            <div className="text-[12px] font-semibold truncate">{row.name}</div>
            <div className="text-[10px] text-[var(--text-secondary)] truncate">{row.en_name}</div>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer shrink-0"
        >
          {t("trade.station.orderbook.close")}
        </button>
      </div>

      <div className="p-2.5 border-b border-[var(--border)]/60 flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <RhineBadge tone={compBadge.tone}>{compBadge.text}</RhineBadge>
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            {t("trade.station.orderbook.breakevenRelists", { count: row.breakeven_relists })}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => copyVal(t("trade.station.orderbook.recBuyCopyLabel"), String(data?.rec_buy_price || row.rec_buy_price))}
            className="text-left p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:border-[var(--accent-green)] cursor-pointer"
          >
            <div className="text-[10px] text-[var(--text-secondary)]">{t("trade.station.orderbook.recBuyHint")}</div>
            <div className="text-[13px] font-semibold text-[var(--accent-green)] tabular-nums">
              {fmtNum(data?.rec_buy_price || row.rec_buy_price, 2)}
            </div>
          </button>
          <button
            type="button"
            onClick={() => copyVal(t("trade.station.orderbook.recSellCopyLabel"), String(data?.rec_sell_price || row.rec_sell_price))}
            className="text-left p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:border-[var(--accent-orange)] cursor-pointer"
          >
            <div className="text-[10px] text-[var(--text-secondary)]">{t("trade.station.orderbook.recSellHint")}</div>
            <div className="text-[13px] font-semibold text-[var(--accent-orange)] tabular-nums">
              {fmtNum(data?.rec_sell_price || row.rec_sell_price, 2)}
            </div>
          </button>
        </div>

        <div className="flex gap-1.5">
          <RhineButton size="compact" variant="primary" className="flex-1" onClick={() => void addToList("station_buy")}>
            {t("trade.station.orderbook.addBuyCart")}
          </RhineButton>
          <RhineButton size="compact" className="flex-1" onClick={() => void addToList("station_sell")}>
            {t("trade.station.orderbook.addSellCart")}
          </RhineButton>
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-auto p-2.5 space-y-3 text-[11px]">
        {loading ? (
          <div className="text-center py-6 text-[var(--text-secondary)]">{t("trade.station.orderbook.loading")}</div>
        ) : !data ? (
          <div className="text-center py-6 text-[var(--text-secondary)]">{t("trade.station.orderbook.empty")}</div>
        ) : (
          <>
            <div>
              <div className="font-semibold text-[var(--accent-orange)] mb-1">
                {t("trade.station.orderbook.sellTop8", { count: data.sell_order_count })}
              </div>
              <table className="w-full border-collapse tabular-nums">
                <thead className="text-[10px] text-[var(--text-secondary)]">
                  <tr>
                    <th className="text-right py-0.5">{t("trade.station.orderbook.colPrice")}</th>
                    <th className="text-right py-0.5">{t("trade.station.orderbook.colQty")}</th>
                    <th className="text-center py-0.5">{t("trade.station.orderbook.colLocation")}</th>
                    <th className="text-right py-0.5">{t("trade.station.orderbook.colIssued")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.sells.map((o) => (
                    <tr
                      key={o.order_id}
                      className={`border-t border-[var(--border)]/30 ${
                        o.updated_minutes_ago !== null && o.updated_minutes_ago <= 60
                          ? "bg-[var(--accent-orange)]/10"
                          : ""
                      }`}
                    >
                      <td className="text-right py-0.5">{fmtNum(o.price, 2)}</td>
                      <td className="text-right py-0.5">{fmtNum(o.volume_remain, 0)}</td>
                      <td className="text-center py-0.5">
                        {o.is_structure ? (
                          <span className="text-[var(--accent-yellow)]">{t("trade.station.orderbook.citadelTag")}</span>
                        ) : (
                          <span className="text-[var(--text-secondary)]">NPC</span>
                        )}
                      </td>
                      <td className="text-right py-0.5 text-[var(--text-secondary)]">
                        {o.updated_minutes_ago !== null ? `${o.updated_minutes_ago}m` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div>
              <div className="font-semibold text-[var(--accent-green)] mb-1">
                {t("trade.station.orderbook.buyTop8", { count: data.buy_order_count })}
              </div>
              <table className="w-full border-collapse tabular-nums">
                <thead className="text-[10px] text-[var(--text-secondary)]">
                  <tr>
                    <th className="text-right py-0.5">{t("trade.station.orderbook.colPrice")}</th>
                    <th className="text-right py-0.5">{t("trade.station.orderbook.colQty")}</th>
                    <th className="text-center py-0.5">{t("trade.station.orderbook.colLocationRange")}</th>
                    <th className="text-right py-0.5">{t("trade.station.orderbook.colIssued")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.buys.map((o) => (
                    <tr
                      key={o.order_id}
                      className={`border-t border-[var(--border)]/30 ${
                        o.updated_minutes_ago !== null && o.updated_minutes_ago <= 60
                          ? "bg-[var(--accent-green)]/10"
                          : ""
                      }`}
                    >
                      <td className="text-right py-0.5">{fmtNum(o.price, 2)}</td>
                      <td className="text-right py-0.5">{fmtNum(o.volume_remain, 0)}</td>
                      <td className="text-center py-0.5">
                        {o.is_structure ? (
                          <span className="text-[var(--accent-yellow)]">{t("trade.station.orderbook.citadelTag")}</span>
                        ) : (
                          <span className="text-[var(--text-secondary)]">NPC</span>
                        )}
                        <span className="opacity-60">/{o.range}</span>
                      </td>
                      <td className="text-right py-0.5 text-[var(--text-secondary)]">
                        {o.updated_minutes_ago !== null ? `${o.updated_minutes_ago}m` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
