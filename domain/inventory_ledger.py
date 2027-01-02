"""商业机库追加式幂等账本领域模型、移动加权平均成本与乱序免疫状态机（零 IO 纯函数）。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum


class LedgerEventType(StrEnum):
    """商业机库账本事件类型。"""

    STOCK_IN = "stock_in"
    STOCK_OUT = "stock_out"
    STOCK_ADJUST = "stock_adjust"
    TRANSFER_OUT = "transfer_out"
    TRANSFER_IN = "transfer_in"
    ORDER_FREEZE = "order_freeze"
    ORDER_PARTIAL_FILL = "order_partial_fill"
    ORDER_REPRICE = "order_reprice"
    ORDER_CANCEL_RELEASE = "order_cancel_release"
    ORDER_FILLED = "order_filled"
    CLEARANCE_SALE = "clearance_sale"


TERMINAL_ORDER_EVENTS: frozenset[LedgerEventType] = frozenset(
    {
        LedgerEventType.ORDER_FILLED,
        LedgerEventType.ORDER_CANCEL_RELEASE,
    }
)


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """单条不可变账本事件（以 ``idempotency_key`` 唯一去重）。"""

    idempotency_key: str
    hangar_id: int
    type_id: int
    event_type: LedgerEventType
    qty_delta: int = 0
    frozen_delta: int = 0
    unit_cost: float = 0.0
    sale_price: float = 0.0
    realized_profit: float = 0.0
    order_id: int | None = None
    char_id: int = 0
    source: str = "esi"
    note: str = ""
    occurred_at: str = ""


@dataclass(frozen=True, slots=True)
class InventoryPosition:
    """单个 ``(hangar_id, type_id)`` 维度重放后的守恒持仓快照。"""

    available_qty: int = 0
    frozen_qty: int = 0
    avg_unit_cost: float = 0.0
    realized_profit_total: float = 0.0
    filled_qty_total: int = 0


def make_idempotency_key(*parts: object) -> str:
    """基于规范化 JSON 参数生成稳定 SHA-256 幂等键。"""
    payload = json.dumps(parts, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_weighted_avg_cost(old_qty: int, old_cost: float, add_qty: int, add_cost: float) -> float:
    """计算入库后的移动加权平均单位成本（无增量或总量归零时保留/归零）。"""
    safe_old_qty = max(0, int(old_qty))
    safe_add_qty = max(0, int(add_qty))
    if safe_add_qty == 0:
        return round(max(0.0, float(old_cost)), 4)
    total_qty = safe_old_qty + safe_add_qty
    if total_qty <= 0:
        return 0.0
    old_val = safe_old_qty * max(0.0, float(old_cost))
    add_val = safe_add_qty * max(0.0, float(add_cost))
    return round((old_val + add_val) / total_qty, 4)


def apply_ledger_event(pos: InventoryPosition, entry: LedgerEntry) -> InventoryPosition:
    """将单条幂等账本事件折算到持仓快照上（纯函数，无副作用）。"""
    et = entry.event_type
    avail = pos.available_qty
    frozen = pos.frozen_qty
    avg_cost = pos.avg_unit_cost
    realized = pos.realized_profit_total
    filled = pos.filled_qty_total

    if et in (LedgerEventType.STOCK_IN, LedgerEventType.TRANSFER_IN):
        add_qty = max(0, int(entry.qty_delta))
        avg_cost = compute_weighted_avg_cost(avail + frozen, avg_cost, add_qty, entry.unit_cost)
        avail += add_qty
    elif et in (LedgerEventType.STOCK_OUT, LedgerEventType.TRANSFER_OUT):
        out_qty = max(0, -int(entry.qty_delta))
        avail = max(0, avail - out_qty)
    elif et == LedgerEventType.STOCK_ADJUST:
        delta = int(entry.qty_delta)
        if delta > 0:
            avg_cost = compute_weighted_avg_cost(avail + frozen, avg_cost, delta, entry.unit_cost)
            avail += delta
        elif delta < 0:
            avail = max(0, avail + delta)
        elif entry.unit_cost > 0 or entry.note in ("update_cost_price", "cost_adjust"):
            avg_cost = round(max(0.0, float(entry.unit_cost)), 4)
    elif et == LedgerEventType.ORDER_FREEZE:
        avail += int(entry.qty_delta)
        frozen += int(entry.frozen_delta)
    elif et in (LedgerEventType.ORDER_PARTIAL_FILL, LedgerEventType.ORDER_FILLED):
        sold_qty = max(0, -int(entry.frozen_delta))
        frozen = max(0, frozen + int(entry.frozen_delta))
        filled += sold_qty
        realized += float(entry.realized_profit)
    elif et == LedgerEventType.ORDER_CANCEL_RELEASE:
        avail += int(entry.qty_delta)
        frozen += int(entry.frozen_delta)
    elif et == LedgerEventType.CLEARANCE_SALE:
        sold_qty = max(0, -int(entry.qty_delta))
        avail += int(entry.qty_delta)
        filled += sold_qty
        realized += float(entry.realized_profit)

    return InventoryPosition(
        available_qty=avail,
        frozen_qty=frozen,
        avg_unit_cost=avg_cost,
        realized_profit_total=round(realized, 2),
        filled_qty_total=filled,
    )


def replay_ledger(entries: Iterable[LedgerEntry]) -> dict[tuple[int, int], InventoryPosition]:
    """按幂等键去重并免疫乱序终态事件地重放账本，返回 ``{(hangar_id, type_id): InventoryPosition}``。

    若同一 ``order_id`` 已进入终态（``ORDER_FILLED`` / ``ORDER_CANCEL_RELEASE``），
    后续迟到的非终态事件或重复终态事件会被自动跳过，杜绝回滚与二次扣减。
    """
    seen_keys: set[str] = set()
    terminal_orders: set[int] = set()
    positions: dict[tuple[int, int], InventoryPosition] = {}

    for entry in entries:
        if entry.idempotency_key in seen_keys:
            continue
        oid = entry.order_id
        if oid is not None and oid in terminal_orders:
            continue
        seen_keys.add(entry.idempotency_key)
        key = (int(entry.hangar_id), int(entry.type_id))
        positions[key] = apply_ledger_event(positions.get(key, InventoryPosition()), entry)
        if oid is not None and entry.event_type in TERMINAL_ORDER_EVENTS:
            terminal_orders.add(oid)

    return positions


def plan_order_transition_events(
    prev_order: Mapping[str, object] | None,
    next_order: Mapping[str, object],
    *,
    hangar_id: int,
    unit_cost: float,
    terminal_order_ids: set[int] | frozenset[int] = frozenset(),
    source: str = "esi",
    occurred_at: str = "",
) -> list[LedgerEntry]:
    """根据挂单前后状态快照计算幂等账本条目（冻结、部分成交、改价、完全成交、撤单回库）。

    保证守恒公式：``initial_stock == available_qty + frozen_qty + filled_qty_total``。
    """
    order_id = int(str(next_order.get("order_id") or (prev_order or {}).get("order_id") or 0))
    if order_id <= 0 or order_id in terminal_order_ids:
        return []
    type_id = int(str(next_order.get("type_id") or (prev_order or {}).get("type_id") or 0))
    char_id = int(str(next_order.get("char_id") or (prev_order or {}).get("char_id") or 0))
    status = str(next_order.get("status") or "active").lower()
    next_remain = max(0, int(str(next_order.get("volume_remain") or 0)))
    next_price = float(str(next_order.get("price") or 0.0))
    cost = max(0.0, float(unit_cost))

    events: list[LedgerEntry] = []
    if prev_order is None:
        if status == "active" and next_remain > 0:
            events.append(
                LedgerEntry(
                    idempotency_key=make_idempotency_key("order_freeze", order_id, next_remain),
                    hangar_id=hangar_id,
                    type_id=type_id,
                    event_type=LedgerEventType.ORDER_FREEZE,
                    qty_delta=-next_remain,
                    frozen_delta=next_remain,
                    unit_cost=cost,
                    sale_price=next_price,
                    order_id=order_id,
                    char_id=char_id,
                    source=source,
                    occurred_at=occurred_at,
                )
            )
        return events

    prev_remain = max(0, int(str(prev_order.get("volume_remain") or 0)))
    prev_price = float(str(prev_order.get("price") or 0.0))

    if abs(next_price - prev_price) > 1e-6 and status == "active":
        events.append(
            LedgerEntry(
                idempotency_key=make_idempotency_key(
                    "order_reprice", order_id, round(prev_price, 4), round(next_price, 4)
                ),
                hangar_id=hangar_id,
                type_id=type_id,
                event_type=LedgerEventType.ORDER_REPRICE,
                unit_cost=cost,
                sale_price=next_price,
                order_id=order_id,
                char_id=char_id,
                source=source,
                note=f"{prev_price}->{next_price}",
                occurred_at=occurred_at,
            )
        )

    if status == "cancelled" and prev_remain > 0:
        events.append(
            LedgerEntry(
                idempotency_key=make_idempotency_key("order_cancel", order_id, prev_remain),
                hangar_id=hangar_id,
                type_id=type_id,
                event_type=LedgerEventType.ORDER_CANCEL_RELEASE,
                qty_delta=prev_remain,
                frozen_delta=-prev_remain,
                unit_cost=cost,
                sale_price=next_price,
                order_id=order_id,
                char_id=char_id,
                source=source,
                occurred_at=occurred_at,
            )
        )
        return events

    filled_delta = prev_remain - next_remain
    if filled_delta > 0:
        is_final = status == "filled" or next_remain == 0
        et = LedgerEventType.ORDER_FILLED if is_final else LedgerEventType.ORDER_PARTIAL_FILL
        fill_price = next_price if next_price > 0 else prev_price
        profit = round(filled_delta * (fill_price - cost), 2)
        events.append(
            LedgerEntry(
                idempotency_key=make_idempotency_key(et.value, order_id, prev_remain, next_remain),
                hangar_id=hangar_id,
                type_id=type_id,
                event_type=et,
                qty_delta=0,
                frozen_delta=-filled_delta,
                unit_cost=cost,
                sale_price=fill_price,
                realized_profit=profit,
                order_id=order_id,
                char_id=char_id,
                source=source,
                occurred_at=occurred_at,
            )
        )
    elif status == "filled" and prev_remain > 0:
        fill_price = next_price if next_price > 0 else prev_price
        profit = round(prev_remain * (fill_price - cost), 2)
        events.append(
            LedgerEntry(
                idempotency_key=make_idempotency_key("order_filled", order_id, prev_remain, 0),
                hangar_id=hangar_id,
                type_id=type_id,
                event_type=LedgerEventType.ORDER_FILLED,
                qty_delta=0,
                frozen_delta=-prev_remain,
                unit_cost=cost,
                sale_price=fill_price,
                realized_profit=profit,
                order_id=order_id,
                char_id=char_id,
                source=source,
                occurred_at=occurred_at,
            )
        )

    return events


__all__ = [
    "TERMINAL_ORDER_EVENTS",
    "InventoryPosition",
    "LedgerEntry",
    "LedgerEventType",
    "Sequence",
    "apply_ledger_event",
    "compute_weighted_avg_cost",
    "make_idempotency_key",
    "plan_order_transition_events",
    "replay_ledger",
]
