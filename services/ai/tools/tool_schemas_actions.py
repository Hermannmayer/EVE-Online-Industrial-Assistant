"""AI 提案与闭环操控工具的 JSON Schema 与 ToolSpec 定义。"""

from __future__ import annotations

from services.ai.tools.app_control_tools import (
    _h_courier_manage_systems,
    _h_courier_recommend_chains,
    _h_courier_scan,
    _h_esi_open_contract,
    _h_esi_open_market,
    _h_esi_set_waypoint,
    _h_sync_trigger,
    _h_ui_navigate,
    _h_ui_select_entity,
)
from services.ai.tools.common import ToolSpec
from services.ai.tools.proposal_tools import (
    _h_plan_propose_build,
    _h_plan_propose_custom,
    _h_plan_propose_delete,
    _h_plan_propose_update,
    _h_purchase_propose,
    _h_trade_propose_cart,
    _h_watchlist_propose,
    _h_watchlist_propose_delete,
    _h_watchlist_propose_update,
)
from services.ai.tools.tool_schemas_core import _HANGAR_PARAM, _REGION_PARAM, _obj

PROPOSAL_TOOLS: dict[str, ToolSpec] = {
    "purchase.propose": ToolSpec(
        name="purchase.propose",
        description="按 BOM 与库存生成采购缺口提案（不可直接应用）。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "runs": {"type": "integer", "minimum": 1, "maximum": 10000},
                "hangar_id": {"type": "integer", "minimum": 1},
            },
            ["type_id", "hangar_id"],
        ),
        handler=_h_purchase_propose,
        sources=("blueprint.db", "user.db.inventory_items"),
    ),
    "watchlist.propose": ToolSpec(
        name="watchlist.propose",
        description="生成加入市场关注列表的提案（不写库，用户勾选后应用）。",
        params=_obj(
            {
                "type_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": 20},
                "region_id": _REGION_PARAM,
                "note": {"type": "string", "maxLength": 200},
                "buy_threshold": {"type": "number", "minimum": 0, "description": "可选买价预警线"},
                "sell_threshold": {"type": "number", "minimum": 0, "description": "可选卖价预警线"},
            },
            ["type_ids"],
        ),
        handler=_h_watchlist_propose,
        sources=("ref.item",),
    ),
    "plan.propose_custom": ToolSpec(
        name="plan.propose_custom",
        description="生成自定义生产计划提案（不写库，用户确认后应用）。",
        params=_obj(
            {
                "items": {"type": "array", "items": {"type": "object"}, "maxItems": 20},
                "hangar_id": _HANGAR_PARAM,
                "title": {"type": "string", "maxLength": 120},
            },
            ["items"],
        ),
        handler=_h_plan_propose_custom,
        sources=("ref.item",),
    ),
    "plan.propose_update": ToolSpec(
        name="plan.propose_update",
        description="生成修改已有生产计划的提案（不写库，用户确认后应用）。",
        params=_obj(
            {
                "updates": {"type": "array", "items": {"type": "object"}, "maxItems": 20},
                "title": {"type": "string", "maxLength": 120},
            },
            ["updates"],
        ),
        handler=_h_plan_propose_update,
        sources=("user.db.production_plans",),
    ),
    "watchlist.propose_update": ToolSpec(
        name="watchlist.propose_update",
        description="生成修改市场关注阈值/备注的提案（不写库，用户确认后应用）。",
        params=_obj(
            {
                "updates": {"type": "array", "items": {"type": "object"}, "maxItems": 20},
                "title": {"type": "string", "maxLength": 120},
            },
            ["updates"],
        ),
        handler=_h_watchlist_propose_update,
        sources=("user.db.watchlist_items",),
    ),
    "trade.propose_cart": ToolSpec(
        name="trade.propose_cart",
        description="生成加入跨区搬砖购物车的提案（不写库，用户确认后应用）。",
        params=_obj(
            {
                "items": {"type": "array", "items": {"type": "object"}, "maxItems": 20},
                "title": {"type": "string", "maxLength": 120},
            },
            ["items"],
        ),
        handler=_h_trade_propose_cart,
        sources=("ref.item", "mkt.market_prices"),
    ),
}

