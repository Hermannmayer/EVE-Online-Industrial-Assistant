/** 挂单列表 Inline 展开的实时市场订单簿子面板（Top 5 买卖盘 + 我的排位高亮 + 一键复制改单价）。 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { fmtExact, fmtInt } from "../format";
import type { LiveOrdersResp, OpenOrderRow } from "../types";

export interface InlineOrderbookDrawerProps {
  order: OpenOrderRow;
  onClose: () => void;
  onOpenDetail?: (typeId: number, name?: string) => void;
}

function calcOneTickPrice(price: number, isBuy: boolean): number {
  if (!Number.isFinite(price) || price <= 0) return 0;
  const digits = Math.floor(Math.log10(price)) + 1;
  const step = Math.pow(10, Math.max(-2, digits - 4));
  const next = isBuy ? price + step : price - step;
  return next > 0 ? Number(next.toFixed(2)) : Number(price.toFixed(2));
}

export const InlineOrderbookDrawer: React.FC<InlineOrderbookDrawerProps> = ({
  order,
  onClose,
  onOpenDetail,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [data, setData] = useState<LiveOrdersResp | null>(null);
  const [loading, setLoading] = useState(false);
  const reqIdRef = useRef(0);

  const regionParam =
    order.region_id && order.region_id > 0
      ? String(order.region_id)
      : order.region_name || "Jita";
  const regionLabel = order.region_name || order.location_name || "Jita";

  const loadBook = useCallback(
    async (force = false) => {
      const reqId = ++reqIdRef.current;
      setLoading(true);
      try {
        const res = await apiGet<LiveOrdersResp>(
          `/api/query/item/${order.type_id}/orders?region=${encodeURIComponent(regionParam)}&force=${
            force ? "true" : "false"
          }`
        );
        if (reqId !== reqIdRef.current) return;
        setData(res);
      } catch (err) {
        if (reqId !== reqIdRef.current) return;
        setData({
          ok: false,
          type_id: order.type_id,
          region: regionLabel,
          source: "error",
          cached: false,
          status: String(err),
          error: String(err),
          fetched_at: "",
          best_buy: 0,
          best_sell: 0,
          buy_orders: [],
          sell_orders: [],
        });
      } finally {
        if (reqId === reqIdRef.current) setLoading(false);
      }
    },
    [order.type_id, regionParam, regionLabel]
  );

  useEffect(() => {
    void loadBook(false);
    return () => {
      reqIdRef.current += 1;
    };
  }, [loadBook]);

  const topSells = (data?.sell_orders ?? []).slice(0, 5);
  const topBuys = (data?.buy_orders ?? []).slice(0, 5);
  const bestRefPrice = order.is_buy ? data?.best_buy ?? 0 : data?.best_sell ?? 0;
  const undercutPrice = calcOneTickPrice(bestRefPrice, order.is_buy);

  const handleCopyTick = async () => {
    if (undercutPrice <= 0) return;
    await copyToClipboard(String(undercutPrice));
    pushToast(
      t("query.inlineBook.copiedTitle"),
      t("query.inlineBook.copiedBody", { price: fmtExact(undercutPrice) }),
      "success"
    );
  };

  return (
    <div
      data-testid="inline-orderbook-drawer"
      className="shrink-0 rounded-[2px] border border-[var(--primary)]/50 bg-[var(--bg-dark)] p-2 space-y-1.5 text-[11px]"
    >
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-1.5 min-w-0">
          <RhineBadge tone={order.is_buy ? "green" : "red"}>
            {order.is_buy ? t("query.inlineBook.myBuy") : t("query.inlineBook.mySell")}
          </RhineBadge>
          <span className="font-semibold truncate text-[var(--text-bright)]">{order.name}</span>
          <span className="text-[10px] text-[var(--text-secondary)] truncate">
            {regionLabel} · {fmtExact(order.price)}
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {undercutPrice > 0 && (
            <RhineButton size="compact" variant="primary" onClick={() => void handleCopyTick()}>
              {t("query.inlineBook.copyTick", { price: fmtExact(undercutPrice) })}
            </RhineButton>
          )}
          <RhineButton size="compact" disabled={loading} onClick={() => void loadBook(true)}>
            {t("query.inlineBook.refresh")}
          </RhineButton>
          {onOpenDetail && (
            <RhineButton size="compact" variant="ghost" onClick={() => onOpenDetail(order.type_id, order.name)}>
              {t("query.inlineBook.openDetail")}
            </RhineButton>
          )}
          <RhineButton size="compact" variant="ghost" onClick={onClose}>
            {t("query.inlineBook.close")}
          </RhineButton>
        </div>
      </div>

      {loading && !data ? (
        <div className="py-2 text-center text-[var(--text-secondary)]">
          {t("query.inlineBook.loading")}
        </div>
      ) : data && !data.ok ? (
        <div className="py-2 text-center text-[var(--accent-yellow)]">
          {data.status || t("query.inlineBook.offline")}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
          <div className="space-y-0.5">
            <div className="text-[10px] font-semibold text-[var(--accent-red)]">
              {t("query.inlineBook.topSells")}
            </div>
            {topSells.length === 0 ? (
              <div className="text-[10px] text-[var(--text-secondary)]">—</div>
            ) : (
              topSells.map((r) => {
                const isMine =
                  r.order_id === order.order_id ||
                  (!order.is_buy && Math.abs(r.price - order.price) < 0.01);
                return (
                  <div
                    key={r.order_id}
                    className={`flex items-center justify-between gap-2 px-1.5 py-0.5 rounded-[2px] tabular-nums ${
                      isMine
                        ? "bg-[var(--primary)]/20 border border-[var(--primary)]/60 font-semibold"
                        : "bg-[var(--bg-surface)]/50"
                    }`}
                  >
                    <span className="text-[var(--accent-red)]">
                      {fmtExact(r.price)}
                      {isMine ? ` (${t("query.inlineBook.mine")})` : ""}
                    </span>
                    <span className="text-[var(--text-secondary)]">{fmtInt(r.volume_remain)}</span>
                  </div>
                );
              })
            )}
          </div>
          <div className="space-y-0.5">
            <div className="text-[10px] font-semibold text-[var(--accent-green)]">
              {t("query.inlineBook.topBuys")}
            </div>
            {topBuys.length === 0 ? (
              <div className="text-[10px] text-[var(--text-secondary)]">—</div>
            ) : (
              topBuys.map((r) => {
                const isMine =
                  r.order_id === order.order_id ||
                  (order.is_buy && Math.abs(r.price - order.price) < 0.01);
                return (
                  <div
                    key={r.order_id}
                    className={`flex items-center justify-between gap-2 px-1.5 py-0.5 rounded-[2px] tabular-nums ${
                      isMine
                        ? "bg-[var(--primary)]/20 border border-[var(--primary)]/60 font-semibold"
                        : "bg-[var(--bg-surface)]/50"
                    }`}
                  >
                    <span className="text-[var(--accent-green)]">
                      {fmtExact(r.price)}
                      {isMine ? ` (${t("query.inlineBook.mine")})` : ""}
                    </span>
                    <span className="text-[var(--text-secondary)]">{fmtInt(r.volume_remain)}</span>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
};
