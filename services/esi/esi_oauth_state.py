"""ESI OAuth 运行期表结构就绪缓存与刷新锁状态叶模块（零业务层依赖，供 db_backup 失效回调）。"""

from __future__ import annotations

import threading

ENSURED_GUARD = threading.Lock()
ENSURED_PATHS: set[str] = set()
REFRESH_LOCKS_GUARD = threading.Lock()
REFRESH_LOCKS: dict[int, threading.Lock] = {}


def clear_ensured_paths() -> None:
    """清空已确认建表的数据库路径集合（恢复备份后必须调用）。"""
    ENSURED_PATHS.clear()


__all__ = [
    "ENSURED_GUARD",
    "ENSURED_PATHS",
    "REFRESH_LOCKS",
    "REFRESH_LOCKS_GUARD",
    "clear_ensured_paths",
]
