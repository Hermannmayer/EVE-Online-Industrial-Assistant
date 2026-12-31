"""user.db v31→v32 迁移：统一多空间市场源注册表 market_sources。"""

from __future__ import annotations

import sqlite3

MARKET_SOURCES_DDL = """
CREATE TABLE IF NOT EXISTS market_sources (
    source_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    short_label TEXT NOT NULL,
    full_name TEXT NOT NULL,
    region_id INTEGER NOT NULL DEFAULT 0,
    solar_system_id INTEGER NOT NULL DEFAULT 0,
    security_status REAL,
    location_id INTEGER NOT NULL DEFAULT 0,
    character_id INTEGER,
    group_tag TEXT NOT NULL DEFAULT '',
    custom_broker_fee_pct REAL,
    is_builtin INTEGER NOT NULL DEFAULT 0,
    is_benchmark INTEGER NOT NULL DEFAULT 0,
    auto_sync INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    etag TEXT NOT NULL DEFAULT '',
    expires_at TEXT NOT NULL DEFAULT '',
    last_sync_at TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT NOT NULL DEFAULT ''
)
"""


def _migrate_user_v31_to_v32(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v31→v32: 新增统一多空间市场源注册表 market_sources。"""
    from services.infra import sqlite_open as _so

    own_conn = conn is None
    c: sqlite3.Connection = _so.open_sqlite(db_path) if conn is None else conn
    try:
        c.execute(MARKET_SOURCES_DDL)
        if own_conn:
            c.commit()
        return "新增统一多空间市场源注册表 market_sources"
    finally:
        if own_conn:
            c.close()
