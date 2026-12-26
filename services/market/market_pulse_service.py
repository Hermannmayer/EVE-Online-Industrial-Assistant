"""市场大盘聚合查询服务：负责从 market.db 读取各中心快照天数与日成交额序列。"""

from __future__ import annotations

from typing import Any

from core.constants import TRADE_HUB_IDS
from core.logger import log

__all__ = [
    "get_hub_snapshot_rows",
    "get_turnover_series",
    "has_table",
]


def has_table(conn: Any, name: str) -> bool:
    """检查指定表是否存在于当前连接中（只读探表，不做 DDL）。"""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def get_hub_snapshot_rows(hub_min_days: int = 20) -> list[dict[str, Any]]:
    """查询各贸易中心快照天数与最后日期，返回 `[{hub, days, last, short}]`。"""
    try:
        from services.infra.database_manager import get_db

        with get_db().connect("mkt") as conn:
            if not has_table(conn, "market_volume_snapshots"):
                return []
            rows = conn.execute(
                "SELECT region_id, COUNT(DISTINCT date) AS days, MAX(date) AS last_date "
                "FROM market_volume_snapshots GROUP BY region_id"
            ).fetchall()
    except Exception:
        # 吞的是 sqlite3.Error（表缺失/被写锁住）与 market.db 打不开
        log.exception("读取各中心快照天数失败")
        return []

    by_region = {int(r["region_id"]): (int(r["days"] or 0), str(r["last_date"] or "")) for r in rows}
    out: list[dict[str, Any]] = []
    for hub, region_id in TRADE_HUB_IDS.items():
        days, last = by_region.get(int(region_id), (0, ""))
        out.append({"hub": hub, "days": days, "last": last, "short": days < hub_min_days})
    return out


def get_turnover_series(region_id: int, days: int = 30) -> list[dict[str, Any]]:
    """查询近 `days` 天的日成交额序列 `[{date, isk}]`（升序，过滤尾部残缺日）。"""
    try:
        from services.infra.database_manager import get_db

        with get_db().connect("mkt") as conn:
            if not has_table(conn, "price_history"):
                return []
            rows = conn.execute(
                "SELECT date, COUNT(*) AS n, SUM(average * volume) AS isk FROM price_history "
                "WHERE region_id = ? AND date >= date((SELECT MAX(date) FROM price_history WHERE region_id = ?), ?) "
                "GROUP BY date ORDER BY date ASC",
                (region_id, region_id, f"-{max(1, int(days))} days"),
            ).fetchall()
    except Exception:
        # 吞的是 sqlite3.Error（表缺失/被写锁住）与 market.db 打不开
        log.exception("读取日成交额序列失败")
        return []

    out: list[tuple[str, float, int]] = [(str(r["date"]), float(r["isk"] or 0.0), int(r["n"] or 0)) for r in rows]
    if len(out) >= 3:
        typical = max(n for _day, _isk, n in out[:-1])
        while len(out) >= 3 and out[-1][2] < 0.5 * typical:
            out.pop()
    return [{"date": day, "isk": isk} for day, isk, _n in out]
