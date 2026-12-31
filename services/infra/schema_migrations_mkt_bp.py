"""mkt 与 bp 库的 schema 迁移函数与相关表结构 DDL 常量。"""

import sqlite3

_MKT_V6_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS market_index_daily (
    type_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    price REAL NOT NULL,
    volume INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (type_id, region_id, date)
);
CREATE INDEX IF NOT EXISTS idx_market_index_daily_region_date
    ON market_index_daily(region_id, date);
CREATE TABLE IF NOT EXISTS ai_brief_cache (
    scope TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _migrate_mkt_v1_to_v2(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v1→v2: market_prices 新增 adjusted_price 列。"""
    from services.infra import sqlite_open as _so

    with _so.with_conn(db_path, conn) as (c, own_conn):
        if not _so.table_exists(c, "market_prices"):
            return "market_prices 表不存在，跳过"
        net = _so.add_columns(db_path, "market_prices", [("adjusted_price", "REAL DEFAULT 0.0")], conn=c)
        if own_conn:
            c.commit()
        return f"新增 adjusted_price 列 (新增 {net} 列)"


def _migrate_mkt_v2_to_v3(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v2→v3: market_prices(fetch_time) 索引 — 加速 MAX(fetch_time) 与按时间过滤（主线程查询）"""
    from services.infra import sqlite_open as _so

    with _so.with_conn(db_path, conn) as (c, own_conn):
        if not _so.table_exists(c, "market_prices"):
            return "market_prices 表不存在，跳过"
        c.execute("CREATE INDEX IF NOT EXISTS idx_market_prices_fetch_time ON market_prices(fetch_time)")
        if own_conn:
            c.commit()
        return "新增 market_prices(fetch_time) 索引"


def _migrate_mkt_v3_to_v4(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v3→v4: 为 market_volume_snapshots 收集统计信息（挂单变化聚合查询的规划器输入）。

    **刻意不建 `(region_id, date)` 索引** —— 2026-09-26 在真实 63.8 万行库上实测：
    加了那个索引，SQLite 改用 region_id 单列去探，丢掉 join 侧
    `(type_id, region_id, date)` 主键的精确定位，查询从 **168 ms 变成 5760 ms（34× 慢）**；
    而 `ANALYZE` 之后规划器改用主键跳扫（`ANY(type_id) AND region_id=? AND date>?`），
    查询 **153 ms** —— 既不盲扫，也不比基线慢。索引在这里是负收益，见 AUDIT-20260926.md 的 P2-2。
    """
    from services.infra import sqlite_open as _so

    own_conn = conn is None
    c: sqlite3.Connection = _so.open_sqlite(db_path) if conn is None else conn
    try:
        if not _so.table_exists(c, "market_volume_snapshots"):
            return "market_volume_snapshots 表不存在，跳过"
        c.execute("ANALYZE market_volume_snapshots")  # 实测 132 ms / 638,837 行
        if own_conn:
            c.commit()
        return "已收集 market_volume_snapshots 统计信息（挂单变化聚合走主键跳扫）"
    finally:
        if own_conn:
            c.close()


def _migrate_mkt_v4_to_v5(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v4→v5: 新增 market_prices(region_id, type_id) 复合索引以加速按星域过滤的价格查询。"""
    from services.infra import sqlite_open as _so

    own_conn = conn is None
    c: sqlite3.Connection = _so.open_sqlite(db_path) if conn is None else conn
    try:
        if not _so.table_exists(c, "market_prices"):
            return "market_prices 表不存在，跳过"
        c.execute("CREATE INDEX IF NOT EXISTS idx_market_prices_region_type ON market_prices(region_id, type_id)")
        if own_conn:
            c.commit()
        return "新增 market_prices(region_id, type_id) 索引"
    finally:
        if own_conn:
            c.close()


def _migrate_mkt_v5_to_v6(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v5→v6: 收口 market_index_daily 物化表及索引、price_history(region_id, date) 索引与 ai_brief_cache。"""
    from services.infra import sqlite_open as _so

    own_conn = conn is None
    c: sqlite3.Connection = _so.open_sqlite(db_path) if conn is None else conn
    try:
        _so.exec_statements(c, _MKT_V6_TABLES_SQL)
        idx_note = ""
        if _so.table_exists(c, "price_history"):
            c.execute("CREATE INDEX IF NOT EXISTS idx_price_history_region_date ON price_history(region_id, date)")
            idx_note = " + price_history(region_id, date) 索引"
        if own_conn:
            c.commit()
        return f"新增 market_index_daily / ai_brief_cache 表{idx_note}"
    finally:
        if own_conn:
            c.close()


SOURCE_MARKET_PRICES_DDL = """
CREATE TABLE IF NOT EXISTS source_market_prices (
    source_id TEXT NOT NULL,
    type_id INTEGER NOT NULL,
    buy_price REAL NOT NULL DEFAULT 0,
    sell_price REAL NOT NULL DEFAULT 0,
    buy_volume INTEGER NOT NULL DEFAULT 0,
    sell_volume INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (source_id, type_id)
)
"""


def _migrate_mkt_v6_to_v7(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v6→v7: 新增统一多空间市场源聚合摘要表 source_market_prices。"""
    from services.infra import sqlite_open as _so

    own_conn = conn is None
    c: sqlite3.Connection = _so.open_sqlite(db_path) if conn is None else conn
    try:
        c.execute(SOURCE_MARKET_PRICES_DDL)
        if own_conn:
            c.commit()
        return "新增 source_market_prices 聚合摘要表"
    finally:
        if own_conn:
            c.close()


def _migrate_bp_v1_to_v2(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v1→v2: blueprint_materials 新增 wastefactor 列"""
    from services.infra import sqlite_open as _so

    own_conn = conn is None
    c: sqlite3.Connection = _so.open_sqlite(db_path) if conn is None else conn
    try:
        if not _so.table_exists(c, "blueprint_materials"):
            return "blueprint_materials 表不存在，跳过"
        c.execute("ALTER TABLE blueprint_materials ADD COLUMN wastefactor INTEGER DEFAULT 10")
        if own_conn:
            c.commit()
        return "新增 wastefactor 列"
    except sqlite3.OperationalError as e:
        if "duplicate" in str(e).lower():
            return "wastefactor 列已存在（跳过）"
        raise
    finally:
        if own_conn:
            c.close()


def _migrate_bp_v2_to_v3(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v2→v3: 蓝图表查找索引（实测逐件研究成本 3.92ms → 0.10ms）"""
    from services.infra import sqlite_open as _so
    from services.storage.blueprint_reader import blueprint_index_sql

    own_conn = conn is None
    c: sqlite3.Connection = _so.open_sqlite(db_path) if conn is None else conn
    try:
        if not _so.table_exists(c, "blueprint_materials"):
            return "蓝图表不存在，跳过"
        for sql in blueprint_index_sql():
            c.execute(sql)
        if own_conn:
            c.commit()
        return "蓝图查找索引已就绪"
    finally:
        if own_conn:
            c.close()
