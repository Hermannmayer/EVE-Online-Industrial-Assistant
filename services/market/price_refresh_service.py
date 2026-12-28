"""定向价格刷新服务 — 缓存检查与价格落库。"""

from __future__ import annotations

from datetime import UTC, datetime

import aiosqlite

from core.paths import market_db_path
from core.sql_utils import SQLITE_IN_CHUNK, chunked, in_placeholders
from services.infra.db_locks import get_db_write_lock

MKT_DB: str | None = None
CACHE_TTL_SECONDS = 300


def _resolve_mkt_db() -> str:
    return MKT_DB or market_db_path()


def _parse_fetch_time_utc(ft_str: str) -> datetime | None:
    raw = str(ft_str or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


async def check_stale_type_ids(type_ids: set[int], region_id: int = 10000002) -> set[int]:
    """返回需要刷新的 type_id（无数据或超过 TTL）。"""
    if not type_ids:
        return set()
    stale: set[int] = set()
    rows: list[tuple[int, str]] = []
    async with aiosqlite.connect(_resolve_mkt_db()) as db:
        for batch in chunked(type_ids, SQLITE_IN_CHUNK):
            ph = in_placeholders(len(batch))
            cursor = await db.execute(
                f"SELECT type_id, fetch_time FROM market_prices WHERE type_id IN ({ph}) AND region_id=?",
                [*batch, region_id],
            )
            rows.extend((int(r[0]), str(r[1])) for r in await cursor.fetchall())
    fetched = {r[0] for r in rows}
    stale.update(type_ids - fetched)
    now = datetime.now(UTC)
    for tid, ft_str in rows:
        ft = _parse_fetch_time_utc(ft_str)
        if ft is None or (now - ft).total_seconds() > CACHE_TTL_SECONDS:
            stale.add(tid)
    return stale


async def save_refreshed_prices(type_orders: dict[int, dict], region_id: int = 10000002) -> int:
    """把拉取到的价格写入 market_prices，保留 adjusted_price。返回写入条数。"""
    count = 0
    async with get_db_write_lock("market"):
        async with aiosqlite.connect(_resolve_mkt_db()) as db:
            for tid, p in type_orders.items():
                cur = await db.execute(
                    """UPDATE market_prices
                       SET buy_price=?, sell_price=?, buy_volume=?, sell_volume=?,
                           fetch_time=datetime('now')
                       WHERE type_id=? AND region_id=?""",
                    (
                        p["buy_price"],
                        p["sell_price"],
                        int(p["buy_volume"]),
                        int(p["sell_volume"]),
                        tid,
                        region_id,
                    ),
                )
                if cur.rowcount == 0:
                    await db.execute(
                        """INSERT INTO market_prices
                           (type_id, region_id, buy_price, sell_price, adjusted_price,
                            buy_volume, sell_volume, fetch_time)
                           VALUES (?, ?, ?, ?, 0.0, ?, ?, datetime('now'))""",
                        (
                            tid,
                            region_id,
                            p["buy_price"],
                            p["sell_price"],
                            int(p["buy_volume"]),
                            int(p["sell_volume"]),
                        ),
                    )
                count += 1
            await db.commit()
    if count > 0:
        from core.container import get_container
        from services.market.scoring_service import invalidate_cache

        invalidate_cache()
        get_container().scoring_service().invalidate_cache()
    return count
