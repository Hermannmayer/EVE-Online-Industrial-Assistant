"""贸易购物车纯 Python 业务服务（零 Qt 依赖）。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from core.logger import log
from core.paths import trade_cart_file
from services.infra.json_store import read_json, write_json
from services.infra.name_resolver import pick_item_name
from services.infra.ui_text import text

__all__ = [
    "CART_VERSION",
    "MODE_LABELS",
    "TradeCartService",
    "group_key_of",
    "group_label_of",
    "summarize_items",
]

CART_VERSION = 1
MODE_LABELS = {"buy": "买单", "sell": "卖单"}


def _read_text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _read_float(value: Any) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def group_key_of(item: dict) -> str:
    """生成贸易方向分组键。"""
    return "|".join(_read_text(item.get(k)) for k in ("from_hub", "from_mode", "to_hub", "to_mode"))


def group_label_of(item: dict) -> str:
    """生成贸易方向分组标题，如 `Jita(卖单) → Amarr(买单)`。"""
    from_modes = {"buy": text("买单", "Buy"), "sell": text("卖单", "Sell")}
    return (
        f"{_read_text(item.get('from_hub'))}({from_modes.get(_read_text(item.get('from_mode')), '')})"
        f" → {_read_text(item.get('to_hub'))}({from_modes.get(_read_text(item.get('to_mode')), '')})"
    )


def summarize_items(items: list[dict]) -> dict[str, int | float]:
    """汇总条目数、金额、体积与预计利润。"""
    amount = sum(_read_float(i.get("price_a")) * int(i.get("qty") or 0) for i in items)
    volume = sum(_read_float(i.get("volume")) * int(i.get("qty") or 0) for i in items)
    profit = sum(_read_float(i.get("spread")) * int(i.get("qty") or 0) for i in items)
    return {
        "count": len(items),
        "amount": amount,
        "volume": volume,
        "profit": profit,
    }


class TradeCartService:
    """维护贸易购物车条目、分组视图与 JSON 持久化。"""

    def __init__(self, path: str | None = None, *, icon_resolver: Callable[[Any], str] | None = None) -> None:
        self._path = path
        self._icon_resolver = icon_resolver
        self._items: list[dict] = []
        self._groups: list[dict] = []

    def _file_path(self) -> str:
        return self._path or trade_cart_file()

    def load(self) -> None:
        """从磁盘加载购物车条目；版本不符或损坏时保留空列表。"""
        data = read_json(self._file_path(), default=None)
        if data is None:
            return
        if not isinstance(data, dict) or data.get("version") != CART_VERSION:
            log.warning(
                "购物车文件版本不符（%r），按空车启动",
                data.get("version") if isinstance(data, dict) else data,
            )
            return
        items = data.get("items")
        if isinstance(items, list):
            self._items = [i for i in items if isinstance(i, dict) and i.get("type_id")]
        self.rebuild()

    def save(self) -> None:
        """将当前购物车原子写回磁盘。"""
        path = self._file_path()
        try:
            write_json(path, {"version": CART_VERSION, "items": self._items}, indent=1)
        except Exception:
            log.exception("写入购物车失败: %s", path)

    def rebuild(self, *, icon_resolver: Callable[[Any], str] | None = None) -> list[dict]:
        """按方向分组重建视图列表并缓存。"""
        resolver = icon_resolver or self._icon_resolver
        buckets: dict[str, list[dict]] = {}
        for it in self._items:
            buckets.setdefault(group_key_of(it), []).append(it)

        groups: list[dict] = []
        for key, items in buckets.items():
            rows = []
            for it in items:
                qty = int(it.get("qty") or 0)
                price_a = _read_float(it.get("price_a"))
                type_id = int(it.get("type_id") or 0)
                rows.append(
                    {
                        "item": it,
                        "typeId": type_id,
                        "name": pick_item_name(it.get("zh"), it.get("en")) or str(type_id or ""),
                        "en": it.get("en") or "",
                        "iconUrl": resolver(it.get("type_id")) if resolver is not None else "",
                        "spreadText": f"{_read_float(it.get('spread')):,.2f}",
                        "qty": qty,
                        "amountText": f"{price_a * qty:,.2f}",
                        "purchased": bool(it.get("purchased")),
                    }
                )
            s = summarize_items(items)
            groups.append(
                {
                    "key": key,
                    "label": group_label_of(items[0]),
                    "rows": rows,
                    "summary": text(
                        f"{s['count']} 项 · 金额 {s['amount']:,.0f} · "
                        f"体积 {s['volume']:,.2f} m³ · 预计利润 {s['profit']:,.0f}",
                        f"{s['count']} {'item' if s['count'] == 1 else 'items'} · Value {s['amount']:,.0f} · "
                        f"Volume {s['volume']:,.2f} m³ · Est. profit {s['profit']:,.0f}",
                    ),
                }
            )
        self._groups = groups
        return groups

    def groups(self, *, icon_resolver: Callable[[Any], str] | None = None) -> list[dict]:
        """返回分组视图的浅拷贝列表；传入 icon_resolver 时会按其重新生成。"""
        if icon_resolver is not None:
            self.rebuild(icon_resolver=icon_resolver)
        return [dict(g) for g in self._groups]

    def totals(self) -> dict[str, int | float]:
        """返回整车汇总统计。"""
        return summarize_items(self._items)

    def count(self) -> int:
        """返回购物车条目总数。"""
        return len(self._items)

    def locate(self, group_index: int, row_index: int) -> dict | None:
        """按分组下标与组内行下标定位原始条目；越界返回 None。"""
        if not 0 <= group_index < len(self._groups):
            return None
        rows = self._groups[group_index].get("rows") or []
        if not 0 <= row_index < len(rows):
            return None
        item = rows[row_index].get("item")
        return item if isinstance(item, dict) else None

    def add(self, row: dict) -> tuple[bool, str]:
        """从贸易排行行加入条目；同方向同物品累加数量。返回 `(是否变更, 提示文案)`。"""
        from_hub = _read_text(row.get("from_hub"))
        to_hub = _read_text(row.get("to_hub"))
        from_mode = _read_text(row.get("from_mode")) or "sell"
        to_mode = _read_text(row.get("to_mode")) or "buy"
        type_id = int(row.get("id") or 0)
        if not type_id or not from_hub or not to_hub:
            return False, text("这一行没有可用的价格数据，未加入", "No usable price data for this row; not added")

        for it in self._items:
            if (
                int(it.get("type_id") or 0) == type_id
                and it.get("from_hub") == from_hub
                and it.get("to_hub") == to_hub
                and it.get("from_mode") == from_mode
                and it.get("to_mode") == to_mode
            ):
                it["qty"] = int(it.get("qty") or 0) + 1
                it["price_a"] = _read_float(row.get("pa"))
                it["price_b"] = _read_float(row.get("pb"))
                it["spread"] = _read_float(row.get("spread"))
                self.rebuild()
                self.save()
                display_name = pick_item_name(it.get("zh"), it.get("en")) or str(type_id)
                return True, text(
                    f"已加量到 {it['qty']}：{display_name}", f"Quantity increased to {it['qty']}: {display_name}"
                )

        name = pick_item_name(_read_text(row.get("z")), _read_text(row.get("e"))) or str(type_id)
        self._items.append(
            {
                "type_id": type_id,
                "zh": _read_text(row.get("z")),
                "en": _read_text(row.get("e")),
                "from_hub": from_hub,
                "from_mode": from_mode,
                "to_hub": to_hub,
                "to_mode": to_mode,
                "price_a": _read_float(row.get("pa")),
                "price_b": _read_float(row.get("pb")),
                "spread": _read_float(row.get("spread")),
                "volume": _read_float(row.get("v")),
                "qty": 1,
                "purchased": False,
                "added_at": datetime.now().isoformat(timespec="seconds"),
            }
        )
        self.rebuild()
        self.save()
        return True, text(f"已加入购物车：{name}", f"Added to trade cart: {name}")

    def set_qty(self, group_index: int, row_index: int, qty: int) -> bool:
        """修改指定条目数量（最小为 1），返回是否变更。"""
        item = self.locate(group_index, row_index)
        if item is None:
            return False
        item["qty"] = max(1, int(qty))
        self.rebuild()
        self.save()
        return True

    def toggle_purchased(self, group_index: int, row_index: int) -> bool:
        """切换指定条目已购买标记，返回是否变更。"""
        item = self.locate(group_index, row_index)
        if item is None:
            return False
        item["purchased"] = not bool(item.get("purchased"))
        self.rebuild()
        self.save()
        return True

    def remove(self, group_index: int, row_index: int) -> str | None:
        """移除指定条目并返回显示名；未命中返回 None。"""
        item = self.locate(group_index, row_index)
        if item is None:
            return None
        name = pick_item_name(item.get("zh"), item.get("en")) or str(item.get("type_id"))
        self._items.remove(item)
        self.rebuild()
        self.save()
        return name

    def clear_purchased(self) -> int:
        """清理全部已购买条目，返回清理数量。"""
        before = len(self._items)
        self._items = [i for i in self._items if not i.get("purchased")]
        removed = before - len(self._items)
        if removed > 0:
            self.rebuild()
            self.save()
        return removed
