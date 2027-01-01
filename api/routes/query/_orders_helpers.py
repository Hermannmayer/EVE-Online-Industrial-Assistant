"""物品查询域仪表盘共享的挂单读取、行情排名与订单差异辅助函数。"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from core.logger import log
from services.industry import plan_service
from services.infra import name_resolver, query_dashboard_service, user_settings
from services.infra.database_manager import get_db
from services.infra.name_resolver import resolve_stations_by_ids

from .._i18n_text import text
from ._common import _icon_url, _table_exists

_MARKET_PRICE_MAX_AGE_DAYS = 3

_MARKET_TIME_DISPLAY = "%m-%d %H:%M"


def _load_char_name_map() -> dict[int, str]:
    """从 ``user.db`` 的 ``esi_tokens`` 与 ``characters`` 读取 ``character_id -> 名称``。"""
    db = get_db()
    out: dict[int, str] = {}
    if _table_exists("user", "characters"):
        try:
            for c in db.query_all("user", "SELECT char_id, name FROM characters"):
                if c["char_id"] is not None:
                    out[int(c["char_id"])] = str(c["name"] or "")
        except Exception:
            log.debug("读取 characters 角色名失败", exc_info=True)
    if _table_exists("user", "esi_tokens"):
        try:
            for row in db.query_all("user", "SELECT character_id, character_name FROM esi_tokens"):
                if row["character_id"] is not None and row["character_name"]:
                    out[int(row["character_id"])] = str(row["character_name"])
        except Exception:
            log.debug("读取 esi_tokens 角色名失败", exc_info=True)
    return out


def _format_market_time(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text[:16]
    if moment.hour or moment.minute:
        return moment.strftime(_MARKET_TIME_DISPLAY)
    return moment.strftime("%m-%d")


def _is_fresh_market_time(raw: str, *, now: datetime | None = None) -> bool:
    try:
        moment = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    else:
        moment = moment.astimezone(UTC)
    ref = now
    if ref is None:
        ref = datetime.now(UTC)
    elif ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    else:
        ref = ref.astimezone(UTC)
    return ref - moment <= timedelta(days=_MARKET_PRICE_MAX_AGE_DAYS)


def _evaluate_order_position(price: float, is_buy: bool, raw_quote: Mapping[str, Any] | None) -> dict[str, Any]:
    """比较挂单价与全市场最优价，返回四态排名 ``first`` / ``tied_first`` / ``not_first`` / ``unknown``。"""
    if not raw_quote:
        return {
            "position_status": "unknown",
            "position_text": text("无法判定", "Unknown"),
            "position_detail": text("无本地行情", "No local market data"),
            "position_token": "TEXT_SECONDARY",
            "market_best_price": None,
            "market_time": "",
            "is_not_first": False,
        }
    try:
        best_price = float(raw_quote.get("buy" if is_buy else "sell") or 0.0)
    except (TypeError, ValueError):
        best_price = 0.0
    time_text = str(raw_quote.get("time") or "")
    if best_price <= 0:
        reason = str(raw_quote.get("reason") or text("无本地行情", "No local market data"))
        if reason == "无本地行情":
            reason = text("无本地行情", "No local market data")
        return {
            "position_status": "unknown",
            "position_text": text("无法判定", "Unknown"),
            "position_detail": reason,
            "position_token": "TEXT_SECONDARY",
            "market_best_price": None,
            "market_time": _format_market_time(time_text),
            "is_not_first": False,
        }
    if not _is_fresh_market_time(time_text):
        return {
            "position_status": "unknown",
            "position_text": text("无法判定", "Unknown"),
            "position_detail": text("行情过期", "Quote is stale"),
            "position_token": "TEXT_SECONDARY",
            "market_best_price": best_price,
            "market_time": _format_market_time(time_text),
            "is_not_first": False,
        }
    when = _format_market_time(time_text)
    detail = text(
        f"最优 {best_price:,.2f}" + (f"，行情 {when}" if when else ""),
        f"Best {best_price:,.2f}" + (f", quoted {when}" if when else ""),
    )
    if abs(price - best_price) < 1e-6:
        return {
            "position_status": "tied_first",
            "position_text": text("并列最优", "Tied for best"),
            "position_detail": detail,
            "position_token": "TEXT_PRIMARY",
            "market_best_price": best_price,
            "market_time": when,
            "is_not_first": False,
        }
    better = price > best_price if is_buy else price < best_price
    if better:
        return {
            "position_status": "first",
            "position_text": text("首位", "Best"),
            "position_detail": detail,
            "position_token": "TEXT_PRIMARY",
            "market_best_price": best_price,
            "market_time": when,
            "is_not_first": False,
        }
    return {
        "position_status": "not_first",
        "position_text": text("不在首位", "Not best"),
        "position_detail": detail,
        "position_token": "ACCENT_RED",
        "market_best_price": best_price,
        "market_time": when,
        "is_not_first": True,
    }


def _classify_order_changes(
    before: Mapping[int, Mapping[str, Any]],
    after: Mapping[int, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """对比导入前后同归属组挂单，产出 ``gone`` 与 ``partial`` 变动清单（不扣税费）。"""
    changes: list[dict[str, Any]] = []
    for order_id, old in before.items():
        new = after.get(order_id)
        old_remain = int(old.get("volume_remain") or 0)
        price = float(old.get("price") or 0.0)
        is_buy = bool(old.get("is_buy"))
        if new is None:
            if old_remain <= 0:
                continue
            changes.append(_make_change_row(order_id, old, "gone", old_remain, price, is_buy, None))
            continue
        new_remain = int(new.get("volume_remain") or 0)
        sold = old_remain - new_remain
        if sold > 0:
            changes.append(_make_change_row(order_id, old, "partial", sold, price, is_buy, new_remain))
    return changes


def _make_change_row(
    order_id: int,
    record: Mapping[str, Any],
    kind: str,
    volume: int,
    price: float,
    is_buy: bool,
    new_remain: int | None,
) -> dict[str, Any]:
    name = str(record.get("type_name") or "") or f"#{int(record.get('type_id') or 0)}"
    return {
        "order_id": int(order_id),
        "type_id": int(record.get("type_id") or 0),
        "name": name,
        "is_buy": 1 if is_buy else 0,
        "price": price,
        "volume": int(volume),
        "delta": round(0.0 if is_buy else int(volume) * price, 2),
        "kind": kind,
        "kind_text": (
            text("本次导出里没有了", "No longer in this export")
            if kind == "gone"
            else text("数量变少", "Quantity decreased")
        ),
        "new_remain": new_remain,
        "default_outcome": "filled",
    }


def _parse_amount_text(text: Any) -> float | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    cleaned = raw.replace(",", "").replace("_", "").replace(" ", "").replace("isk", "").replace("ISK", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _fill_station_names_inplace(records: list[dict[str, Any]]) -> None:
    missing = {int(r["location_id"]) for r in records if not r.get("location_name") and r.get("location_id")}
    if not missing:
        return
    try:
        resolved = resolve_stations_by_ids(missing)
    except Exception:
        log.warning("空间站名补全失败 count=%s", len(missing), exc_info=True)
        return
    for record in records:
        if record.get("location_name") or not record.get("location_id"):
            continue
        found = resolved.get(int(record["location_id"]))
        if found and found[0]:
            record["location_name"] = str(found[0])


def _load_plans_safe() -> list[dict[str, Any]]:
    try:
        return list(plan_service.load_plans_for_wizard() or [])
    except Exception:
        log.debug("load_plans_for_wizard 失败，退回直读 production_plans", exc_info=True)
        if not _table_exists("user", "production_plans"):
            return []
        return [
            dict(r) for r in get_db().query_all("user", "SELECT * FROM production_plans ORDER BY id DESC LIMIT 300")
        ]


def _load_open_orders_enriched(
    corp_wallet: bool | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """读取挂单并补全名称、角色与市场排名状态；卖单升序、买单降序。"""
    db = get_db()
    records = query_dashboard_service.load_open_orders()
    if records is None:
        records = []
    if not records and not _table_exists("user", "open_orders") and _table_exists("user", "player_orders"):
        raw = db.query_all("user", "SELECT * FROM player_orders ORDER BY is_buy_order DESC, price DESC LIMIT 300")
        records = [
            query_dashboard_service.normalize_order(
                {
                    **dict(r),
                    "is_buy": r["is_buy_order"],
                }
            )
            for r in raw
        ]

    if corp_wallet is False:
        records = [r for r in records if not int(r.get("is_corp") or 0)]

    if records:
        query_dashboard_service.fill_type_names(records)
        if name_resolver.current_item_language() == "en-US":
            with get_db().connect("ref") as ref_conn:
                name_resolver.localize_stored_item_names(ref_conn, records, id_key="type_id", name_key="type_name")
        _fill_station_names_inplace(records)

    char_map = _load_char_name_map()
    local_quotes = query_dashboard_service.load_market_quotes(records) if records else {}

    from core.constants import TRADE_HUB_IDS

    hub_by_rid = {int(v): k for k, v in TRADE_HUB_IDS.items()}
    enriched: list[dict[str, Any]] = []
    for r in records:
        order_id = int(r.get("order_id") or 0)
        type_id = int(r.get("type_id") or 0)
        char_id = int(r.get("char_id") or 0)
        is_buy = bool(r.get("is_buy"))
        price = float(r.get("price") or 0.0)
        pos = _evaluate_order_position(price, is_buy, local_quotes.get(order_id))
        name = str(r.get("type_name") or "") or (f"#{type_id}" if type_id else "—")
        location_name = str(r.get("location_name") or "") or (
            f"#{int(r['location_id'])}" if r.get("location_id") else "—"
        )
        char_name = (char_map.get(char_id) or f"#{char_id}") if char_id else "—"
        rid_raw = r.get("region_id")
        try:
            rid_int = int(rid_raw) if rid_raw is not None and int(rid_raw) > 0 else 0
        except (TypeError, ValueError):
            rid_int = 0
        region_name = hub_by_rid.get(rid_int) or (f"#{rid_int}" if rid_int > 0 else location_name)
        enriched.append(
            {
                **r,
                "name": name,
                "location_name": location_name,
                "region_id": rid_int,
                "region_name": region_name,
                "char_name": char_name,
                "icon_url": _icon_url(type_id),
                **pos,
            }
        )

    buy_orders = sorted(
        (o for o in enriched if o.get("is_buy")), key=lambda o: float(o.get("price") or 0.0), reverse=True
    )
    sell_orders = sorted((o for o in enriched if not o.get("is_buy")), key=lambda o: float(o.get("price") or 0.0))

    total_value = round(sum(float(o.get("price") or 0.0) * int(o.get("volume_remain") or 0) for o in enriched), 2)
    imported_times = [str(o.get("imported_at") or "") for o in enriched if o.get("imported_at")]
    last_import_at = max(imported_times) if imported_times else ""
    synced_at = user_settings.get_esi_orders_synced_at()

    summary = {
        "total_count": len(enriched),
        "buy_count": len(buy_orders),
        "sell_count": len(sell_orders),
        "total_value": total_value,
        "last_import_at": last_import_at,
        "esi_orders_synced_at": synced_at,
        "text": (
            text(
                "暂无挂单记录，可导入 Marketlogs 导出文件或同步 ESI 挂单",
                "No orders recorded yet — import a Marketlogs export or sync ESI orders",
            )
            if not enriched
            else text(
                f"{len(enriched)} 笔挂单 · 卖单 {len(sell_orders)} · 买单 {len(buy_orders)} · 挂单总额 {total_value:,.2f} ISK"
                + (f" · 本次导入 {last_import_at}" if last_import_at else ""),
                f"{len(enriched)} orders · {len(sell_orders)} sell · {len(buy_orders)} buy · "
                f"total order value {total_value:,.2f} ISK"
                + (f" · last import {last_import_at}" if last_import_at else ""),
            )
        ),
    }
    return buy_orders, sell_orders, summary
