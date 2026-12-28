"""物品查询域路由共享的常量、图标解析与表存在性检查辅助函数。"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from core.constants import TRADE_HUB_IDS
from core.logger import log
from services.infra.database_manager import get_db

_JITA_RID = int(TRADE_HUB_IDS["Jita"])


def _table_exists(db_key: str, table: str) -> bool:
    """检查指定库中是否存在目标表。"""
    row = get_db().query_one(
        db_key,  # type: ignore[arg-type]
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    )
    return row is not None


_ICON_CACHE_LOCK = threading.Lock()

_ICON_PRESENT_IDS: set[int] = set()

_ICON_CACHE_LOADED_AT = 0.0

_ICON_CACHE_TTL_S = 60.0


def _get_present_icon_ids() -> set[int]:
    """扫描本地图标缓存目录并返回已有 PNG 的 `type_id` 集合（带 60s 内存缓存）。"""
    global _ICON_CACHE_LOADED_AT, _ICON_PRESENT_IDS
    now = time.monotonic()
    if _ICON_CACHE_LOADED_AT > 0 and (now - _ICON_CACHE_LOADED_AT) < _ICON_CACHE_TTL_S:
        return _ICON_PRESENT_IDS
    with _ICON_CACHE_LOCK:
        now = time.monotonic()
        if _ICON_CACHE_LOADED_AT > 0 and (now - _ICON_CACHE_LOADED_AT) < _ICON_CACHE_TTL_S:
            return _ICON_PRESENT_IDS
        from core.paths import icon_cache_dir

        ids: set[int] = set()
        try:
            icon_dir = Path(icon_cache_dir())
            if icon_dir.is_dir():
                for entry in icon_dir.iterdir():
                    if entry.suffix.lower() == ".png" and entry.stem.isdigit():
                        ids.add(int(entry.stem))
            from services.infra.icon_seed_bootstrap import present_dedup_type_ids

            ids.update(present_dedup_type_ids())
        except OSError:
            log.debug("扫描本地图标目录失败", exc_info=True)
        _ICON_PRESENT_IDS = ids
        _ICON_CACHE_LOADED_AT = now
        return _ICON_PRESENT_IDS


def _icon_url(type_id: int) -> str:
    """仅当本地图标文件存在时返回静态图标接口路径，否则返回空串。"""
    tid = int(type_id)
    if tid <= 0:
        return ""
    return f"/api/icons/{tid}.png" if tid in _get_present_icon_ids() else ""
