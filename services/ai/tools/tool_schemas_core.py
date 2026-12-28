"""AI 只读工具的 JSON Schema 与 ToolSpec 定义。"""

from __future__ import annotations

from typing import Any

from core.constants import PLAN_ACTIVE_STATUSES, PLAN_TERMINAL_STATUSES
from services.ai.tools.common import ToolSpec
from services.ai.tools.industry_tools import (
    _h_analytics_startable_or_propose,
    _h_contract_inspect,
    _h_contract_list,
    _h_estimate_analyze,
    _h_inventory_appraise,
    _h_market_pulse,
    _h_market_snapshot,
    _h_plan_gantt,
    _h_plan_list_unified,
    _h_plan_metrics,
    _h_plan_readiness,
    _h_plan_simulate,
    _h_procurement_aggregate,
    _h_refining_eval,
    _h_research_cost,
    _h_research_eval,
    _h_research_roi,
    _h_trade_batch_plan,
)
from services.ai.tools.inventory_tools import (
    _h_analytics_appraise,
    _h_analytics_blueprints,
    _h_analytics_investment,
    _h_blueprint_materials,
    _h_blueprint_owned,
    _h_bom_expand,
    _h_character_capacity,
    _h_inventory_cost_map,
    _h_inventory_hangars,
    _h_inventory_stock,
    _h_inventory_summary,
    _h_item_search,
    _h_orders_open,
)
from services.ai.tools.market_tools import (
    _h_esi_sync_status,
    _h_market_advice,
    _h_market_analyze,
    _h_market_chain,
    _h_market_history,
    _h_market_industry_chain,
    _h_market_lp_rates,
    _h_market_movers,
    _h_market_orders_live,
    _h_market_price,
    _h_market_pulse_overview,
    _h_trade_arbitrage,
    _h_watchlist_list,
)

_HANGAR_PARAM = {"type": "integer", "description": "机库 id，缺省=全部", "minimum": 1}
_REGION_PARAM = {"type": "integer", "description": f"星域 id，缺省={10000002}", "minimum": 1}


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}


