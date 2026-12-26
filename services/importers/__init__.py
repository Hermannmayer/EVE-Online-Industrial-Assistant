"""数据下载器统一包 — 网络→落库。

市场价格 / 工业成本指数 / 合同 / 物品 / 蓝图 / 图标 / 植入体 / 改装件 / SDE。
下载进度/限流/重试策略共用（见 services.esi.client.APIClient 与 db_locks）。
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "getblueprints",
    "getcontracts",
    "geticon",
    "getimplantdata",
    "getindustry",
    "getitems",
    "getprices",
    "getrigdata",
    "sde_cache",
    "sde_loader",
]

_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals().keys(), *_LAZY_SUBMODULES})
