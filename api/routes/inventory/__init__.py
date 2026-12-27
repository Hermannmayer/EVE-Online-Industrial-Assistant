"""机库库存与蓝图库路由聚合器，统一挂载各业务子路由并保持 URL 契约不变。"""

from fastapi import APIRouter

from . import assets, blueprints, esi_sync, hangars, imports
from .assets import (
    batch_delete_inventory_items,
    batch_move_inventory_items,
    batch_update_cost_price,
    delete_inventory_item,
    list_inventory_items,
    patch_inventory_item,
    upsert_inventory_item,
)
from .blueprints import (
    add_blueprints_to_plan,
    apply_blueprint_import,
    auto_fill_blueprint_cost,
    batch_delete_blueprints,
    batch_move_blueprints,
    batch_update_blueprints,
    create_inventory_blueprint,
    delete_inventory_blueprint,
    list_blueprint_categories,
    list_inventory_blueprints,
    patch_inventory_blueprint,
    preview_blueprint_import,
)
from .esi_sync import apply_esi_inventory, preview_esi_inventory
from .hangars import get_hangar_stock, list_hangars
from .imports import (
    apply_inventory_import,
    apply_wallet_import,
    preview_inventory_import,
    preview_wallet_import,
)

router = APIRouter()
router.include_router(hangars.router)
router.include_router(assets.router)
router.include_router(imports.router)
router.include_router(blueprints.router)
router.include_router(esi_sync.router)

__all__ = [
    "add_blueprints_to_plan",
    "apply_blueprint_import",
    "apply_esi_inventory",
    "apply_inventory_import",
    "apply_wallet_import",
    "assets",
    "auto_fill_blueprint_cost",
    "batch_delete_blueprints",
    "batch_delete_inventory_items",
    "batch_move_blueprints",
    "batch_move_inventory_items",
    "batch_update_blueprints",
    "batch_update_cost_price",
    "blueprints",
    "create_inventory_blueprint",
    "delete_inventory_blueprint",
    "delete_inventory_item",
    "esi_sync",
    "get_hangar_stock",
    "hangars",
    "imports",
    "list_blueprint_categories",
    "list_hangars",
    "list_inventory_blueprints",
    "list_inventory_items",
    "patch_inventory_blueprint",
    "patch_inventory_item",
    "preview_blueprint_import",
    "preview_esi_inventory",
    "preview_inventory_import",
    "preview_wallet_import",
    "router",
    "upsert_inventory_item",
]
