"""统一多空间市场源（MarketSource）REST API：CRUD、SDE 搜索、角色堡垒发现与单源刷新。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from services.infra import user_settings
from services.market import market_source_registry as registry
from services.market.market_source_sync import sync_market_source_async

router = APIRouter()


@router.get("")
async def api_list_market_sources(include_disabled: bool = Query(default=True)) -> dict[str, Any]:
    """列出全部已注册市场源（自动确保五大交易中心预设源已播种），并返回全局默认市场源。"""
    items = await asyncio.to_thread(registry.list_sources, include_disabled=include_disabled)
    default_source = await asyncio.to_thread(user_settings.get_default_market_source)
    return {
        "items": items,
        "benchmark_source_id": registry.BENCHMARK_SOURCE_ID,
        "default_source": default_source,
    }


@router.patch("/default")
async def api_set_default_market_source(payload: dict[str, Any]) -> dict[str, Any]:
    """设置全局默认市场源（内置五大星域存短名如 'Jita'，自定义源存 source_id）。"""
    raw = str(payload.get("source_id") or payload.get("default_source") or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="source_id is required")
    saved = await asyncio.to_thread(user_settings.set_default_market_source, raw)
    return {"ok": True, "default_source": saved}


@router.get("/search-sde")
async def api_search_sde_locations(
    q: str = Query(default="", description="星域或 NPC 空间站名称/ID"),
    limit: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    """从本地 SDE 搜索星域与 NPC 空间站。"""
    items = await asyncio.to_thread(registry.search_sde_locations, q, limit)
    return {"items": items}


@router.get("/discover-structures")
async def api_discover_structures(character_id: int | None = Query(default=None)) -> dict[str, Any]:
    """从本地角色挂单记录中自动发现玩家堡垒 ID。"""
    items = await asyncio.to_thread(registry.discover_character_structures, character_id)
    return {"items": items}


@router.post("")
async def api_create_market_source(payload: dict[str, Any]) -> dict[str, Any]:
    """新增自定义市场源（region / npc_station / structure）。"""
    try:
        item = await asyncio.to_thread(registry.create_source, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "item": item}


@router.patch("/{source_id:path}")
async def api_update_market_source(source_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """更新指定市场源配置（别名、绑定角色、自定义中介费、自动同步开关等）。"""
    try:
        item = await asyncio.to_thread(registry.update_source, source_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "item": item}


@router.post("/{source_id:path}/sync")
async def api_sync_market_source(source_id: str, force: bool = Query(default=True)) -> dict[str, Any]:
    """立即同步单个自定义市场源（含 403/404 熔断与 ETag 304 跳过）。"""
    return await sync_market_source_async(source_id, force=force)


@router.delete("/{source_id:path}")
async def api_delete_market_source(source_id: str) -> dict[str, Any]:
    """删除自定义市场源并清理对应聚合价格。"""
    try:
        return await asyncio.to_thread(registry.delete_source, source_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
