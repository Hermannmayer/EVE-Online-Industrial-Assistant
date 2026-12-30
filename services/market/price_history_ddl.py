"""price_history 表 DDL 与索引常量叶模块（零业务依赖，供 importer 与查询服务共享）。"""

from __future__ import annotations

PRICE_HISTORY_DDL = """
    CREATE TABLE IF NOT EXISTS price_history (
        type_id INTEGER NOT NULL,
        region_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        average REAL NOT NULL,
        highest REAL NOT NULL DEFAULT 0,
        lowest REAL NOT NULL DEFAULT 0,
        volume INTEGER NOT NULL DEFAULT 0,
        order_count INTEGER NOT NULL DEFAULT 0,
        fetched_at TEXT NOT NULL,
        etag TEXT,
        PRIMARY KEY (type_id, region_id, date)
    )
"""

PRICE_HISTORY_INDEX_DDL = "CREATE INDEX IF NOT EXISTS idx_price_history_region_date ON price_history(region_id, date)"
MARKET_PRICES_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_market_prices_type_region ON market_prices(type_id, region_id)"
)

__all__ = [
    "MARKET_PRICES_INDEX_DDL",
    "PRICE_HISTORY_DDL",
    "PRICE_HISTORY_INDEX_DDL",
]
