"""市场价格抓取共享常量叶模块（零业务层循环依赖，供 getprices 子模块共享）。"""

from __future__ import annotations

from core.constants import TRADE_HUB_IDS
from core.paths import market_db_path

DATABASE_PATH = market_db_path()
_INITIAL_DATABASE_PATH = DATABASE_PATH


def get_market_db_path() -> str:
    """动态解析市场库路径，同时兼容测试对 DATABASE_PATH 的 monkeypatch。"""
    return DATABASE_PATH if DATABASE_PATH != _INITIAL_DATABASE_PATH else market_db_path()


ESI_BASE_URL = "https://esi.evetech.net/latest"
TRADE_REGIONS = list(TRADE_HUB_IDS.items())

PLEX_TYPE_ID = 44992
PLEX_REGION_ID = 19000001
HISTORY_KEEP_DAYS = 35
_HISTORY_BATCH = 100
HISTORY_REGION_ID = TRADE_HUB_IDS["Jita"]
_PAGE_CACHE_TTL_SECONDS = 1800

EVEREF_HISTORY_URL = "https://data.everef.net/market-history/{year}/market-history-{date}.csv.bz2"
EVEREF_USER_AGENT = "EVE-Online-Industrial-Assistant/1.0"
SKILL_EXTRACTOR_TYPE_ID = 40519
SKILL_INJECTOR_TYPE_ID = 40520
SMALL_INJECTOR_TYPE_ID = 45635
ALPHA_INJECTOR_TYPE_ID = 46375
_CORE_POOL_LIMIT = 300

__all__ = [
    "ALPHA_INJECTOR_TYPE_ID",
    "DATABASE_PATH",
    "ESI_BASE_URL",
    "EVEREF_HISTORY_URL",
    "EVEREF_USER_AGENT",
    "HISTORY_KEEP_DAYS",
    "HISTORY_REGION_ID",
    "PLEX_REGION_ID",
    "PLEX_TYPE_ID",
    "SKILL_EXTRACTOR_TYPE_ID",
    "SKILL_INJECTOR_TYPE_ID",
    "SMALL_INJECTOR_TYPE_ID",
    "TRADE_REGIONS",
    "_CORE_POOL_LIMIT",
    "_HISTORY_BATCH",
    "_PAGE_CACHE_TTL_SECONDS",
    "get_market_db_path",
]
