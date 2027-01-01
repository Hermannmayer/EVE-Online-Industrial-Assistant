"""关注列表（Watchlist）增删改查、告警轮询与单品详情路由。"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.logger import log
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_WATCHLIST_CHANGED, get_event_bus

from .._i18n_text import text
from ._watchlist_helpers import (
    _enrich_watchlist_row,
    _find_watchlist_row,
    _resolve_added_price,
    _watchlist_table_name,
)
from .schemas import (
    _BOM_MAX_DEPTH,
    _BOM_MAX_SERIES,
    _DEFAULT_REGION_ID,
    _DETAIL_OFFSETS,
    _HUB_LIST,
    _REGION_ID_BY_NAME,
    _REGION_NAME_BY_ID,
    _SERIES_COLORS,
    _bom_nodes_flatten,
    _build_candles_with_ma,
    _calc_tax_rates,
    _latest_prices_map,
    _nearest_price,
    _parse_pos_float_opt,
    _read_item_history,
    _read_price_snapshots,
    _resolve_region_id,
    _resolve_type_names,
)

router = APIRouter()


@router.get("/watchlist")
def list_watchlist(
    region: str | None = Query(default=None),
    region_id: int | None = Query(default=None),
    sort: str = Query(default="updated"),
) -> dict[str, Any]:
    """查询关注物品列表，支持 5 枢纽筛选、added_price 涨跌幅、距预警线距离与 icon_url。"""
    table = _watchlist_table_name()
    if not table:
        return {"items": [], "hubs": _HUB_LIST, "total": 0}
    db = get_db()
    rows = [dict(r) for r in db.query_all("user", f"SELECT * FROM {table} ORDER BY id DESC")]
    filter_rid: int | None = None
    if region_id and int(region_id) > 0:
        filter_rid = int(region_id)
    elif region and region.strip():
        key = region.strip().lower()
        if key not in ("all", "全部"):
            filter_rid = _REGION_ID_BY_NAME.get(key) or _resolve_region_id(region, None)

    if filter_rid is not None:
        rows = [
            r
            for r in rows
            if int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or _DEFAULT_REGION_ID) == filter_rid
        ]

    type_ids = [int(r["type_id"]) for r in rows if r.get("type_id")]
    names = _resolve_type_names(type_ids)
    tids_by_region: dict[int, list[int]] = {}
    for r in rows:
        tid = int(r.get("type_id") or 0)
        if tid <= 0:
            continue
        rid = int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or _DEFAULT_REGION_ID)
        tids_by_region.setdefault(rid, []).append(tid)
    prices_by_region = {rid: _latest_prices_map(tids, rid) for rid, tids in tids_by_region.items()}
    enriched = [_enrich_watchlist_row(r, names, prices_by_region, _DEFAULT_REGION_ID) for r in rows]

    sort_key = (sort or "updated").strip().lower()
    if sort_key == "name":
        enriched.sort(key=lambda x: str(x.get("name") or ""))
    elif sort_key == "chg_desc":
        enriched.sort(key=lambda x: (x["added_chg_pct"] is None, -(x["added_chg_pct"] or 0.0)))
    elif sort_key == "chg_asc":
        enriched.sort(key=lambda x: (x["added_chg_pct"] is None, x["added_chg_pct"] or 0.0))
    elif sort_key == "alert":
        enriched.sort(key=lambda x: (not x["alert_triggered"], int(x.get("id") or 0)))

    return {"items": enriched, "hubs": _HUB_LIST, "total": len(enriched)}


@router.get("/watchlist/alerts")
def watchlist_alerts(
    cooldown_minutes: float = Query(default=0.0, ge=0.0, le=1440.0),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
) -> dict[str, Any]:
    """60 秒关注列表告警轮询接口：复用 `watchlist_manager.check_price_changes` 返回触发条目与摘要。"""
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)
    alerts: list[dict[str, Any]] = []
    try:
        from services.market import watchlist_manager

        raw_alerts = watchlist_manager.check_price_changes(
            cooldown_minutes=float(cooldown_minutes),
            sales_tax_rate=sales_tax_pct / 100.0,
            broker_fee_rate=broker_fee_pct / 100.0,
        )
        alerts = [a for a in (raw_alerts or []) if isinstance(a, dict)]
    except Exception:
        log.warning("执行关注列表告警检测失败", exc_info=True)
        return {"count": 0, "threshold_count": 0, "alerts": [], "summary": ""}

    threshold_alerts = [a for a in alerts if str(a.get("alert_type") or "") != "price_change"]
    summary = " · ".join(str(a.get("message") or a.get("name") or "") for a in (threshold_alerts or alerts)[:3])
    return {
        "count": len(alerts),
        "threshold_count": len(threshold_alerts),
        "alerts": alerts,
        "summary": summary,
    }


@router.get("/watchlist/{item_id}/detail")
def watchlist_item_detail(
    item_id: int,
    days: int = Query(default=90, ge=7, le=365),
    include_materials: bool = Query(default=True),
) -> dict[str, Any]:
    """关注物品详情：5 周期价格对比(1d/7d/14d/30d/90d)、参考线、笔记、2 级 BOM 归一化曲线 + 6 列 BOM 成本表。"""
    table = _watchlist_table_name()
    if not table:
        raise HTTPException(status_code=404, detail=text("关注列表表不存在", "Watchlist table does not exist"))
    db = get_db()
    cur = _find_watchlist_row(db, table, item_id)
    if cur is None:
        raise HTTPException(
            status_code=404,
            detail=text(f"关注列表中未找到 id/type_id={item_id}", f"Watchlist entry not found: id/type_id={item_id}"),
        )

    tid = int(cur.get("type_id") or 0)
    rid = int(cur.get("region_id") or _resolve_region_id(cur.get("region"), None) or _DEFAULT_REGION_ID)
    names = _resolve_type_names([tid])
    prices = _latest_prices_map([tid], rid)
    item_info = _enrich_watchlist_row(cur, names, {rid: prices}, _DEFAULT_REGION_ID)

    hist_rows, source = _read_item_history(tid, rid, max(int(days), 95))
    pairs = [(str(r.get("date") or "")[:10], float(r.get("average") or 0.0)) for r in hist_rows if r.get("average")]
    anchor = datetime.now(UTC).date()
    if pairs:
        try:
            anchor = date.fromisoformat(pairs[-1][0])
        except ValueError:
            pass
    cur_sell = item_info.get("last_sell_price") or (pairs[-1][1] if pairs else None)
    cur_buy = item_info.get("last_buy_price")
    added_price = item_info.get("added_price")

    def _cmp_row(label: str, caliber: str, ref_price: float | None, period: str) -> dict[str, Any]:
        cur_sell_f = _parse_pos_float_opt(cur_sell)
        delta = (
            round(cur_sell_f - ref_price, 2)
            if (cur_sell_f is not None and ref_price is not None and ref_price > 0)
            else None
        )
        pct = (
            round((cur_sell_f - ref_price) / ref_price * 100.0, 2)
            if (cur_sell_f is not None and delta is not None and ref_price is not None and ref_price > 0)
            else None
        )
        return {
            "period": period,
            "label": label,
            "caliber": caliber,
            "price": round(ref_price, 2) if ref_price is not None else None,
            "delta": delta,
            "pct": pct,
        }

    comparisons = [
        _cmp_row(text("当前", "Current"), text("挂单卖价", "Listed sell price"), cur_sell, "current"),
        _cmp_row(text("加入时", "When added"), text("加入锚点", "Added anchor"), added_price, "added"),
    ]
    for offset in _DETAIL_OFFSETS:
        comparisons.append(
            _cmp_row(
                text(f"{offset}天前", f"{offset} days ago"),
                text("成交均价", "Average trade price"),
                _nearest_price(pairs, offset, anchor),
                f"{offset}d",
            )
        )

    ref_lines: list[dict[str, Any]] = []
    if item_info.get("price_threshold_buy"):
        ref_lines.append(
            {
                "value": item_info["price_threshold_buy"],
                "label": text("进料预警", "Buy alert"),
                "color": "#50fa7b",
                "kind": "buy_alert",
            }
        )
    if item_info.get("price_threshold_sell"):
        ref_lines.append(
            {
                "value": item_info["price_threshold_sell"],
                "label": text("止盈预警", "Sell alert"),
                "color": "#ff5555",
                "kind": "sell_alert",
            }
        )
    if added_price:
        ref_lines.append(
            {
                "value": added_price,
                "label": text("加入锚点", "Added anchor"),
                "color": "#8be9fd",
                "kind": "added",
            }
        )

    candles = _build_candles_with_ma(hist_rows[-int(days) :])
    bom_rows: list[dict[str, Any]] = []
    bom_series: list[dict[str, Any]] = []
    bom_hint = ""
    if include_materials and tid > 0:
        try:
            from services.industry.bom_expander import expand_bom

            hub_name = _REGION_NAME_BY_ID.get(rid, "Jita")
            expanded = expand_bom(
                type_id=tid,
                quantity=1,
                bp_me=0,
                price_hub=hub_name,
                price_type="sell",
                max_depth=_BOM_MAX_DEPTH,
            )
            nodes = _bom_nodes_flatten(expanded.get("tree") if isinstance(expanded, dict) else None, _BOM_MAX_DEPTH)
            node_tids = [int(n["type_id"]) for n in nodes]
            snaps = _read_price_snapshots(node_tids, rid, days=max(int(days), 35))
            latest_map = _latest_prices_map(node_tids, rid)

            picked: list[dict[str, Any]] = []
            for n in nodes:
                ntid = int(n["type_id"])
                pts = snaps.get(ntid) or []
                latest_p = _parse_pos_float_opt(latest_map.get(ntid, {}).get("sell_price")) or (
                    pts[-1][1] if pts else n.get("unit_price")
                )
                ago_30 = _nearest_price(pts, 30, anchor) if pts else None
                chg_30 = (
                    round((latest_p - ago_30) / ago_30 * 100.0, 2) if (latest_p and ago_30 and ago_30 > 0) else None
                )
                row_data = {
                    "type_id": ntid,
                    "name": n["name"],
                    "level": int(n["level"]),
                    "indent": int(n["indent"]),
                    "qty": n["qty"],
                    "price": round(latest_p, 2) if latest_p is not None else None,
                    "price_30d_ago": round(ago_30, 2) if ago_30 is not None else None,
                    "chg_30d_pct": chg_30,
                    "caliber": text("挂单卖价", "Listed sell price"),
                }
                if int(n["level"]) > 0:
                    bom_rows.append(row_data)
                if pts:
                    picked.append({"node": n, "pts": pts, "price": latest_p or 0.0})

            picked.sort(key=lambda it: (int(it["node"]["level"]) != 0, -float(it["price"]) * float(it["node"]["qty"])))
            for idx, it in enumerate(picked[:_BOM_MAX_SERIES]):
                pts = it["pts"][-int(days) :]
                base_val = pts[0][1] if pts and pts[0][1] > 0 else 1.0
                bom_series.append(
                    {
                        "type_id": int(it["node"]["type_id"]),
                        "label": str(it["node"]["name"]),
                        "color": _SERIES_COLORS[idx % len(_SERIES_COLORS)],
                        "points": [
                            {"date": d, "raw_price": round(v, 4), "value": round(v / base_val * 100.0, 2)}
                            for d, v in pts
                        ],
                    }
                )
            bom_hint = text(
                (
                    f"已展开 {len(bom_rows)} 个 2 级 BOM 节点，叠加 {len(bom_series)} 条归一化曲线（基期=100）。"
                    if bom_rows
                    else "该物品暂无可展开的蓝图制造链。"
                ),
                (
                    f"Expanded {len(bom_rows)} level-2 BOM nodes with {len(bom_series)} normalized curves (base=100)."
                    if bom_rows
                    else "No expandable blueprint manufacturing chain for this item yet."
                ),
            )
        except Exception:
            log.debug("展开关注物品 2 级 BOM 失败 type_id=%s", tid, exc_info=True)
            bom_hint = text(
                "展开制造材料失败，请稍后重试。", "Failed to expand manufacturing materials, please try again later."
            )

    return {
        "item": item_info,
        "note": item_info["note"],
        "notes": item_info["notes"],
        "source": source,
        "latest_buy_price": cur_buy,
        "latest_sell_price": cur_sell,
        "comparisons": comparisons,
        "ref_lines": ref_lines,
        "candles": candles,
        "bom_rows": bom_rows,
        "bom_series": bom_series,
        "bom_hint": bom_hint,
    }


@router.post("/watchlist")
def add_watchlist_item(payload: dict[str, Any]) -> dict[str, Any]:
    """向关注列表添加或更新物品（新增时记录 added_price 锚点）。"""
    db = get_db()
    raw_tid = payload.get("type_id")
    if isinstance(raw_tid, bool):
        raise HTTPException(status_code=400, detail=text("type_id 必须为正整数", "type_id must be a positive integer"))
    try:
        tid = int(raw_tid or 0)
    except (TypeError, ValueError, OverflowError) as exc:
        raise HTTPException(
            status_code=400, detail=text("type_id 必须为正整数", "type_id must be a positive integer")
        ) from exc
    if tid <= 0:
        raise HTTPException(status_code=400, detail=text("type_id 必须为正整数", "type_id must be a positive integer"))
    rid = _resolve_region_id(payload.get("region"), payload.get("region_id"))
    note = str(payload.get("note") if "note" in payload else (payload.get("notes") or ""))
    buy_th = _parse_pos_float_opt(payload.get("price_threshold_buy", payload.get("buy_threshold")))
    sell_th = _parse_pos_float_opt(payload.get("price_threshold_sell", payload.get("sell_threshold")))
    vol_ratio = _parse_pos_float_opt(payload.get("volume_ratio_threshold"))
    min_spread = _parse_pos_float_opt(payload.get("min_net_spread_pct"))
    added_price: float | None = None
    row_id: int | None = None
    table = _watchlist_table_name() or "watchlist_items"
    if table == "watchlist_items":
        existing = db.query_one(
            "user",
            "SELECT id, added_price FROM watchlist_items WHERE type_id = ? AND region_id = ?",
            (tid, rid),
        )
        if existing:
            row_id = int(existing["id"])
            added_price = existing["added_price"]
            ex_row = db.query_one("user", "SELECT * FROM watchlist_items WHERE id = ? LIMIT 1", (row_id,))
            ex = dict(ex_row) if ex_row else {}
            next_note = (
                note
                if (("note" in payload or "notes" in payload) and note.strip() != "")
                else str(ex.get("note") or "")
            )
            next_buy = (
                buy_th
                if ("price_threshold_buy" in payload or "buy_threshold" in payload)
                else ex.get("price_threshold_buy")
            )
            next_sell = (
                sell_th
                if ("price_threshold_sell" in payload or "sell_threshold" in payload)
                else ex.get("price_threshold_sell")
            )
            next_vol = vol_ratio if "volume_ratio_threshold" in payload else ex.get("volume_ratio_threshold")
            next_spread = min_spread if "min_net_spread_pct" in payload else ex.get("min_net_spread_pct")
            next_mode = (
                str(payload.get("buy_trigger_mode") or "sell").strip().lower()
                if "buy_trigger_mode" in payload
                else str(ex.get("buy_trigger_mode") or "sell")
            )
            if next_mode not in ("sell", "buy"):
                next_mode = "sell"
            db.execute_write(
                "user",
                "UPDATE watchlist_items SET note = ?, price_threshold_buy = ?, price_threshold_sell = ?, "
                "volume_ratio_threshold = ?, min_net_spread_pct = ?, buy_trigger_mode = ?, "
                "updated_at = datetime('now') WHERE id = ?",
                (next_note, next_buy, next_sell, next_vol, next_spread, next_mode, row_id),
            )
        else:
            added_price = _resolve_added_price(tid, rid)
            init_mode = str(payload.get("buy_trigger_mode") or "sell").strip().lower()
            if init_mode not in ("sell", "buy"):
                init_mode = "sell"
            db.execute_write(
                "user",
                "INSERT INTO watchlist_items (type_id, region_id, note, price_threshold_buy, price_threshold_sell, "
                "volume_ratio_threshold, min_net_spread_pct, buy_trigger_mode, added_price) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tid, rid, note, buy_th, sell_th, vol_ratio, min_spread, init_mode, added_price),
            )
            created = db.query_one(
                "user",
                "SELECT id FROM watchlist_items WHERE type_id = ? AND region_id = ? ORDER BY id DESC LIMIT 1",
                (tid, rid),
            )
            row_id = int(created["id"]) if created else None
    else:
        region_name = str(payload.get("region") or _REGION_NAME_BY_ID.get(rid, "Jita"))
        db.execute_write(
            "user",
            "INSERT OR IGNORE INTO watchlist (type_id, region, note) VALUES (?, ?, ?)",
            (tid, region_name, note),
        )
    get_event_bus().publish(
        EVENT_WATCHLIST_CHANGED,
        {"action": "add", "id": row_id, "type_id": tid, "region_id": rid},
    )
    return {"ok": True, "id": row_id, "type_id": tid, "region_id": rid, "added_price": added_price}


@router.patch("/watchlist/{item_id}")
def update_watchlist_item(item_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """更新关注物品的买卖价阈值与备注（优先按主键 id 精确操作，兼容按 type_id 兜底）。"""
    table = _watchlist_table_name()
    if not table:
        raise HTTPException(status_code=404, detail=text("关注列表表不存在", "Watchlist table does not exist"))
    db = get_db()
    cur = _find_watchlist_row(db, table, item_id)
    if cur is None:
        raise HTTPException(
            status_code=404,
            detail=text(f"关注列表中未找到 id/type_id={item_id}", f"Watchlist entry not found: id/type_id={item_id}"),
        )
    row_id = int(cur["id"])
    has_note = "note" in payload or "notes" in payload
    raw_note = payload.get("note") if "note" in payload else payload.get("notes")
    note = str(raw_note or "") if has_note else str(cur.get("note") or "")
    if table == "watchlist_items":
        buy_th = (
            _parse_pos_float_opt(payload.get("price_threshold_buy", payload.get("buy_threshold")))
            if ("price_threshold_buy" in payload or "buy_threshold" in payload)
            else cur.get("price_threshold_buy")
        )
        sell_th = (
            _parse_pos_float_opt(payload.get("price_threshold_sell", payload.get("sell_threshold")))
            if ("price_threshold_sell" in payload or "sell_threshold" in payload)
            else cur.get("price_threshold_sell")
        )
        vol_ratio = (
            _parse_pos_float_opt(payload.get("volume_ratio_threshold"))
            if "volume_ratio_threshold" in payload
            else cur.get("volume_ratio_threshold")
        )
        min_spread = (
            _parse_pos_float_opt(payload.get("min_net_spread_pct"))
            if "min_net_spread_pct" in payload
            else cur.get("min_net_spread_pct")
        )
        buy_trigger_mode = (
            str(payload.get("buy_trigger_mode") or "sell").strip().lower()
            if "buy_trigger_mode" in payload
            else str(cur.get("buy_trigger_mode") or "sell")
        )
        if buy_trigger_mode not in ("sell", "buy"):
            buy_trigger_mode = "sell"
        db.execute_write(
            "user",
            "UPDATE watchlist_items SET note = ?, price_threshold_buy = ?, price_threshold_sell = ?, "
            "volume_ratio_threshold = ?, min_net_spread_pct = ?, buy_trigger_mode = ?, updated_at = datetime('now') WHERE id = ?",
            (note, buy_th, sell_th, vol_ratio, min_spread, buy_trigger_mode, row_id),
        )
        updated = db.query_one("user", "SELECT * FROM watchlist_items WHERE id = ? LIMIT 1", (row_id,))
        get_event_bus().publish(
            EVENT_WATCHLIST_CHANGED,
            {"action": "update", "id": row_id, "type_id": int(cur.get("type_id") or 0)},
        )
        item_dict = dict(updated) if updated else {}
        if item_dict:
            item_dict["notes"] = str(item_dict.get("note") or "")
        return {"ok": True, "item": item_dict}

    db.execute_write("user", "UPDATE watchlist SET note = ? WHERE id = ?", (note, row_id))
    get_event_bus().publish(
        EVENT_WATCHLIST_CHANGED,
        {"action": "update", "id": row_id, "type_id": int(cur.get("type_id") or 0)},
    )
    return {"ok": True, "id": row_id, "type_id": int(cur.get("type_id") or 0), "note": note, "notes": note}


@router.delete("/watchlist/{item_id}")
def delete_watchlist_item(item_id: int) -> dict[str, Any]:
    """从关注列表移除物品（优先按主键 id 精确删除，兼容按 type_id 兜底）。"""
    table = _watchlist_table_name()
    deleted_id: int | None = None
    deleted_tid: int | None = None
    if table:
        db = get_db()
        cur = _find_watchlist_row(db, table, item_id)
        if cur is not None:
            deleted_id = int(cur["id"])
            deleted_tid = int(cur.get("type_id") or 0)
            db.execute_write("user", f"DELETE FROM {table} WHERE id = ?", (deleted_id,))
            get_event_bus().publish(
                EVENT_WATCHLIST_CHANGED,
                {"action": "delete", "id": deleted_id, "type_id": deleted_tid},
            )
    return {"ok": True, "id": deleted_id, "type_id": deleted_tid if deleted_tid is not None else int(item_id)}
