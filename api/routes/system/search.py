"""通用搜索路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from services.infra.database_manager import get_db

router = APIRouter()


@router.get("/search/systems")
def search_systems(q: str = "", limit: int = 40) -> list[dict[str, Any]]:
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
def search_items(q: str = "", limit: int = 40) -> list[dict[str, Any]]:
    """模糊搜索 reference.db 物品表（中英文名或 type_id）。"""
    kw = q.strip()
    if not kw:
        return []
    if kw.isdigit():
        return [
            dict(r)
            for r in get_db().query_all(
                "ref",
                "SELECT type_id, zh_name, en_name FROM item WHERE type_id = ? LIMIT 1",
                (int(kw),),
            )
        ]
    like = f"%{kw}%"
    return [
        dict(r)
        for r in get_db().query_all(
            "ref",
            "SELECT type_id, zh_name, en_name FROM item WHERE zh_name LIKE ? OR en_name LIKE ? ORDER BY zh_name LIMIT ?",
            (like, like, min(limit, 100)),
        )
    ]
