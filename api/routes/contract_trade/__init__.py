"""合同贸易域路由聚合器，统一挂载各业务子路由并保持 URL 契约不变。"""

from __future__ import annotations

from fastapi import APIRouter

from api.events import publish_event

from . import contracts, courier, hauling, liquidation, station_trading, trade_arbitrage, trade_cart
from .contract_queries import (
    _attach_icon_fields,
    _attach_places_and_issuers,
    _blueprint_type_ids,
    _build_contract_where,
    _count_contracts_sql,
    _enrich_contract_rows_multi_region,
    _items_by_contract,
    _query_contract_rows_sql,
    _recipes_for,
    _station_lookup,
)
from .contracts import (
    _CONTRACT_TYPE_ALIASES,
    _VALID_JUMP_MODES,
    _ContractTaskTracker,
    _normalize_contract_type,
    _task_tracker,
    batch_add_contract_items_to_watchlist,
    cancel_contracts_task,
    get_contract_items,
    get_contracts_task_status,
    list_contracts,
    search_contract_regions,
    start_contracts_fetch,
    start_contracts_fill_items,
)
from .schemas import _VALID_SIDES, _icon_url, _resolve_hub_region_id, _table_exists, _validate_side
from .trade_arbitrage import (
    _HUB_BY_RID,
    _SORT_NONE,
    _TRADE_SORT_KEYS,
    _TRADE_SORT_STR_KEYS,
    _parse_group_ids,
    get_trade_market_tree,
    trade_rank,
)
from .trade_cart import (
    _cart,
    _serialize_cart,
    add_trade_cart_item,
    clear_purchased_cart_items,
    delete_trade_cart_item,
    get_trade_cart,
    patch_trade_cart_item,
)

router = APIRouter()
router.include_router(contracts.router)
router.include_router(trade_arbitrage.router)
router.include_router(trade_cart.router)
router.include_router(station_trading.router)
router.include_router(hauling.router)
router.include_router(courier.router)
router.include_router(liquidation.router)

__all__ = [
    "router",
    "publish_event",
    "_HUB_BY_RID",
    "_VALID_SIDES",
    "_VALID_JUMP_MODES",
    "_CONTRACT_TYPE_ALIASES",
    "_TRADE_SORT_STR_KEYS",
    "_TRADE_SORT_KEYS",
    "_SORT_NONE",
    "_icon_url",
    "_resolve_hub_region_id",
    "_normalize_contract_type",
    "_validate_side",
    "_table_exists",
    "_serialize_cart",
    "_ContractTaskTracker",
    "_task_tracker",
    "_build_contract_where",
    "_count_contracts_sql",
    "_query_contract_rows_sql",
    "_items_by_contract",
    "_blueprint_type_ids",
    "_recipes_for",
    "_station_lookup",
    "_attach_places_and_issuers",
    "_attach_icon_fields",
    "_enrich_contract_rows_multi_region",
    "_cart",
    "search_contract_regions",
    "get_contracts_task_status",
    "start_contracts_fetch",
    "start_contracts_fill_items",
    "cancel_contracts_task",
    "batch_add_contract_items_to_watchlist",
    "list_contracts",
    "get_contract_items",
    "get_trade_market_tree",
    "_parse_group_ids",
    "trade_rank",
    "get_trade_cart",
    "add_trade_cart_item",
    "patch_trade_cart_item",
    "delete_trade_cart_item",
    "clear_purchased_cart_items",
]
