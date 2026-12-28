"""贸易购物车纯 Python 业务服务（零 Qt 依赖）。"""

from __future__ import annotations

import threading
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
    "VALID_LIST_TYPES",
    "TradeCartService",
    "group_key_of",
    "group_label_of",
    "summarize_items",
]

CART_VERSION = 2
MODE_LABELS = {"buy": "买单", "sell": "卖单"}
VALID_LIST_TYPES = frozenset({"hauling_buy", "hauling_order", "station_buy", "station_sell"})

_LEGACY_LIST_TYPE_MAP = {
    "procurement": "hauling_buy",
    "buy_order": "station_buy",
    "sell_order": "station_sell",
}

LIST_TYPE_LABELS = {
    "hauling_buy": "跑商·直买扫货",
    "hauling_order": "跑商·挂单蹲收",
    "station_buy": "蹲站·挂买单",
    "station_sell": "蹲站·挂卖单",
}


def _read_list_type(value: Any) -> str:
    s = _read_text(value).strip().lower()
    if s in VALID_LIST_TYPES:
        return s
    return _LEGACY_LIST_TYPE_MAP.get(s, "hauling_buy")


def _normalize_cart_item(item: dict[str, Any]) -> dict[str, Any]:
    """补齐 v2 执行单字段并兼容 v1 老条目。"""
    out = dict(item)
    checked = bool(out.get("checked") if "checked" in out else out.get("purchased", False))
    price_a = _read_float(out.get("price_a"))
    price_b = _read_float(out.get("price_b"))
    spread = _read_float(out.get("spread"))
    out["list_type"] = _read_list_type(out.get("list_type"))
    out["target_price"] = _read_float(out.get("target_price")) or price_a
    out["cost_basis"] = _read_float(out.get("cost_basis")) or price_a
    out["breakeven_price"] = _read_float(out.get("breakeven_price")) or price_b
    out["jumps"] = max(0, int(out.get("jumps") or 0))
    out["net_profit"] = _read_float(out.get("net_profit")) if "net_profit" in out else spread
    out["checked"] = checked
    out["purchased"] = checked
    return out


def _read_text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _read_float(value: Any) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def group_key_of(item: dict) -> str:
    """生成贸易方向分组键（按业务分区 `list_type` + 起终点 + 挂单模式彻底隔离）。"""
    return "|".join(
        [
            _read_list_type(item.get("list_type")),
            *(_read_text(item.get(k)) for k in ("from_hub", "from_mode", "to_hub", "to_mode")),
        ]
    )


def group_label_of(item: dict) -> str:
    """生成贸易方向分组标题，如 `Jita(卖单) → Amarr(买单)` 或 `Jita 蹲站`。"""
    lt = _read_list_type(item.get("list_type"))
    if lt in ("station_buy", "station_sell"):
        return f"{_read_text(item.get('from_hub'))} · {LIST_TYPE_LABELS[lt]}"
    from_modes = {"buy": text("买单", "Buy"), "sell": text("卖单", "Sell")}
    return (
        f"{_read_text(item.get('from_hub'))}({from_modes.get(_read_text(item.get('from_mode')), '')})"
        f" → {_read_text(item.get('to_hub'))}({from_modes.get(_read_text(item.get('to_mode')), '')})"
    )


def summarize_items(items: list[dict]) -> dict[str, int | float]:
    """汇总条目数、金额、体积、预计利润、总跳数、ISK/跳与抵押货值。"""
    amount = sum(_read_float(i.get("price_a")) * int(i.get("qty") or 0) for i in items)
    volume = sum(_read_float(i.get("volume")) * int(i.get("qty") or 0) for i in items)
    profit = sum(_read_float(i.get("spread")) * int(i.get("qty") or 0) for i in items)
    total_net_profit = sum(
        (_read_float(i.get("net_profit")) if "net_profit" in i else _read_float(i.get("spread")))
        * int(i.get("qty") or 0)
        for i in items
    )
    total_jumps = max((int(i.get("jumps") or 0) for i in items), default=0)
    total_isk_per_jump = (total_net_profit / total_jumps) if total_jumps > 0 else total_net_profit
    collateral_total_isk = sum(
        (_read_float(i.get("cost_basis")) or _read_float(i.get("price_a"))) * int(i.get("qty") or 0) for i in items
    )
    return {
        "count": len(items),
        "amount": amount,
        "volume": volume,
        "profit": profit,
        "total_jumps": total_jumps,
        "total_isk_per_jump": total_isk_per_jump,
        "total_net_profit": total_net_profit,
        "cargo_used_m3": volume,
        "collateral_total_isk": collateral_total_isk,
    }


