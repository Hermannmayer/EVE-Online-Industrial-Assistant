"""合同与贸易路由共享的常量与跨路由 helper。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import HTTPException

from core.constants import TRADE_HUB_IDS
from services.infra.database_manager import get_db

from .._i18n_text import text as t

_VALID_SIDES = frozenset({"sell", "buy"})


def _icon_url(type_id: Any) -> str:
    tid = int(type_id or 0)
    return f"/api/icons/{tid}.png" if tid > 0 else ""


def _resolve_hub_region_id(region: str | int | None) -> int:
    if isinstance(region, int):
        return region if region > 0 else int(TRADE_HUB_IDS["Jita"])
    text = str(region or "").strip()
    if text in TRADE_HUB_IDS:
        return int(TRADE_HUB_IDS[text])
    if text.isdigit():
        return int(text)
    return int(TRADE_HUB_IDS["Jita"])


def _validate_side(side: str, param_name: str) -> str:
    val = side.strip().lower()
    if val not in _VALID_SIDES:
        raise HTTPException(
            status_code=400,
            detail=t(f"{param_name} 仅支持 sell 或 buy", f"{param_name} only supports sell or buy"),
        )
    return val


def _table_exists(alias: Literal["ref", "mkt", "user", "bp"], table_name: str) -> bool:
    return (
        get_db().query_one(
            alias,
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        )
        is not None
    )
