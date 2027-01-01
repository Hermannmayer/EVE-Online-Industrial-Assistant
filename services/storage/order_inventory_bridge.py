"""挂单与默认商业机库守恒桥接器：维护成本快照、纯手工商业机库自动扣减/回库与成交利润事件。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from core.logger import log
from services.storage import hangar_service, inventory_manager


def _get_trade_hangar_info() -> tuple[int | None, str]:
    """返回 ``(default_finished_hangar_id, esi_mode)``，未配置返回 ``(None, 'manual')``。"""
    hid = hangar_service.get_default_finished_hangar_id()
    if not hid:
        return None, "manual"
    try:
        bindings = hangar_service.get_all_hangar_esi_bindings()
        mode = str((bindings.get(str(hid)) or {}).get("mode") or "manual").strip().lower()
    except Exception:
        log.debug("读取商业机库 ESI 绑定模式失败 hid=%s，按 manual 处理", hid, exc_info=True)
        mode = "manual"
    if mode not in ("manual", "personal", "corp"):
        mode = "manual"
    return int(hid), mode


def _lookup_unit_cost(hangar_id: int, type_id: int) -> float:
    """从指定机库查询 ``type_id`` 的当前加权单位成本，不存在或失败返回 ``0.0``。"""
    if hangar_id <= 0 or type_id <= 0:
        return 0.0
    try:
        items = inventory_manager.get_inventory_rows(hangar_id)
        for item in items:
            if int(item.get("type_id") or 0) == int(type_id):
                cost = float(item.get("cost_price") or 0.0)
                if cost > 0:
                    return cost
    except Exception:
        log.debug("查询商业机库单位成本失败 hid=%s type_id=%s", hangar_id, type_id, exc_info=True)
    return 0.0


def apply_manual_hangar_settlement(
    *,
    is_buy: bool,
    outcome: str,
    type_id: int,
    volume: int,
    price: float,
    unit_cost: float = 0.0,
    hangar_id: int | None = None,
    mode: str | None = None,
) -> bool:
    """纯手工商业机库单笔结算：卖单撤单退回、买单成交入库；ESI 绑定机库跳过手工改库。"""
    if volume <= 0 or type_id <= 0:
        return False
    eff_hid, eff_mode = (hangar_id, mode) if hangar_id is not None and mode is not None else _get_trade_hangar_info()
    if not eff_hid or eff_mode != "manual":
        return False
    try:
        if is_buy and outcome == "filled":
            inventory_manager.add_item(eff_hid, int(type_id), int(volume), cost_price=float(price))
            return True
        if (not is_buy) and outcome == "cancelled":
            refund_cost = float(unit_cost) if unit_cost > 0 else float(price)
            inventory_manager.add_item(eff_hid, int(type_id), int(volume), cost_price=refund_cost)
            return True
    except Exception:
        log.warning(
            "手工商业机库结算失败 hid=%s type_id=%s is_buy=%s outcome=%s",
            eff_hid,
            type_id,
            is_buy,
            outcome,
            exc_info=True,
        )
    return False


def _has_matching_wallet_tx(
    *,
    type_id: int,
    is_buy: bool,
    char_id: int,
    is_corp: bool = False,
    since_iso: str,
) -> bool | None:
    """交叉校验 `wallet_transactions_archive` 是否存在匹配成交；无对应归档记录时返回 None。"""
    if type_id <= 0:
        return None
    try:
        from core.container import get_container

        with get_container().db.connect("user") as conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='wallet_transactions_archive'"
            ).fetchone()
            if not has_table:
                return None
            if is_corp:
                scope_sql = "owner_type = 'corporation'"
                scope_params: tuple[Any, ...] = ()
            elif char_id > 0:
                scope_sql = "owner_type = 'character' AND owner_id = ?"
                scope_params = (int(char_id),)
            else:
                scope_sql = "1 = 1"
                scope_params = ()

            total_row = conn.execute(
                f"SELECT COUNT(*) FROM wallet_transactions_archive WHERE is_ignored = 0 AND {scope_sql}",
                scope_params,
            ).fetchone()
            if not total_row or int(total_row[0] or 0) <= 0:
                return None

            is_buy_int = 1 if is_buy else 0
            params: list[Any] = [int(type_id), is_buy_int, *scope_params]
            sql = (
                f"SELECT 1 FROM wallet_transactions_archive "
                f"WHERE type_id = ? AND is_buy = ? AND is_ignored = 0 AND {scope_sql}"
            )
            if since_iso:
                sql += " AND date_iso >= ?"
                params.append(str(since_iso))
            sql += " LIMIT 1"
            hit = conn.execute(sql, tuple(params)).fetchone()
            return hit is not None
    except Exception:
        log.debug("挂单消失交叉校验 wallet_transactions_archive 失败 type_id=%s", type_id, exc_info=True)
        return None


def reconcile_orders_with_trade_hangar(
    old_orders: Sequence[Mapping[str, Any]],
    new_orders: Sequence[Mapping[str, Any]],
    *,
    char_ids: set[int] | None = None,
    source: str = "esi",
) -> dict[str, Any]:
    """比对新旧挂单，延续/快照 ``unit_cost``，联动纯手工商业机库并产出 ``order_events``。

    Args:
        old_orders: 同步前 ``open_orders`` 快照。
        new_orders: 同步后待落库的挂单记录（会就地写入 ``unit_cost``）。
        char_ids: 本次同步覆盖的角色 ID 集合；传入时仅对比该集合内订单变动。
        source: 事件来源标记（``esi`` / ``marketlog``）。

    Returns:
        ``{events, need_sync_trade_hangar, trade_hangar_id, trade_hangar_mode, deducted_count}``。
    """
    trade_hid, trade_mode = _get_trade_hangar_info()
    old_by_id: dict[int, Mapping[str, Any]] = {}
    for row in old_orders:
        oid = int(row.get("order_id") or 0)
        if oid <= 0:
            continue
        if char_ids is not None and int(row.get("char_id") or 0) not in char_ids:
            continue
        old_by_id[oid] = row

    new_by_id: dict[int, dict[str, Any]] = {}
    deducted_count = 0
    cost_cache: dict[int, float] = {}

    for row in new_orders:
        if not isinstance(row, dict):
            continue
        oid = int(row.get("order_id") or 0)
        if oid <= 0:
            continue
        new_by_id[oid] = row
        is_buy = bool(int(row.get("is_buy") or 0))
        prev = old_by_id.get(oid)
        if prev is not None:
            prev_cost = float(prev.get("unit_cost") or 0.0)
            if prev_cost > 0 and float(row.get("unit_cost") or 0.0) <= 0:
                row["unit_cost"] = prev_cost
            continue

        if is_buy:
            continue

        tid = int(row.get("type_id") or 0)
        vol = int(row.get("volume_remain") or 0)
        if trade_hid and tid > 0 and float(row.get("unit_cost") or 0.0) <= 0:
            if tid not in cost_cache:
                cost_cache[tid] = _lookup_unit_cost(trade_hid, tid)
            row["unit_cost"] = cost_cache[tid]

        if trade_hid and trade_mode == "manual" and tid > 0 and vol > 0:
            try:
                inventory_manager.deduct_item(trade_hid, tid, vol)
                deducted_count += 1
            except Exception:
                log.warning(
                    "新挂卖单自动扣减纯手工商业机库失败 hid=%s type_id=%s vol=%s",
                    trade_hid,
                    tid,
                    vol,
                    exc_info=True,
                )

    events: list[dict[str, Any]] = []
    need_sync_trade = False

    for oid, old in old_by_id.items():
        old_remain = int(old.get("volume_remain") or 0)
        if old_remain <= 0:
            continue
        new = new_by_id.get(oid)
        is_buy = bool(int(old.get("is_buy") or 0))
        tid = int(old.get("type_id") or 0)
        cid = int(old.get("char_id") or 0)
        if new is None:
            delta_vol = old_remain
            outcome = "filled"
            if source == "esi":
                matched = _has_matching_wallet_tx(
                    type_id=tid,
                    is_buy=is_buy,
                    char_id=cid,
                    is_corp=bool(int(old.get("is_corp") or 0)),
                    since_iso=str(old.get("issued") or ""),
                )
                if matched is False:
                    outcome = "cancelled"
        else:
            new_remain = int(new.get("volume_remain") or 0)
            delta_vol = old_remain - new_remain
            if delta_vol <= 0:
                continue
            outcome = "filled"

        price = float(old.get("price") or 0.0)
        unit_cost = float(old.get("unit_cost") or 0.0)

        realized_profit = 0.0
        if not is_buy and outcome == "filled":
            realized_profit = round((price - unit_cost) * delta_vol, 2) if unit_cost > 0 else 0.0
            delta_isk = round(price * delta_vol, 2)
        else:
            delta_isk = 0.0

        if trade_hid and trade_mode == "manual":
            apply_manual_hangar_settlement(
                is_buy=is_buy,
                outcome=outcome,
                type_id=tid,
                volume=delta_vol,
                price=price,
                unit_cost=unit_cost,
                hangar_id=trade_hid,
                mode=trade_mode,
            )
        elif trade_hid and trade_mode in ("personal", "corp"):
            need_sync_trade = True

        events.append(
            {
                "order_id": oid,
                "outcome": outcome,
                "is_buy": 1 if is_buy else 0,
                "price": price,
                "volume": delta_vol,
                "delta": delta_isk,
                "type_id": tid,
                "char_id": cid,
                "unit_cost": unit_cost,
                "source": source,
                "realized_profit": realized_profit,
            }
        )

    return {
        "events": events,
        "need_sync_trade_hangar": need_sync_trade,
        "trade_hangar_id": trade_hid,
        "trade_hangar_mode": trade_mode,
        "deducted_count": deducted_count,
    }