CORE_READ_TOOLS: dict[str, ToolSpec] = {
    "inventory.appraise": ToolSpec(
        name="inventory.appraise",
        description="库存盘点与估值：总值、死钱占比、成本倒挂、分类占比；group_by_hangar=true 按机库拆分。",
        params=_obj({"hangar_id": _HANGAR_PARAM, "group_by_hangar": {"type": "boolean"}}),
        handler=_h_inventory_appraise,
        sources=("user.db.inventory_items", "mkt.market_prices", "ref.item"),
    ),
    "inventory.stock": ToolSpec(
        name="inventory.stock",
        description="某机库库存清单（type_id/名称/数量，按数量降序）。默认返回 60 条，可传 limit 最高 200。",
        params=_obj(
            {
                "hangar_id": {"type": "integer", "minimum": 1},
                "type_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": 200},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200},
            },
            ["hangar_id"],
        ),
        handler=_h_inventory_stock,
        max_rows=60,
        sources=("user.db.inventory_items",),
    ),
    "inventory.cost_map": ToolSpec(
        name="inventory.cost_map",
        description="某机库各物品入库成本价。",
        params=_obj({"hangar_id": {"type": "integer", "minimum": 1}}, ["hangar_id"]),
        handler=_h_inventory_cost_map,
        sources=("user.db.inventory_items",),
    ),
    "inventory.hangars": ToolSpec(
        name="inventory.hangars",
        description="列出所有机库配置（id、名称、星系、设施、税率、改件）。",
        params=_obj({}),
        handler=_h_inventory_hangars,
        sources=("user.db.hangars",),
    ),
    "blueprint.owned": ToolSpec(
        name="blueprint.owned",
        description="用户拥有的蓝图（BPO/BPC、ME/TE、runs、所在机库），支持按关键词 query、is_bpo、me_min 筛选与分页 limit/offset。",
        params=_obj(
            {
                "hangar_id": _HANGAR_PARAM,
                "is_bpo": {"type": "boolean"},
                "me_min": {"type": "integer", "minimum": 0, "maximum": 10},
                "query": {"type": "string", "maxLength": 120},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500},
                "offset": {"type": "integer", "minimum": 0},
            }
        ),
        handler=_h_blueprint_owned,
        max_rows=500,
        sources=("user.db.user_blueprints",),
    ),
    "blueprint.materials": ToolSpec(
        name="blueprint.materials",
        description="蓝图材料清单（单次运行；传 hangar_id 标注库存与缺口）。",
        params=_obj(
            {
                "blueprint_type_id": {"type": "integer", "minimum": 1},
                "activity": {
                    "type": "string",
                    "enum": ["manufacturing", "reaction", "invention", "copying", "research_material", "research_time"],
                },
                "hangar_id": _HANGAR_PARAM,
            },
            ["blueprint_type_id"],
        ),
        handler=_h_blueprint_materials,
        sources=("blueprint.db.blueprint_materials",),
    ),
    "bom.expand": ToolSpec(
        name="bom.expand",
        description="递归展开成品完整材料树与总成本（传 hangar_id 标注缺口）。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "quantity": {"type": "integer", "minimum": 1, "maximum": 10000},
                "bp_me": {"type": "integer", "minimum": 0, "maximum": 10},
                "hangar_id": _HANGAR_PARAM,
            },
            ["type_id"],
        ),
        handler=_h_bom_expand,
        sources=("blueprint.db", "mkt.market_prices"),
    ),
    "market.snapshot": ToolSpec(
        name="market.snapshot",
        description="单物品市场全量快照：按 include 组合 price/history/advice/analyze（默认 price+analyze）。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "region_id": _REGION_PARAM,
                "days": {"type": "integer", "minimum": 1, "maximum": 180},
                "include": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["price", "history", "advice", "analyze"]},
                    "maxItems": 4,
                },
            },
            ["type_id"],
        ),
        handler=_h_market_snapshot,
        sources=("mkt.market_prices", "mkt.price_history", "mkt.market_volume_snapshots"),
    ),
    "market.chain": ToolSpec(
        name="market.chain",
        description="产物成本传导链：用量、成本占比、30/90/180天涨跌与未跟涨度。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "max_depth_rows": {"type": "integer", "minimum": 1, "maximum": 60},
            },
            ["type_id"],
        ),
        handler=_h_market_chain,
        max_rows=60,
        sources=("mkt.price_history", "blueprint.db"),
    ),
    "market.pulse": ToolSpec(
        name="market.pulse",
        description="市场脉搏：不传 chain_key 返回总览（三条产业链+晴雨表+计划告警）；传 chain_key 返回单链详情。",
        params=_obj(
            {
                "chain_key": {"type": "string", "enum": ["t1_ships", "t2_ships_gear", "faction_ships_gear"]},
                "days": {"type": "integer", "minimum": 7, "maximum": 180},
                "region_id": _REGION_PARAM,
            }
        ),
        handler=_h_market_pulse,
        max_rows=60,
        sources=("mkt.market_chain_daily", "mkt.market_chain_members", "mkt.price_history"),
    ),
    "market.movers": ToolSpec(
        name="market.movers",
        description="近 N 天成交均价异动榜（涨跌幅、日均量、放量倍数）。",
        params=_obj(
            {
                "days": {"type": "integer", "minimum": 1, "maximum": 30},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                "region_id": _REGION_PARAM,
                "qualified_only": {"type": "boolean"},
            }
        ),
        handler=_h_market_movers,
        max_rows=60,
        sources=("mkt.price_history", "ref.item"),
    ),
    "market.lp_rates": ToolSpec(
        name="market.lp_rates",
        description="NPC 军团 LP 兑换比例榜（按 ISK/LP 降序，只读本地缓存）。",
        params=_obj(
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                "region_id": _REGION_PARAM,
                "min_daily_isk": {"type": "number", "minimum": 0},
            }
        ),
        handler=_h_market_lp_rates,
        max_rows=60,
        sources=("mkt.lp_store_offers", "mkt.market_prices", "mkt.price_history"),
    ),
    "trade.arbitrage": ToolSpec(
        name="trade.arbitrage",
        description="对比五大商贸枢纽买卖价与跨区价差。",
        params=_obj({"type_id": {"type": "integer", "minimum": 1}}, ["type_id"]),
        handler=_h_trade_arbitrage,
        sources=("mkt.market_prices", "ref.item"),
    ),
    "plan.list": ToolSpec(
        name="plan.list",
        description="生产计划查询：传 plan_id 看单条完整指标；include_readiness=true 做开工门禁缺口诊断；否则列摘要。",
        params=_obj(
            {
                "status": {"type": "string", "enum": [*PLAN_ACTIVE_STATUSES, *PLAN_TERMINAL_STATUSES]},
                "plan_id": {"type": "integer", "minimum": 1},
                "include_readiness": {"type": "boolean"},
            }
        ),
        handler=_h_plan_list_unified,
        max_rows=60,
        sources=("user.db.production_plans", "user.db.inventory_items"),
    ),
    "plan.gantt": ToolSpec(
        name="plan.gantt",
        description="活跃计划排产甘特图摘要（总耗时与产线瓶颈）。",
        params=_obj({}),
        handler=_h_plan_gantt,
        sources=("user.db.production_plans",),
    ),
    "procurement.aggregate": ToolSpec(
        name="procurement.aggregate",
        description="活跃计划汇总待采购清单（扣减机库库存）。",
        params=_obj(
            {
                "hangar_id": _HANGAR_PARAM,
                "region_id": _REGION_PARAM,
                "price_type": {"type": "string", "enum": ["sell", "buy"]},
            }
        ),
        handler=_h_procurement_aggregate,
        sources=("user.db.production_plans", "user.db.inventory_items", "mkt.market_prices"),
    ),
    "refining.eval": ToolSpec(
        name="refining.eval",
        description="化矿收益评估：直卖原矿 vs 化矿卖矿物。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "quantity": {"type": "integer", "minimum": 1, "maximum": 100000000},
                "yield_pct": {"type": "number", "minimum": 1, "maximum": 100},
            },
            ["type_id"],
        ),
        handler=_h_refining_eval,
        sources=("ref.item", "mkt.market_prices"),
    ),
    "contract.list": ToolSpec(
        name="contract.list",
        description="本机缓存的公开合同列表（item_exchange/auction/courier）。",
        params=_obj(
            {
                "region_id": _REGION_PARAM,
                "contract_type": {"type": "string", "enum": ["item_exchange", "auction", "courier"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 60},
            }
        ),
        handler=_h_contract_list,
        max_rows=60,
        sources=("mkt.contracts",),
    ),
    "research.eval": ToolSpec(
        name="research.eval",
        description="科研/发明成本评估：传 type_id 查物品拷贝发明成本，传 blueprint_type_id 查蓝图单次明细。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "blueprint_type_id": {"type": "integer", "minimum": 1},
            }
        ),
        handler=_h_research_eval,
        sources=("blueprint.db", "mkt.market_prices"),
    ),
    "analytics.startable": ToolSpec(
        name="analytics.startable",
        description="当前库存能立刻开工（及缺料最少）的蓝图榜单；支持 only_startable=true 只看可开工项、query 按名筛选；as_proposal=true 生成可勾选建单提案（不写库）。",
        params=_obj(
            {
                "hangar_id": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200},
                "only_startable": {"type": "boolean"},
                "query": {"type": "string", "maxLength": 120},
                "as_proposal": {"type": "boolean"},
            },
            ["hangar_id"],
        ),
        handler=_h_analytics_startable_or_propose,
        max_rows=200,
        sources=("user.db.inventory_items", "user.db.user_blueprints", "blueprint.db"),
    ),
    "esi.sync_status": ToolSpec(
        name="esi.sync_status",
        description="查询各数据领域 ESI 同步新鲜度、最近同步时间与过期领域。",
        params=_obj({}),
        handler=_h_esi_sync_status,
        sources=("mkt.data_sync_meta",),
    ),
    "market.orders_live": ToolSpec(
        name="market.orders_live",
        description="查询指定物品本地盘口快照与本机挂单，fetch_live=true 时尝试拉取实时 ESI 订单簿。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "region_id": _REGION_PARAM,
                "fetch_live": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30},
            },
            ["type_id"],
        ),
        handler=_h_market_orders_live,
        sources=("mkt.market_prices", "user.db.open_orders"),
    ),
    "plan.simulate": ToolSpec(
        name="plan.simulate",
        description="不落库试算一条生产计划的成本、利润、利润率、ISK/h 与耗时。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "runs": {"type": "integer", "minimum": 1, "maximum": 10000},
                "parallels": {"type": "integer", "minimum": 1, "maximum": 50},
                "me": {"type": "integer", "minimum": 0, "maximum": 10},
                "te": {"type": "integer", "minimum": 0, "maximum": 20},
                "mat_hub": {"type": "string"},
                "sell_hub": {"type": "string"},
                "mat_price_type": {"type": "string", "enum": ["buy", "sell"]},
                "prod_price_type": {"type": "string", "enum": ["buy", "sell"]},
                "hangar_id": _HANGAR_PARAM,
                "char_name": {"type": "string"},
            },
            ["type_id"],
        ),
        handler=_h_plan_simulate,
        sources=("blueprint.db", "mkt.market_prices"),
    ),
    "estimate.analyze": ToolSpec(
        name="estimate.analyze",
        description="批量物品估价与总值汇总（支持买/卖价口径与折扣）。",
        params=_obj(
            {
                "items": {
                    "type": "array",
                    "maxItems": 100,
                    "items": {"type": "object"},
                },
                "hub": {"type": "string"},
                "price_type": {"type": "string", "enum": ["buy", "sell"]},
                "discount": {"type": "number", "minimum": 0, "maximum": 10},
            },
            ["items"],
        ),
        handler=_h_estimate_analyze,
        sources=("mkt.market_prices", "ref.item"),
    ),
    "contract.inspect": ToolSpec(
        name="contract.inspect",
        description="查看单份公开合同的明细、包含物品清单与市价估值对比。",
        params=_obj(
            {
                "contract_id": {"type": "integer", "minimum": 1},
                "region_id": _REGION_PARAM,
            },
            ["contract_id"],
        ),
        handler=_h_contract_inspect,
        sources=("mkt.public_contracts", "mkt.contract_items", "mkt.market_prices"),
    ),
    "trade.batch_plan": ToolSpec(
        name="trade.batch_plan",
        description="批量评估一组物品在两个商贸枢纽间的搬砖价差、资金占用与预计利润。",
        params=_obj(
            {
                "type_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": 30},
                "from_hub": {"type": "string"},
                "to_hub": {"type": "string"},
                "budget_isk": {"type": "number", "minimum": 0},
            },
            ["type_ids"],
        ),
        handler=_h_trade_batch_plan,
        sources=("mkt.market_prices", "ref.item"),
    ),
    "analytics.blueprints": ToolSpec(
        name="analytics.blueprints",
        description="蓝图组合诊断：总数、BPO/BPC、ME分布、未使用蓝图。",
        params=_obj({"hangar_id": _HANGAR_PARAM}),
        handler=_h_analytics_blueprints,
        sources=("user.db.user_blueprints", "user.db.production_plans"),
    ),
    "analytics.investment": ToolSpec(
        name="analytics.investment",
        description="投资建议榜单：按估值取头部给建仓/持有/清仓判定。",
        params=_obj({"hangar_id": _HANGAR_PARAM, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}),
        handler=_h_analytics_investment,
        max_rows=20,
        sources=("user.db.inventory_items", "mkt"),
    ),
    "item.search": ToolSpec(
        name="item.search",
        description="按中英文名搜索物品与制造蓝图 blueprint_type_id（查未知物品前先调此工具）。",
        params=_obj(
            {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            ["query"],
        ),
        handler=_h_item_search,
        max_rows=50,
        sources=("ref.item", "blueprint.db.blueprint_products"),
    ),
    "character.capacity": ToolSpec(
        name="character.capacity",
        description="各角色制造/科研/反应并行槽位占用。",
        params=_obj({"include_pending": {"type": "boolean"}}),
        handler=_h_character_capacity,
        sources=("char_config.json", "user.db.production_plans"),
    ),
    "orders.open": ToolSpec(
        name="orders.open",
        description="当前活跃挂单列表（买/卖单、价格、余量、角色）。默认返回 60 条，可传 limit 最高 200。",
        params=_obj(
            {
                "is_buy": {"type": "boolean"},
                "type_id": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200},
            }
        ),
        handler=_h_orders_open,
        max_rows=60,
        sources=("user.db.open_orders",),
    ),
    "watchlist.list": ToolSpec(
        name="watchlist.list",
        description="市场关注列表（阈值、最新价、加入价、备注）。",
        params=_obj({}),
        handler=_h_watchlist_list,
        sources=("user.db.watchlist_items", "mkt.market_prices", "ref.item"),
    ),
}