class TradeCartService:
    """维护贸易购物车条目、分组视图与 JSON 持久化。"""

    def __init__(self, path: str | None = None, *, icon_resolver: Callable[[Any], str] | None = None) -> None:
        self._lock = threading.RLock()
        self._path = path
        self._icon_resolver = icon_resolver
        self._items: list[dict] = []
        self._groups: list[dict] = []

    def _file_path(self) -> str:
        return self._path or trade_cart_file()

    def load(self) -> None:
        """从磁盘加载购物车条目；自动无缝迁移 v1 旧文件到 v2，不丢数据。"""
        with self._lock:
            data = read_json(self._file_path(), default=None)
            if data is None:
                return
            if not isinstance(data, dict):
                log.warning("购物车文件格式无效，按空车启动")
                return
            ver = data.get("version")
            if ver not in (1, CART_VERSION):
                log.warning("购物车文件版本不符（%r），按空车启动", ver)
                return
            items = data.get("items")
            if isinstance(items, list):
                self._items = [_normalize_cart_item(i) for i in items if isinstance(i, dict) and i.get("type_id")]
            self.rebuild()
            if ver == 1:
                log.info("已将贸易购物车从 v1 自动迁移至 v2（%d 项）", len(self._items))
                self.save()

    def save(self) -> None:
        """将当前购物车原子写回磁盘。"""
        with self._lock:
            path = self._file_path()
            payload = {"version": CART_VERSION, "items": [dict(i) for i in self._items]}
        try:
            write_json(path, payload, indent=1)
        except Exception:
            log.exception("写入购物车失败: %s", path)

    def rebuild(self, *, icon_resolver: Callable[[Any], str] | None = None) -> list[dict]:
        """按方向分组重建视图列表并缓存。"""
        with self._lock:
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
                            "purchased": bool(it.get("checked") if "checked" in it else it.get("purchased")),
                            "checked": bool(it.get("checked") if "checked" in it else it.get("purchased")),
                            "listType": _read_list_type(it.get("list_type")),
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
        with self._lock:
            if icon_resolver is not None:
                self.rebuild(icon_resolver=icon_resolver)
            return [dict(g) for g in self._groups]

    def totals(self) -> dict[str, int | float]:
        """返回整车汇总统计。"""
        with self._lock:
            return summarize_items(self._items)

    def count(self) -> int:
        """返回购物车条目总数。"""
        with self._lock:
            return len(self._items)

    def locate(self, group_index: int, row_index: int) -> dict | None:
        """按分组下标与组内行下标定位原始条目；越界返回 None。"""
        with self._lock:
            if not 0 <= group_index < len(self._groups):
                return None
            rows = self._groups[group_index].get("rows") or []
            if not 0 <= row_index < len(rows):
                return None
            item = rows[row_index].get("item")
            return item if isinstance(item, dict) else None

    def set_qty_for_row(self, row: dict, qty: int) -> bool:
        """按 6 元组定位条目并设置数量（避免原地累加时误改末尾无关商品）。"""
        key = (
            int(row.get("t") or row.get("type_id") or row.get("id") or 0),
            _read_text(row.get("from_hub")),
            _read_text(row.get("to_hub")),
            _read_text(row.get("from_mode")) or "sell",
            _read_text(row.get("to_mode")) or "buy",
            _read_list_type(row.get("list_type")),
        )
        with self._lock:
            for it in reversed(self._items):
                it_key = (
                    int(it.get("type_id") or 0),
                    str(it.get("from_hub") or ""),
                    str(it.get("to_hub") or ""),
                    str(it.get("from_mode") or ""),
                    str(it.get("to_mode") or ""),
                    _read_list_type(it.get("list_type")),
                )
                if it_key == key:
                    it["qty"] = max(1, int(qty))
                    self.rebuild()
                    self.save()
                    return True
        return False

    def add(self, row: dict) -> tuple[bool, str]:
        """从贸易排行行加入条目；同方向同物品累加数量。返回 `(是否变更, 提示文案)`。"""
        from_hub = _read_text(row.get("from_hub"))
        to_hub = _read_text(row.get("to_hub"))
        from_mode = _read_text(row.get("from_mode")) or "sell"
        to_mode = _read_text(row.get("to_mode")) or "buy"
        type_id = int(row.get("id") or 0)
        if not type_id or not from_hub or not to_hub:
            return False, text("这一行没有可用的价格数据，未加入", "No usable price data for this row; not added")

        list_type = _read_list_type(row.get("list_type"))
        target_price = _read_float(row.get("target_price")) or _read_float(row.get("pa"))
        cost_basis = _read_float(row.get("cost_basis")) or _read_float(row.get("pa"))
        breakeven_price = _read_float(row.get("breakeven_price")) or _read_float(row.get("pb"))
        jumps = max(0, int(row.get("jumps") or 0))
        net_profit = _read_float(row.get("net_profit")) if "net_profit" in row else _read_float(row.get("spread"))
        with self._lock:
            for it in self._items:
                if (
                    int(it.get("type_id") or 0) == type_id
                    and it.get("from_hub") == from_hub
                    and it.get("to_hub") == to_hub
                    and it.get("from_mode") == from_mode
                    and it.get("to_mode") == to_mode
                    and _read_list_type(it.get("list_type")) == list_type
                ):
                    it["qty"] = int(it.get("qty") or 0) + 1
                    it["price_a"] = _read_float(row.get("pa"))
                    it["price_b"] = _read_float(row.get("pb"))
                    it["spread"] = _read_float(row.get("spread"))
                    it["target_price"] = target_price
                    it["cost_basis"] = cost_basis
                    it["breakeven_price"] = breakeven_price
                    it["jumps"] = jumps
                    it["net_profit"] = net_profit
                    self.rebuild()
                    self.save()
                    display_name = pick_item_name(it.get("zh"), it.get("en")) or str(type_id)
                    return True, text(
                        f"已加量到 {it['qty']}：{display_name}", f"Quantity increased to {it['qty']}: {display_name}"
                    )

            name = pick_item_name(_read_text(row.get("z")), _read_text(row.get("e"))) or str(type_id)
            self._items.append(
                _normalize_cart_item(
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
                        "checked": False,
                        "list_type": list_type,
                        "target_price": target_price,
                        "cost_basis": cost_basis,
                        "breakeven_price": breakeven_price,
                        "jumps": jumps,
                        "net_profit": net_profit,
                        "added_at": datetime.now().isoformat(timespec="seconds"),
                    }
                )
            )
            self.rebuild()
            self.save()
            return True, text(f"已加入购物车：{name}", f"Added to trade cart: {name}")

    def set_qty(self, group_index: int, row_index: int, qty: int) -> bool:
        """修改指定条目数量（最小为 1），返回是否变更。"""
        with self._lock:
            item = self.locate(group_index, row_index)
            if item is None:
                return False
            item["qty"] = max(1, int(qty))
            self.rebuild()
            self.save()
            return True

    def toggle_purchased(self, group_index: int, row_index: int) -> bool:
        """切换指定条目已购买/已勾选标记（checked 与 purchased 同步），返回是否变更。"""
        with self._lock:
            item = self.locate(group_index, row_index)
            if item is None:
                return False
            next_val = not bool(item.get("checked") if "checked" in item else item.get("purchased"))
            item["purchased"] = next_val
            item["checked"] = next_val
            self.rebuild()
            self.save()
            return True

    def update_fields(self, group_index: int, row_index: int, **fields: Any) -> bool:
        """更新指定条目的 v2 执行单字段（target_price/cost_basis/breakeven_price/jumps/net_profit/list_type）。"""
        with self._lock:
            item = self.locate(group_index, row_index)
            if item is None:
                return False
            changed = False
            if "list_type" in fields and fields["list_type"] is not None:
                lt = _read_list_type(fields["list_type"])
                if item.get("list_type") != lt:
                    item["list_type"] = lt
                    changed = True
            for key in ("target_price", "cost_basis", "breakeven_price", "net_profit"):
                if key in fields and fields[key] is not None:
                    val = float(fields[key])
                    if item.get(key) != val:
                        item[key] = val
                        changed = True
            if "jumps" in fields and fields["jumps"] is not None:
                jv = max(0, int(fields["jumps"]))
                if item.get("jumps") != jv:
                    item["jumps"] = jv
                    changed = True
            if changed:
                self.rebuild()
                self.save()
            return changed

    def remove(self, group_index: int, row_index: int) -> str | None:
        """移除指定条目并返回显示名；未命中返回 None。"""
        with self._lock:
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
        with self._lock:
            before = len(self._items)
            self._items = [i for i in self._items if not i.get("purchased")]
            removed = before - len(self._items)
            if removed > 0:
                self.rebuild()
                self.save()
            return removed

    def clear_scope(
        self,
        list_type: str,
        *,
        from_hub: str | None = None,
        to_hub: str | None = None,
    ) -> int:
        """按业务分区（及可选起终点航线/空间站）清空购物车条目，返回删除数量。"""
        target_lt = _read_list_type(list_type)
        fh = (from_hub or "").strip()
        th = (to_hub or "").strip()
        with self._lock:
            before = len(self._items)
            kept: list[dict] = []
            for it in self._items:
                same_lt = _read_list_type(it.get("list_type")) == target_lt
                same_fh = (not fh) or (_read_text(it.get("from_hub")) == fh)
                same_th = (not th) or (_read_text(it.get("to_hub")) == th)
                if same_lt and same_fh and same_th:
                    continue
                kept.append(it)
            self._items = kept
            removed = before - len(self._items)
            if removed > 0:
                self.rebuild()
                self.save()
            return removed

    def replace_scope_items(
        self,
        list_type: str,
        from_hub: str,
        to_hub: str,
        rows: list[dict[str, Any]],
    ) -> int:
        """原子替换指定分区与航线下的购物车条目（用于一键自动拼满一船）。"""
        target_lt = _read_list_type(list_type)
        fh = from_hub.strip()
        th = to_hub.strip()
        with self._lock:
            self._items = [
                it
                for it in self._items
                if not (
                    _read_list_type(it.get("list_type")) == target_lt
                    and _read_text(it.get("from_hub")) == fh
                    and _read_text(it.get("to_hub")) == th
                )
            ]
            added = 0
            now_iso = datetime.now().isoformat(timespec="seconds")
            for row in rows:
                type_id = int(row.get("type_id") or row.get("id") or 0)
                if type_id <= 0:
                    continue
                src_price = _read_float(row.get("buy_price", row.get("price_a", row.get("pa", 0.0))))
                dst_price = _read_float(row.get("sell_price", row.get("price_b", row.get("pb", 0.0))))
                spread = _read_float(row.get("spread", dst_price - src_price))
                qty = max(1, int(row.get("qty") or 1))
                self._items.append(
                    _normalize_cart_item(
                        {
                            "type_id": type_id,
                            "zh": _read_text(row.get("name") or row.get("zh") or row.get("z")),
                            "en": _read_text(row.get("en_name") or row.get("en") or row.get("e")),
                            "from_hub": fh,
                            "from_mode": _read_text(row.get("from_mode")) or "sell",
                            "to_hub": th,
                            "to_mode": _read_text(row.get("to_mode")) or "buy",
                            "price_a": src_price,
                            "price_b": dst_price,
                            "spread": spread,
                            "volume": _read_float(row.get("volume", row.get("v", 0.0))),
                            "qty": qty,
                            "purchased": False,
                            "checked": False,
                            "list_type": target_lt,
                            "target_price": _read_float(row.get("target_price")) or src_price,
                            "cost_basis": _read_float(row.get("cost_basis")) or src_price,
                            "breakeven_price": _read_float(row.get("breakeven_price")) or dst_price,
                            "jumps": max(0, int(row.get("jumps") or 0)),
                            "net_profit": _read_float(row.get("net_profit")) if "net_profit" in row else spread,
                            "added_at": now_iso,
                        }
                    )
                )
                added += 1
            self.rebuild()
            self.save()
            return added
