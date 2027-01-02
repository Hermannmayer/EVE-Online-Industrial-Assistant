"""原图（BPO）NPC 卖家市场分类树与空间站查询路由。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

router = APIRouter()

_DEFAULT_REGION_ID = 10000002


class BpoNpcTreeNode(BaseModel):
    market_group_id: int
    parent_group_id: int | None = None
    name: str
    en_name: str
    count: int
    depth: int
    has_children: bool


class BpoNpcTreeResponse(BaseModel):
    total_bpos: int
    uncategorized_count: int
    nodes: list[BpoNpcTreeNode]


class BpoNpcStationItem(BaseModel):
    station_id: int
    station_name: str
    solar_system_id: int
    solar_system_name: str
    security: float
    security_band: str
    region_id: int
    region_name: str
    corp_id: int
    corp_name: str
    highsec_jumps: int | None = None
    shortest_jumps: int | None = None


class BpoNpcCorpSummary(BaseModel):
    corp_id: int
    corp_name: str
    en_corp_name: str
    station_count: int


class BpoNpcListItem(BaseModel):
    type_id: int
    name: str
    en_name: str
    base_price: float
    corp_count: int
    market_group_id: int | None = None
    owned_in_hangar: bool = False
    icon_url: str


class BpoNpcSellerDetail(BaseModel):
    type_id: int
    name: str
    en_name: str
    base_price: float
    market_group_id: int | None = None
    owned_in_hangar: bool = False
    icon_url: str
    corp_count: int
    total_stations: int
    highsec_stations: int
    corps: list[BpoNpcCorpSummary]
    stations: list[BpoNpcStationItem]


class BpoNpcSellersResponse(BaseModel):
    origin_system_id: int
    origin_system_name: str
    total: int
    items: list[BpoNpcListItem]
    selected: BpoNpcSellerDetail | None = None


@router.get("/bpo-npc-tree", response_model=BpoNpcTreeResponse)
async def query_bpo_npc_tree() -> dict[str, Any]:
    """返回全宇宙 NPC 官售原图（BPO）的 EVE 市场分类树及各节点原图计数。"""
    from services.importers.npc_store_locations import get_bpo_npc_market_tree

    return await asyncio.to_thread(get_bpo_npc_market_tree)


@router.get("/bpo-npc-sellers", response_model=BpoNpcSellersResponse)
async def query_bpo_npc_sellers(
    q: str = Query(default=""),
    type_id: int | None = Query(default=None),
    market_group_id: int | None = Query(default=None),
    corp_id: int | None = Query(default=None),
    hangar_id: int | None = Query(default=None),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    origin_system_id: int | None = Query(default=None),
    highsec_only: bool = Query(default=False),
    sort_by: str = Query(default="price_asc"),
    limit: int = Query(default=2000, ge=1, le=2500),
) -> dict[str, Any]:
    """按市场分类树、关键词、军团或精确 type_id 查询 NPC 官售原图及售卖空间站。"""
    from services.importers.npc_store_locations import search_bpo_npc_sellers

    return await asyncio.to_thread(
        search_bpo_npc_sellers,
        query=q,
        type_id=type_id,
        market_group_id=market_group_id,
        corp_id=corp_id,
        hangar_id=hangar_id,
        region_id=int(region_id),
        origin_system_id=origin_system_id,
        highsec_only=bool(highsec_only),
        sort_by=sort_by,
        limit=int(limit),
    )
