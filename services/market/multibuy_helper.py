"""EVE Multibuy 文本生成与基于 reference.db 体积的快递运费估算服务。"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from core.logger import log
from core.paths import reference_db_path


def format_multibuy(items: Iterable[Mapping[str, Any]]) -> str:
    """将物品列表格式化为 EVE 客户端可粘贴的 Multibuy 文本（``物品名 数量``）。

    参数:
        items: 含 ``name`` 与 ``quantity`` 键的映射序列；名称为空或数量 ``<= 0`` 的条目会被跳过。
    返回:
        换行分隔的 Multibuy 文本；无有效条目时返回空字符串。
    """
    lines: list[str] = []
    for item in items:
        name = str(item.get("name") or "").strip()
        raw_qty = item.get("quantity", 0)
        try:
            qty = int(raw_qty)
        except (TypeError, ValueError):
            continue
        if not name or qty <= 0:
            continue
        lines.append(f"{name} {qty}")
    return "\n".join(lines)


@contextmanager
def _open_ref_conn(db: Any):
    """统一适配 None / 路径 / sqlite3.Connection / DatabaseManager 的只读连接上下文。"""
    if isinstance(db, sqlite3.Connection):
        yield db
        return
    if db is not None and hasattr(db, "connect"):
        with db.connect("ref") as conn:
            yield conn
        return
    db_file = Path(db) if db is not None else Path(reference_db_path())
    if not db_file.exists():
        yield None
        return
    conn = sqlite3.connect(str(db_file), timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        yield conn
    finally:
        conn.close()


def _lookup_volumes(
    conn: sqlite3.Connection | None,
    type_ids: set[int],
    names: set[str],
) -> tuple[dict[int, float], dict[str, float]]:
    """从 reference.db 的 item 表批量查询单件体积（m³）。"""
    by_id: dict[int, float] = {}
    by_name: dict[str, float] = {}
    if conn is None:
        return by_id, by_name

    try:
        if type_ids:
            placeholders = ",".join("?" for _ in type_ids)
            rows = conn.execute(
                f"SELECT type_id, volume FROM item WHERE type_id IN ({placeholders})",
                tuple(type_ids),
            ).fetchall()
            for tid, vol in rows:
                if vol is not None:
                    by_id[int(tid)] = float(vol)
        if names:
            placeholders = ",".join("?" for _ in names)
            params = tuple(names) * 2
            rows = conn.execute(
                f"SELECT zh_name, en_name, volume FROM item "
                f"WHERE zh_name IN ({placeholders}) OR en_name IN ({placeholders})",
                params,
            ).fetchall()
            for zh_name, en_name, vol in rows:
                if vol is None:
                    continue
                v = float(vol)
                if zh_name:
                    by_name[str(zh_name)] = v
                if en_name:
                    by_name[str(en_name)] = v
    except sqlite3.OperationalError:
        log.debug("reference.db 缺少 item 表，跳过体积查询", exc_info=True)
        return {}, {}

    return by_id, by_name


def estimate_hauling(
    items: Iterable[Mapping[str, Any]],
    *,
    db: Any = None,
    isk_per_m3: float = 800.0,
    collateral_rate: float = 0.01,
) -> dict[str, Any]:
    """查询物品体积并估算快递运费与单件分摊运费。

    参数:
        items: 物品映射序列，支持 ``type_id`` / ``name``、``quantity``、``unit_price``（或 ``price``）、可选 ``volume``。
        db: ``reference.db`` 连接、路径或 ``DatabaseManager``；为 ``None`` 时读取默认 ``reference.db``。
        isk_per_m3: 每立方米运费单价（ISK/m³）。
        collateral_rate: 押金/保价费率（小数，如 ``0.01`` 表示 ``1%``）。
    返回:
        包含 ``volume_m3``、``total_value``、``hauling_cost``、``total_quantity``、
        ``unit_hauling_cost``（整批平均单件运费）与逐条 ``items`` 明细的字典。
    """
    normalized: list[dict[str, Any]] = []
    need_ids: set[int] = set()
    need_names: set[str] = set()

    for raw in items:
        try:
            qty = int(raw.get("quantity", 0))
        except (TypeError, ValueError):
            continue
        if qty <= 0:
            continue

        raw_tid = raw.get("type_id")
        try:
            tid = int(raw_tid) if raw_tid not in (None, "") else None
        except (TypeError, ValueError, OverflowError):
            tid = None
        name = str(raw.get("name") or "").strip()
        raw_price = raw.get("unit_price", raw.get("price", 0.0))
        try:
            parsed_price = float(raw_price) if raw_price not in (None, "") else 0.0
            unit_price = parsed_price if math.isfinite(parsed_price) and parsed_price >= 0 else 0.0
        except (TypeError, ValueError, OverflowError):
            unit_price = 0.0
        raw_vol = raw.get("volume")
        try:
            parsed_vol = float(raw_vol) if raw_vol not in (None, "") else None
            explicit_vol = (
                parsed_vol if parsed_vol is not None and math.isfinite(parsed_vol) and parsed_vol >= 0 else None
            )
        except (TypeError, ValueError, OverflowError):
            explicit_vol = None

        if explicit_vol is None:
            if tid is not None:
                need_ids.add(tid)
            if name:
                need_names.add(name)

        normalized.append(
            {
                "type_id": tid,
                "name": name,
                "quantity": qty,
                "unit_price": unit_price,
                "explicit_vol": explicit_vol,
            }
        )

    if need_ids or need_names:
        with _open_ref_conn(db) as conn:
            vol_by_id, vol_by_name = _lookup_volumes(conn, need_ids, need_names)
    else:
        vol_by_id, vol_by_name = {}, {}

    total_volume_m3 = 0.0
    total_value = 0.0
    total_quantity = 0
    breakdown: list[dict[str, Any]] = []

    for entry in normalized:
        tid = entry["type_id"]
        name = entry["name"]
        qty = entry["quantity"]
        unit_price = entry["unit_price"]

        if entry["explicit_vol"] is not None:
            unit_volume = entry["explicit_vol"]
        elif tid is not None and tid in vol_by_id:
            unit_volume = vol_by_id[tid]
        elif name and name in vol_by_name:
            unit_volume = vol_by_name[name]
        else:
            unit_volume = 0.0

        item_volume = unit_volume * qty
        item_value = unit_price * qty
        item_hauling = item_volume * isk_per_m3 + item_value * collateral_rate

        total_volume_m3 += item_volume
        total_value += item_value
        total_quantity += qty

        breakdown.append(
            {
                "type_id": tid,
                "name": name,
                "quantity": qty,
                "unit_volume": unit_volume,
                "volume_m3": item_volume,
                "unit_price": unit_price,
                "value": item_value,
                "allocated_hauling_cost": item_hauling,
                "unit_hauling_cost": item_hauling / qty,
            }
        )

    hauling_cost = total_volume_m3 * isk_per_m3 + total_value * collateral_rate
    unit_hauling_cost = (hauling_cost / total_quantity) if total_quantity > 0 else 0.0

    return {
        "volume_m3": total_volume_m3,
        "total_value": total_value,
        "hauling_cost": hauling_cost,
        "total_quantity": total_quantity,
        "unit_hauling_cost": unit_hauling_cost,
        "items": breakdown,
    }