LEGACY_ACTION_TOOLS: dict[str, ToolSpec] = {
    "plan.propose_build": ToolSpec(
        name="plan.propose_build",
        description="生成加入生产计划的提案（兼容旧名）。",
        params=_obj(
            {"hangar_id": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}},
            ["hangar_id"],
        ),
        handler=_h_plan_propose_build,
        sources=("user.db.inventory_items", "user.db.user_blueprints", "blueprint.db"),
    ),
}

#: 闭环操控与高危提案工具（不计入 `TOOLS` 以保持既有 38 工具注册表契约；在线对话通过 `include_actions=True` 暴露给模型）。
ACTION_TOOLS: dict[str, ToolSpec] = {
    "ui.navigate": ToolSpec(
        name="ui.navigate",
        description="控制前端切换页面（query/estimate/industry/trade/watchlist/contract/storage），可选附带 search 或 filters。",
        params=_obj(
            {
                "page": {
                    "type": "string",
                    "enum": ["query", "estimate", "industry", "trade", "watchlist", "contract", "storage"],
                },
                "search": {"type": "string", "maxLength": 120},
                "filters": {"type": "object"},
            },
            ["page"],
        ),
        handler=_h_ui_navigate,
        sources=("ui",),
    ),
    "ui.select_entity": ToolSpec(
        name="ui.select_entity",
        description="在界面中高亮或选中指定实体（type_id / contract_id / plan_id），可配合 page 同步切页。",
        params=_obj(
            {
                "entity_type": {"type": "string", "enum": ["type_id", "contract_id", "plan_id"]},
                "entity_id": {"type": "integer", "minimum": 1},
                "type_id": {"type": "integer", "minimum": 1},
                "contract_id": {"type": "integer", "minimum": 1},
                "plan_id": {"type": "integer", "minimum": 1},
                "page": {
                    "type": "string",
                    "enum": ["query", "estimate", "industry", "trade", "watchlist", "contract", "storage"],
                },
            }
        ),
        handler=_h_ui_select_entity,
        sources=("ui",),
    ),
    "sync.trigger": ToolSpec(
        name="sync.trigger",
        description="触发指定数据领域同步（prices/contracts/system_kills/character_esi/industry/history/lp_store/stale）。",
        params=_obj(
            {
                "domain": {
                    "type": "string",
                    "enum": [
                        "prices",
                        "contracts",
                        "system_kills",
                        "character_esi",
                        "industry",
                        "history",
                        "lp_store",
                        "stale",
                    ],
                },
                "domains": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": [
                            "prices",
                            "contracts",
                            "system_kills",
                            "character_esi",
                            "industry",
                            "history",
                            "lp_store",
                            "stale",
                        ],
                    },
                    "maxItems": 8,
                },
                "force": {"type": "boolean"},
                "region_id": _REGION_PARAM,
            }
        ),
        handler=_h_sync_trigger,
        sources=("data_sync_service",),
    ),
    "courier.scan": ToolSpec(
        name="courier.scan",
        description="秒读本地公开快递合同快照，支持按星域、体积、押金、最低奖励、每跳收益与路由模式筛选。",
        params=_obj(
            {
                "region_id": _REGION_PARAM,
                "region_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": 10},
                "npc_only": {"type": "boolean"},
                "highsec_only": {"type": "boolean"},
                "route_mode": {"type": "string", "enum": ["highsec", "safe_shortcut", "shortest"]},
                "start_system_id": {"type": "integer", "minimum": 0},
                "dest_system_id": {"type": "integer", "minimum": 0},
                "max_volume_m3": {"type": "number", "minimum": 0},
                "max_collateral_isk": {"type": "number", "minimum": 0},
                "min_reward_isk": {"type": "number", "minimum": 0},
                "min_isk_per_jump": {"type": "number", "minimum": 0},
                "sort_by": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            }
        ),
        handler=_h_courier_scan,
        max_rows=100,
        sources=("mkt.public_contracts",),
    ),
    "courier.recommend_chains": ToolSpec(
        name="courier.recommend_chains",
        description="智能推荐顺路/返程/沿途拼单快递链路，支持锁定主单 anchor_contract_id 与策略 strategy。",
        params=_obj(
            {
                "region_id": _REGION_PARAM,
                "start_system_id": {"type": "integer", "minimum": 1},
                "dest_system_id": {"type": "integer", "minimum": 0},
                "ship_capacity_m3": {"type": "number", "minimum": 1},
                "max_collateral_isk": {"type": "number", "minimum": 1},
                "route_mode": {"type": "string", "enum": ["highsec", "safe_shortcut", "shortest"]},
                "npc_only": {"type": "boolean"},
                "anchor_contract_id": {"type": "integer", "minimum": 1},
                "max_chains": {"type": "integer", "minimum": 1, "maximum": 10},
                "max_contracts_per_chain": {"type": "integer", "minimum": 1, "maximum": 10},
                "strategy": {"type": "string", "enum": ["balanced", "corridor", "roundtrip", "quick"]},
            }
        ),
        handler=_h_courier_recommend_chains,
        sources=("mkt.public_contracts", "logistics"),
    ),
    "courier.manage_systems": ToolSpec(
        name="courier.manage_systems",
        description="生成增删快递避险黑名单/安全白名单星系的提案（不直接写库，用户确认或低危自动执行）。",
        params=_obj(
            {
                "list_type": {"type": "string", "enum": ["blacklist", "whitelist"]},
                "action": {"type": "string", "enum": ["add", "remove"]},
                "systems": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
                "system_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": 30},
                "title": {"type": "string", "maxLength": 120},
            },
            ["list_type", "action"],
        ),
        handler=_h_courier_manage_systems,
        sources=("ref.solar_system",),
    ),
    "esi.set_waypoint": ToolSpec(
        name="esi.set_waypoint",
        description="调用 ESI 为已授权角色设置 EVE 游戏内自动驾驶航点（需 esi-ui.write_waypoint.v1 权限）。",
        params=_obj(
            {
                "destination_id": {"type": "integer", "minimum": 1},
                "char_name": {"type": "string", "maxLength": 80},
                "add_to_beginning": {"type": "boolean"},
                "clear_other_waypoints": {"type": "boolean"},
            },
            ["destination_id"],
        ),
        handler=_h_esi_set_waypoint,
        sources=("esi_oauth_service",),
    ),
    "esi.open_contract": ToolSpec(
        name="esi.open_contract",
        description="调用 ESI 在 EVE 游戏客户端打开指定合同窗口（需 esi-ui.open_window.v1 权限）。",
        params=_obj(
            {
                "contract_id": {"type": "integer", "minimum": 1},
                "char_name": {"type": "string", "maxLength": 80},
            },
            ["contract_id"],
        ),
        handler=_h_esi_open_contract,
        sources=("esi_oauth_service",),
    ),
    "esi.open_market": ToolSpec(
        name="esi.open_market",
        description="调用 ESI 在 EVE 游戏客户端打开指定物品市场窗口（需 esi-ui.open_window.v1 权限）。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "char_name": {"type": "string", "maxLength": 80},
            },
            ["type_id"],
        ),
        handler=_h_esi_open_market,
        sources=("esi_oauth_service",),
    ),
    "plan.propose_delete": ToolSpec(
        name="plan.propose_delete",
        description="生成删除生产计划的高危强确认提案（绝不自动执行，必须由用户点击确认）。",
        params=_obj(
            {
                "plan_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": 20},
                "title": {"type": "string", "maxLength": 120},
            },
            ["plan_ids"],
        ),
        handler=_h_plan_propose_delete,
        sources=("user.db.production_plans",),
    ),
    "watchlist.propose_delete": ToolSpec(
        name="watchlist.propose_delete",
        description="生成移除市场关注条目的高危强确认提案（绝不自动执行，必须由用户点击确认）。",
        params=_obj(
            {
                "ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": 20},
                "items": {"type": "array", "items": {"type": "object"}, "maxItems": 20},
                "title": {"type": "string", "maxLength": 120},
            }
        ),
        handler=_h_watchlist_propose_delete,
        sources=("user.db.watchlist_items",),
    ),
}
