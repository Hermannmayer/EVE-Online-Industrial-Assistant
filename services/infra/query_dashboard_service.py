"""物品查询页空闲态仪表盘的数据库读写服务（挂单、快照指纹、名称与行情查询）。"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any

from core.constants import TRADE_HUB_IDS, TRADE_HUB_SYSTEM_IDS
from core.container import get_container
from core.logger import log

ORDER_DB_COLUMNS: tuple[str, ...] = (
    "order_id",
    "is_buy",
    "price",
    "volume_total",
    "volume_remain",
    "location_id",
    "location_name",
    "type_id",
    "type_name",
    "issued",
    "duration",
    "char_id",
    "is_corp",
    "imported_at",
    "unit_cost",
    "escrow",
)


def user_conn() -> Any:
    """返回 ``user.db`` 连接上下文。"""
    return get_container().db.connect("user")


def as_float(value: Any) -> float:
    """将输入尽力转换为 float，无法解析时返回 0.0。"""
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("_", "").replace(" ", "")
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _as_int(value: Any) -> int:
    return int(as_float(value))


def _as_buy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value or "").strip().lower()
    return text in {"1", "true", "buy", "买", "买单", "yes"}


def normalize_order(row: Mapping[str, Any]) -> dict[str, Any]:
    """将任意来源的挂单记录归一化为包含全部 ``ORDER_DB_COLUMNS`` 字段的字典。"""
    return {
        "order_id": _as_int(row.get("order_id")),
        "is_buy": 1 if _as_buy(row.get("is_buy")) else 0,
        "price": as_float(row.get("price")),
        "volume_total": _as_int(row.get("volume_total")),
        "volume_remain": _as_int(row.get("volume_remain")),
        "location_id": _as_int(row.get("location_id")),
        "location_name": str(row.get("location_name") or ""),
        "type_id": _as_int(row.get("type_id")),
        "type_name": str(row.get("type_name") or ""),
        "issued": str(row.get("issued") or ""),
        "duration": _as_int(row.get("duration")),
        "char_id": _as_int(row.get("char_id")),
        "is_corp": _as_int(row.get("is_corp")),
        "imported_at": str(row.get("imported_at") or ""),
        "unit_cost": as_float(row.get("unit_cost")),
        "escrow": as_float(row.get("escrow")),
    }


def _row_to_dict(row: Any) -> dict[str, Any]:
    if isinstance(row, Mapping):
        return dict(row)
    try:
        return dict(row)
    except (TypeError, ValueError):
        return dict(zip(ORDER_DB_COLUMNS, tuple(row), strict=False))


def _table_exists(conn: Any, name: str) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def _existing_order_columns(conn: Any) -> tuple[str, ...]:
    """返回 ``open_orders`` 中实际存在的 ``ORDER_DB_COLUMNS`` 子集，兼容尚未迁移到 v29 的旧表。"""
    present = {str(r[1]) for r in conn.execute("PRAGMA table_info(open_orders)").fetchall()}
    cols = tuple(c for c in ORDER_DB_COLUMNS if c in present)
    return cols or ORDER_DB_COLUMNS


def snapshot_orders(*, conn_factory: Callable[[], Any] | None = None) -> list[dict[str, Any]]:
    """读取 ``open_orders`` 全量行并归一化；表缺失或读取失败返回空列表。"""
    factory = conn_factory or user_conn
    try:
        with factory() as conn:
            if not _table_exists(conn, "open_orders"):
                return []
            cols = _existing_order_columns(conn)
            raw = conn.execute(f"SELECT {', '.join(cols)} FROM open_orders").fetchall()
    except sqlite3.Error:
        log.exception("挂单快照读取失败")
        return []
    return [normalize_order(_row_to_dict(row)) for row in raw]


def load_open_orders(*, conn_factory: Callable[[], Any] | None = None) -> list[dict[str, Any]] | None:
    """按 ``order_id DESC`` 读取有效挂单；表缺失返回空列表，DB 异常返回 ``None``。"""
    factory = conn_factory or user_conn
    try:
        with factory() as conn:
            if not _table_exists(conn, "open_orders"):
                return []
            cols = _existing_order_columns(conn)
            raw = conn.execute(
                f"SELECT {', '.join(cols)} FROM open_orders ORDER BY order_id DESC"
            ).fetchall()
    except sqlite3.Error:
        log.exception("挂单列表读取失败")
        return None
    records = [normalize_order(_row_to_dict(row)) for row in raw]
    return [r for r in records if r["order_id"]]


def write_orders(
    records: Sequence[Mapping[str, Any]],
    imported_at: str,
    conn: Any = None,
    *,
    conn_factory: Callable[[], Any] | None = None,
) -> None:
    """将挂单记录按 ``order_id`` 主键幂等写入 ``open_orders``（自动适配旧表列）。"""
    def _exec(target_conn: Any) -> None:
        cols = _existing_order_columns(target_conn)
        placeholders = ", ".join("?" for _ in cols)
        sql = f"INSERT OR REPLACE INTO open_orders ({', '.join(cols)}) VALUES ({placeholders})"
        rows = [
            tuple(imported_at if column == "imported_at" else record.get(column, 0) for column in cols)
            for record in records
        ]
        target_conn.executemany(sql, rows)

    if conn is not None:
        _exec(conn)
        return
    factory = conn_factory or user_conn
    with factory() as new_conn:
        _exec(new_conn)


def replace_order_groups(
    groups: set[tuple[int, int]],
    records: Sequence[Mapping[str, Any]],
    *,
    conn_factory: Callable[[], Any] | None = None,
) -> None:
    """在单事务内按 ``(char_id, is_corp)`` 删除旧挂单并写入新挂单集合。"""
    if not groups:
        return
    imported_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    factory = conn_factory or user_conn
    with factory() as conn:
        for char_id, is_corp in sorted(groups):
            conn.execute(
                "DELETE FROM open_orders WHERE char_id = ? AND is_corp = ?",
                (int(char_id), int(is_corp)),
            )
        if records:
            write_orders(records, imported_at, conn=conn)


def apply_order_outcomes_db(
    outcomes: Sequence[Mapping[str, Any]],
    *,
    conn_factory: Callable[[], Any] | None = None,
) -> bool:
    """按订单变动结果删除已结束挂单或回写剩余量；失败记日志并返回 ``False``。"""
    factory = conn_factory or user_conn
    try:
        with factory() as conn:
            for outcome in outcomes:
                order_id = int(outcome["order_id"])
                remain = outcome.get("new_remain")
                if remain is None:
                    conn.execute("DELETE FROM open_orders WHERE order_id = ?", (order_id,))
                else:
                    conn.execute(
                        "UPDATE open_orders SET volume_remain = ? WHERE order_id = ?",
                        (int(remain), order_id),
                    )
    except sqlite3.Error:
        log.exception("订单变动落库失败 count=%s", len(outcomes))
        return False
    return True


def write_order_events(
    outcomes: Sequence[Mapping[str, Any]],
    *,
    conn_factory: Callable[[], Any] | None = None,
) -> None:
    """将订单变动结果写入 ``order_events`` 台账（兼容 v28/v29 列）；表缺失或写入失败仅记日志。"""
    applied_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    factory = conn_factory or user_conn
    try:
        with factory() as conn:
            if not _table_exists(conn, "order_events"):
                return
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(order_events)").fetchall()}
            has_ext = {"type_id", "char_id", "unit_cost", "source", "realized_profit"}.issubset(cols)
            if has_ext:
                conn.executemany(
                    "INSERT OR REPLACE INTO order_events "
                    "(order_id, applied_at, outcome, is_buy, price, volume, delta, "
                    "type_id, char_id, unit_cost, source, realized_profit) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [
                        (
                            int(o["order_id"]),
                            str(o.get("applied_at") or applied_at),
                            str(o.get("outcome") or ""),
                            int(o.get("is_buy") or 0),
                            float(o.get("price") or 0.0),
                            int(o.get("volume") or 0),
                            float(o.get("delta") or 0.0),
                            int(o.get("type_id") or 0),
                            int(o.get("char_id") or 0),
                            float(o.get("unit_cost") or 0.0),
                            str(o.get("source") or "esi"),
                            float(o.get("realized_profit") or 0.0),
                        )
                        for o in outcomes
                    ],
                )
            else:
                conn.executemany(
                    "INSERT OR REPLACE INTO order_events "
                    "(order_id, applied_at, outcome, is_buy, price, volume, delta) "
                    "VALUES (?,?,?,?,?,?,?)",
                    [
                        (
                            int(o["order_id"]),
                            str(o.get("applied_at") or applied_at),
                            str(o.get("outcome") or ""),
                            int(o.get("is_buy") or 0),
                            float(o.get("price") or 0.0),
                            int(o.get("volume") or 0),
                            float(o.get("delta") or 0.0),
                        )
                        for o in outcomes
                    ],
                )
    except sqlite3.Error:
        log.exception("订单变动台账写入失败 count=%s", len(outcomes))


def snapshot_signature(*, conn_factory: Callable[[], Any] | None = None) -> tuple[Any, ...]:
    """返回 ``asset_snapshots`` 的 ``(行数, 最新日期)`` 指纹；异常或表缺失返回空元组。"""
    factory = conn_factory or user_conn
    try:
        with factory() as conn:
            if not _table_exists(conn, "asset_snapshots"):
                return ()
            row = conn.execute("SELECT COUNT(*), COALESCE(MAX(snap_date), '') FROM asset_snapshots").fetchone()
    except sqlite3.Error:
        log.exception("资产快照指纹读取失败")
        return ()
    return (int(row[0]), str(row[1])) if row else ()


def orders_signature(*, conn_factory: Callable[[], Any] | None = None) -> tuple[Any, ...]:
    """返回 ``open_orders`` 的 ``(行数, 最近导入时间)`` 指纹；异常或表缺失返回空元组。"""
    factory = conn_factory or user_conn
    try:
        with factory() as conn:
            if not _table_exists(conn, "open_orders"):
                return ()
            row = conn.execute("SELECT COUNT(*), COALESCE(MAX(imported_at), '') FROM open_orders").fetchone()
    except sqlite3.Error:
        log.exception("挂单指纹读取失败")
        return ()
    return (int(row[0]), str(row[1])) if row else ()


def fill_type_names(records: list[dict[str, Any]]) -> None:
    """用 ``reference.db`` 的 ``item.zh_name`` 原地补全缺失的 ``type_name``。"""
    missing = {int(r["type_id"]) for r in records if not r["type_name"] and r["type_id"]}
    if not missing:
        return
    try:
        with get_container().db.connect("ref") as conn:
            marks = ",".join("?" * len(missing))
            rows = conn.execute(
                f"SELECT type_id, zh_name FROM item WHERE type_id IN ({marks})",
                tuple(missing),
            ).fetchall()
        names = {int(r[0]): str(r[1] or "") for r in rows}
    except sqlite3.Error:
        log.exception("物品名补全失败 count=%s", len(missing))
        return
    for record in records:
        if record["type_name"] or not record["type_id"]:
            continue
        found = names.get(int(record["type_id"]))
        if found:
            record["type_name"] = found


def regions_by_location(location_ids: set[int]) -> dict[int, int]:
    """将 NPC 空间站 ``location_id`` 映射为 ``region_id``（含五大贸易中心星系兜底）。"""
    ids = {int(lid) for lid in location_ids if lid and int(lid) < 10**12}
    if not ids:
        return {}
    try:
        with get_container().db.connect("ref") as conn:
            marks = ",".join("?" * len(ids))
            rows = conn.execute(
                "SELECT s.station_id, s.solar_system_id, ss.region_id FROM station s "
                "LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
                f"WHERE s.station_id IN ({marks})",
                tuple(ids),
            ).fetchall()
    except sqlite3.Error:
        log.exception("挂单地点→区域查询失败（位次显示为无法判定）")
        return {}
    hub_region_by_system = {int(sys_id): TRADE_HUB_IDS[name] for name, sys_id in TRADE_HUB_SYSTEM_IDS.items()}
    out: dict[int, int] = {}
    for station_id, solar_system_id, region_id in rows:
        resolved = int(region_id) if region_id is not None else hub_region_by_system.get(int(solar_system_id or 0))
        if resolved:
            out[int(station_id)] = resolved
    return out


def regions_by_order(records: Sequence[Mapping[str, Any]]) -> dict[int, int]:
    """返回 ``{order_id: region_id}`` 映射；地点无法解析区域的挂单不包含在内。"""
    locations = {int(record.get("location_id") or 0) for record in records}
    region_by_location = regions_by_location(locations)
    out: dict[int, int] = {}
    for record in records:
        order_id = int(record.get("order_id") or 0)
        region_id = region_by_location.get(int(record.get("location_id") or 0))
        if order_id and region_id:
            out[order_id] = region_id
    return out


def load_market_quotes(records: Sequence[Mapping[str, Any]]) -> dict[int, dict[str, Any]]:
    """为挂单列表读取本地 ``market.db`` 行情，返回 ``{order_id: {"sell", "buy", "time"}}``。"""
    region_by_order = regions_by_order(records)
    pairs: dict[tuple[int, int], list[int]] = {}
    for record in records:
        order_id = int(record.get("order_id") or 0)
        region_id = region_by_order.get(order_id)
        type_id = int(record.get("type_id") or 0)
        if order_id and region_id and type_id:
            pairs.setdefault((type_id, region_id), []).append(order_id)
    out: dict[int, dict[str, Any]] = {}
    if not pairs:
        return out
    by_region: dict[int, set[int]] = {}
    for type_id, region_id in pairs:
        by_region.setdefault(region_id, set()).add(type_id)
    raw_by_pair: dict[tuple[int, int], dict[str, Any]] = {}
    try:
        with get_container().db.connect("mkt") as conn:
            has_prices = _table_exists(conn, "market_prices")
            has_snapshots = _table_exists(conn, "market_volume_snapshots")
            for region_id, type_ids in by_region.items():
                marks = ",".join("?" * len(type_ids))
                if has_prices:
                    rows = conn.execute(
                        "SELECT type_id, sell_price, buy_price, fetch_time FROM market_prices "
                        f"WHERE region_id = ? AND type_id IN ({marks})",
                        (region_id, *sorted(type_ids)),
                    ).fetchall()
                    for row in rows:
                        raw_by_pair[(int(row[0]), region_id)] = {
                            "sell": row[1],
                            "buy": row[2],
                            "time": str(row[3] or ""),
                        }
                missing = [tid for tid in type_ids if (tid, region_id) not in raw_by_pair]
                if has_snapshots and missing:
                    marks = ",".join("?" * len(missing))
                    rows = conn.execute(
                        "SELECT type_id, date, sell_price, buy_price FROM market_volume_snapshots "
                        f"WHERE region_id = ? AND type_id IN ({marks}) ORDER BY date DESC",
                        (region_id, *sorted(missing)),
                    ).fetchall()
                    for row in rows:
                        key = (int(row[0]), region_id)
                        if key in raw_by_pair:
                            continue
                        raw_by_pair[key] = {"sell": row[2], "buy": row[3], "time": str(row[1] or "")}
    except sqlite3.Error:
        log.exception("本地行情读取失败（位次显示为无法判定）")
        return out
    for (type_id, region_id), order_ids in pairs.items():
        raw = raw_by_pair.get((type_id, region_id))
        if raw is None:
            raw = {"sell": None, "buy": None, "time": "", "reason": "无本地行情"}
        for order_id in order_ids:
            out[order_id] = raw
    return out
