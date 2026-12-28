"""单品 K 线、盘口参考价、分时快照与工业锚点。"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db
from services.market.market_chain_core.analytics import _build_candles
from services.market.market_chain_core.constants import JITA_RID, PLEX_REGION_ID, PLEX_TYPE_ID
from services.market.market_chain_core.data_access import (
    _latest_history_date,
    _resolve_names_ref,
    _table_exists,
    _table_exists_in,
)


def get_item_kline(
    type_id: int,
    region_id: int = JITA_RID,
    days: int = 90,
    _db=None,
) -> dict[str, Any]:
    """查询单个物品的股票级 K 线、当前盘口参考价与日内分时快照。"""
    tid = int(type_id)
    conn_mgr = _db or get_db()
    candles: list[dict[str, Any]] = []
    dates: list[str] = []
    buy_price: float | None = None
    sell_price: float | None = None
    item_name = str(tid)
    intraday: list[dict[str, Any]] = []

    with conn_mgr.connect("mkt", "ref") as conn:
        if _table_exists_in(conn, "ref", "item"):
            names = _resolve_names_ref(conn_mgr, [tid])
            item_name = names.get(tid, str(tid))

        if _table_exists(conn, "price_history"):
            query_rid = region_id
            anchor = _latest_history_date(conn, query_rid)
            rows: list[tuple[Any, ...]] = []
            if anchor is not None:
                start_s = (anchor - timedelta(days=max(1, int(days)) - 1)).isoformat()
                end_s = anchor.isoformat()
                rows = conn.execute(
                    """SELECT date, average, highest, lowest, volume, order_count
                       FROM price_history
                       WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                       ORDER BY date ASC""",
                    (query_rid, tid, start_s, end_s),
                ).fetchall()
            if not rows and tid == PLEX_TYPE_ID and query_rid != PLEX_REGION_ID:
                query_rid = PLEX_REGION_ID
                anchor = _latest_history_date(conn, query_rid)
                if anchor is not None:
                    start_s = (anchor - timedelta(days=max(1, int(days)) - 1)).isoformat()
                    end_s = anchor.isoformat()
                    rows = conn.execute(
                        """SELECT date, average, highest, lowest, volume, order_count
                           FROM price_history
                           WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                           ORDER BY date ASC""",
                        (query_rid, tid, start_s, end_s),
                    ).fetchall()
            candles = _build_candles(rows)
            dates = [c["date"] for c in candles]

        if _table_exists(conn, "market_prices"):
            mp = conn.execute(
                "SELECT buy_price, sell_price FROM market_prices WHERE region_id = ? AND type_id = ?",
                (region_id, tid),
            ).fetchone()
            if (not mp or (not mp[0] and not mp[1])) and tid == PLEX_TYPE_ID and region_id != PLEX_REGION_ID:
                mp = conn.execute(
                    "SELECT buy_price, sell_price FROM market_prices WHERE region_id = ? AND type_id = ?",
                    (PLEX_REGION_ID, tid),
                ).fetchone()
            if mp:
                buy_price = float(mp[0]) if mp[0] is not None and float(mp[0]) > 0 else None
                sell_price = float(mp[1]) if mp[1] is not None and float(mp[1]) > 0 else None

    try:
        with conn_mgr.connect("user") as uconn:
            if _table_exists(uconn, "price_snapshots"):
                srows = uconn.execute(
                    """SELECT fetched_at, sell_price, buy_price
                       FROM price_snapshots
                       WHERE type_id = ? AND region_id = ?
                       ORDER BY fetched_at DESC LIMIT 96""",
                    (tid, region_id),
                ).fetchall()
                srows.reverse()
                intraday = [
                    {
                        "time": str(r[0]),
                        "sell": float(r[1]) if r[1] is not None else None,
                        "buy": float(r[2]) if r[2] is not None else None,
                    }
                    for r in srows
                ]
    except Exception:
        log.debug("读取分时快照失败 (type_id=%s, region_id=%s)", tid, region_id, exc_info=True)
        intraday = []

    return {
        "type_id": tid,
        "name": item_name,
        "dates": dates,
        "candles": candles,
        "intraday": intraday,
        "buy_price": buy_price,
        "sell_price": sell_price,
    }


def get_item_industrial_anchors(
    type_id: int,
    region_id: int = JITA_RID,
    hangar_id: int | None = None,
    *,
    _db=None,
) -> list[dict[str, Any]]:
    """返回指定物品的 K 线工业成本与持仓参考线（`FLineChart` 兼容 `refLines` 列表）。

    每项格式：`{"value": float, "label": str, "color": str, "kind": str}`，最多包含 4 类锚点：
    1. 「持仓均价」 (`kind="holding"`): 来自 `inventory_items` 加权平均成本
    2. 「BOM 造价」 (`kind="bom"`): 来自 `bom_cost_engine.get_item_bom_cost`
    3. 「进料预警」 (`kind="buy_alert"`): 来自 `watchlist_items.price_threshold_buy`
    4. 「止盈预警」 (`kind="sell_alert"`): 来自 `watchlist_items.price_threshold_sell`
    """
    from services.infra.ui_text import text as t

    tid = int(type_id)
    rid = int(region_id)
    if tid <= 0:
        return []

    anchors: list[dict[str, Any]] = []
    conn_mgr = _db or get_db()

    # 1) 持仓均价 & 3) 进料/止盈预警（均在 user 库）
    try:
        with conn_mgr.connect("user") as uconn:
            if _table_exists(uconn, "inventory_items"):
                if hangar_id is not None:
                    row = uconn.execute(
                        """SELECT SUM(quantity * COALESCE(cost_price, 0)) / NULLIF(SUM(quantity), 0)
                           FROM inventory_items
                           WHERE type_id = ? AND hangar_id = ? AND quantity > 0""",
                        (tid, int(hangar_id)),
                    ).fetchone()
                else:
                    row = uconn.execute(
                        """SELECT SUM(quantity * COALESCE(cost_price, 0)) / NULLIF(SUM(quantity), 0)
                           FROM inventory_items
                           WHERE type_id = ? AND quantity > 0""",
                        (tid,),
                    ).fetchone()
                if row and row[0] and float(row[0]) > 0:
                    anchors.append(
                        {
                            "value": round(float(row[0]), 2),
                            "label": t("持仓均价", "Average holding cost"),
                            "color": "#8be9fd",
                            "kind": "holding",
                        }
                    )

            if _table_exists(uconn, "watchlist_items"):
                wrow = uconn.execute(
                    """SELECT price_threshold_buy, price_threshold_sell
                       FROM watchlist_items
                       WHERE type_id = ? AND region_id = ?
                       ORDER BY id DESC LIMIT 1""",
                    (tid, rid),
                ).fetchone()
                if wrow:
                    buy_th = float(wrow[0] or 0.0)
                    sell_th = float(wrow[1] or 0.0)
                    if buy_th > 0:
                        anchors.append(
                            {
                                "value": round(buy_th, 2),
                                "label": t("进料预警", "Buy alert"),
                                "color": "#50fa7b",
                                "kind": "buy_alert",
                            }
                        )
                    if sell_th > 0:
                        anchors.append(
                            {
                                "value": round(sell_th, 2),
                                "label": t("止盈预警", "Sell alert"),
                                "color": "#ff5555",
                                "kind": "sell_alert",
                            }
                        )
    except Exception:
        log.debug("读取工业锚点告警阈值失败 (type_id=%s, region_id=%s)", tid, rid, exc_info=True)

    # 2) BOM 造价
    try:
        from services.industry.bom_cost_engine import get_item_bom_cost

        bom = get_item_bom_cost(tid, region_id=rid, _db=conn_mgr)
        if bom and float(bom.get("total_unit_cost") or 0.0) > 0:
            anchors.append(
                {
                    "value": round(float(bom["total_unit_cost"]), 2),
                    "label": t("BOM 造价", "BOM cost"),
                    "color": "#ffb86c",
                    "kind": "bom",
                }
            )
    except Exception:
        log.debug("计算工业锚点 BOM 造价失败 (type_id=%s, region_id=%s)", tid, rid, exc_info=True)

    return anchors
