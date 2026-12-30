"""公共合同子路由共享常量、缓存失效与合同类型校验叶模块（消除 contracts 互导环）。"""

from __future__ import annotations

import threading
from typing import Any

from fastapi import HTTPException

from .._i18n_text import text as t

_CONTRACT_TYPE_ALIASES = {
    "auction": "auction",
    "exchange": "item_exchange",
    "item_exchange": "item_exchange",
    "courier": "courier",
}

_LIST_CACHE_TTL_S = 120.0
_LIST_CACHE_MAX = 64
_LIST_CACHE_LOCK = threading.RLock()
_LIST_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_LIST_CACHE_GEN = 0


def _normalize_contract_type(contract_type: str) -> str:
    """将合同类型别名规整为标准值；不支持的类型抛出 400。"""
    key = contract_type.strip().lower()
    if key in _CONTRACT_TYPE_ALIASES:
        return _CONTRACT_TYPE_ALIASES[key]
    raise HTTPException(
        status_code=400,
        detail=t(f"不支持的合同类型: {contract_type}", f"Unsupported contract type: {contract_type}"),
    )


def _invalidate_contract_cache() -> None:
    """清理合同列表内存缓存并递增代际计数。"""
    global _LIST_CACHE_GEN
    with _LIST_CACHE_LOCK:
        _LIST_CACHE.clear()
        _LIST_CACHE_GEN += 1


__all__ = [
    "_CONTRACT_TYPE_ALIASES",
    "_LIST_CACHE",
    "_LIST_CACHE_GEN",
    "_LIST_CACHE_LOCK",
    "_LIST_CACHE_MAX",
    "_LIST_CACHE_TTL_S",
    "_invalidate_contract_cache",
    "_normalize_contract_type",
]
