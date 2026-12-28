"""通用搜索路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from services.infra import name_resolver
from services.infra.database_manager import get_db

router = APIRouter()


@router.get("/search/systems")
def search_systems(q: str = "", limit: int = Query(default=40, ge=1, le=2000)) -> list[dict[str, Any]]:
    """模糊搜索 reference.db 星系表。"""
    kw = q.strip()
    if not kw:
        return [
            dict(r)
            for r in get_db().query_all(
                "ref",
                "SELECT solar_system_id, solar_system_name AS name, security FROM solar_system ORDER BY solar_system_name LIMIT ?",
                (min(limit, 100),),
            )
        ]
    like = f"%{kw}%"
    return [
        dict(r)
        for r in get_db().query_all(
            "ref",
            "SELECT solar_system_id, solar_system_name AS name, security FROM solar_system WHERE solar_system_name LIKE ? ORDER BY solar_system_name LIMIT ?",
            (like, min(limit, 100)),
        )
    ]


@router.get("/search/items")
def search_items(q: str = "", limit: int = Query(default=40, ge=1, le=2000)) -> list[dict[str, Any]]:
    """模糊搜索 reference.db 物品表（中英文名或 type_id）。"""
    kw = q.strip()
    if not kw:
        return []
    if kw.isascii() and kw.isdigit() and len(kw) <= 18:
        type_id_val = int(kw)
        if 0 < type_id_val <= 2**63 - 1:
            return [
                name_resolver.localize_item_row(dict(r))
                for r in get_db().query_all(
                    "ref",
                    "SELECT type_id, zh_name, en_name FROM item WHERE type_id = ? LIMIT 1",
                    (type_id_val,),
                )
            ]
    like = f"%{kw}%"
    name_order = (
        "COALESCE(NULLIF(en_name, ''), zh_name)" if name_resolver.current_item_language() == "en-US" else "zh_name"
    )
    return [
        name_resolver.localize_item_row(dict(r))
        for r in get_db().query_all(
            "ref",
            "SELECT type_id, zh_name, en_name FROM item WHERE zh_name LIKE ? OR en_name LIKE ? "
            f"ORDER BY {name_order} LIMIT ?",
            (like, like, min(limit, 100)),
        )
    ]