LEGACY_READ_TOOLS: dict[str, ToolSpec] = {
    "inventory.summary": ToolSpec(
        name="inventory.summary",
        description="机库资产汇总（兼容旧名）。",
        params=_obj({"hangar_id": _HANGAR_PARAM}),
        handler=_h_inventory_summary,
        sources=("user.db.inventory_items", "mkt.market_prices", "ref.item"),
    ),
    "analytics.appraise": ToolSpec(
        name="analytics.appraise",
        description="AI 盘点（兼容旧名）。",
        params=_obj({"hangar_id": _HANGAR_PARAM}),
        handler=_h_analytics_appraise,
        sources=("user.db.inventory_items", "mkt"),
    ),
    "market.price": ToolSpec(
        name="market.price",
        description="某物品实时快照买卖价（兼容旧名）。",
        params=_obj(
            {"type_id": {"type": "integer", "minimum": 1}, "region_id": {"type": "integer", "minimum": 1}},
            ["type_id"],
        ),
        handler=_h_market_price,
        sources=("mkt.market_prices",),
    ),
    "market.history": ToolSpec(
        name="market.history",
        description="某物品历史日 K 行情（兼容旧名）。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "region_id": _REGION_PARAM,
                "days": {"type": "integer", "minimum": 1, "maximum": 180},
            },
            ["type_id"],
        ),
        handler=_h_market_history,
        max_rows=180,
        sources=("mkt.price_history",),
    ),
    "market.advice": ToolSpec(
        name="market.advice",
        description="挂单/吃单建议（兼容旧名）。",
        params=_obj(
            {"type_id": {"type": "integer", "minimum": 1}, "region_id": {"type": "integer", "minimum": 1}},
            ["type_id"],
        ),
        handler=_h_market_advice,
        sources=("mkt.price_history", "mkt.market_volume_snapshots"),
    ),
    "market.analyze": ToolSpec(
        name="market.analyze",
        description="单物品市场画像（兼容旧名）。",
        params=_obj(
            {
                "type_id": {"type": "integer", "minimum": 1},
                "region_id": _REGION_PARAM,
                "days": {"type": "integer", "minimum": 3, "maximum": 90},
            },
            ["type_id"],
        ),
        handler=_h_market_analyze,
        sources=("mkt.price_history", "mkt.market_prices"),
    ),
    "market.pulse_overview": ToolSpec(
        name="market.pulse_overview",
        description="市场脉搏总览（兼容旧名）。",
        params=_obj(
            {
                "region_id": _REGION_PARAM,
                "days": {"type": "integer", "minimum": 7, "maximum": 180},
            }
        ),
        handler=_h_market_pulse_overview,
        max_rows=60,
        sources=("mkt.market_chain_daily", "mkt.price_history", "user.db.production_plans"),
    ),
    "market.industry_chain": ToolSpec(
        name="market.industry_chain",
        description="单条动态产业链详情（兼容旧名）。",
        params=_obj(
            {
                "chain_key": {"type": "string", "enum": ["t1_ships", "t2_ships_gear", "faction_ships_gear"]},
                "days": {"type": "integer", "minimum": 7, "maximum": 180},
                "region_id": _REGION_PARAM,
            },
            ["chain_key"],
        ),
        handler=_h_market_industry_chain,
        max_rows=60,
        sources=("mkt.market_chain_daily", "mkt.market_chain_members", "mkt.price_history"),
    ),
    "research.cost": ToolSpec(
        name="research.cost",
        description="物品拷贝/发明成本（兼容旧名）。",
        params=_obj({"type_id": {"type": "integer", "minimum": 1}}, ["type_id"]),
        handler=_h_research_cost,
        sources=("blueprint.db", "mkt.market_prices"),
    ),
    "research.roi": ToolSpec(
        name="research.roi",
        description="蓝图科研单次成本明细（兼容旧名）。",
        params=_obj({"blueprint_type_id": {"type": "integer", "minimum": 1}}, ["blueprint_type_id"]),
        handler=_h_research_roi,
        sources=("blueprint.db", "mkt.market_prices"),
    ),
    "plan.metrics": ToolSpec(
        name="plan.metrics",
        description="单条生产计划指标（兼容旧名）。",
        params=_obj({"plan_id": {"type": "integer", "minimum": 1}}, ["plan_id"]),
        handler=_h_plan_metrics,
        sources=("user.db.production_plans",),
    ),
    "plan.readiness": ToolSpec(
        name="plan.readiness",
        description="开工门禁诊断（兼容旧名）。",
        params=_obj({"plan_id": {"type": "integer", "minimum": 1}}),
        handler=_h_plan_readiness,
        max_rows=60,
        sources=("user.db.production_plans", "user.db.inventory_items"),
    ),
}
