"""BOM 传导链与市场产业链服务门面。

完整说明见 docs/dev/module-notes.md 的 services/market_chain_service.py 一节。

已拆分为三个内聚子模块：
- `services.market.market_chain_core`: 链定义、资格筛选、篮子计算、K 线与动态产业链
- `services.market.market_barometer_service`: 脑部加速器、训练画像与经济晴雨表
- `services.market.market_macro_alerts`: 宏观板块矩阵、异动筛选、计划影响与 AI 预警触发
"""

# ruff: noqa: F401

from __future__ import annotations

from services.market.market_barometer_recompute import (
    _ACCELERATOR_SPECS,
    _estimate_accelerator_specs,
)
from services.market.market_barometer_service import (
    _ACCEL_TYPE_CACHE,
    _get_cached_accelerator_types,
    clear_accel_type_cache,
    get_economic_barometer,
    recompute_economic_barometer_in_memory,
)
from services.market.market_chain_core import (
    _CAPITAL_SHIP_GROUP_IDS,
    _CHAIN_DEFS,
    _ELIGIBLE_CACHE,
    _ELIGIBLE_CACHE_LOCK,
    _FACTION_NAME_MARKERS,
    _FACTION_SHIP_MARKET_GROUP_IDS,
    _MEMBER_WEIGHT_CAP,
    _SPECIAL_SHIP_MARKET_GROUP_IDS,
    _SQL_PARAM_CHUNK,
    _T1_REGULAR_SHIP_GROUP_IDS,
    _T2_SHIP_GROUP_IDS,
    ALPHA_INJECTOR_TYPE_ID,
    CHG_WINDOWS,
    JITA_RID,
    MARKET_CHAIN_DAILY_DDL,
    MARKET_CHAIN_MEMBERS_DDL,
    PLEX_REGION_ID,
    PLEX_TYPE_ID,
    SKILL_EXTRACTOR_TYPE_ID,
    SKILL_INJECTOR_TYPE_ID,
    SMALL_INJECTOR_TYPE_ID,
    _batch_blueprint_products,
    _batch_manufacturing_margins,
    _build_candles,
    _build_components,
    _cap_weights,
    _change_pct,
    _chunks,
    _classify_chain_eligible,
    _compute_chain_data,
    _daily_chg_series,
    _eligible_cache_key,
    _fetch_series,
    _item_columns,
    _latest_history_date,
    _load_turnover_rows,
    _pct_change_from_series,
    _Point,
    _resolve_names_ref,
    _select_basket,
    _table_exists,
    _table_exists_in,
    _window_price,
    get_dynamic_chains,
    get_item_industrial_anchors,
    get_item_kline,
    get_transmission_chain,
    refresh_chain_daily,
    search_chain_catalog,
)
from services.market.market_macro_alerts import (
    _LAST_SP_SIGN,
    _MACRO_MATRIX_CACHE,
    _MACRO_MATRIX_MAX_SIZE,
    _MACRO_MATRIX_TTL_SEC,
    _MACRO_SECTOR_DEFS,
    _MATERIAL_CATEGORY_IDS,
    _MATERIAL_GROUP_IDS,
    _TRIGGER_COOLDOWN_SECONDS,
    _TRIGGER_LAST_FIRED,
    _TRIGGER_LOCK,
    _should_fire_persistent_trigger,
    clear_market_chain_caches,
    compute_ai_alert_triggers,
    get_affected_plan_alerts,
    get_filtered_movers,
    get_macro_sector_matrix,
    get_plan_cost_impacts,
)

__all__ = [
    "ALPHA_INJECTOR_TYPE_ID",
    "CHG_WINDOWS",
    "JITA_RID",
    "MARKET_CHAIN_DAILY_DDL",
    "MARKET_CHAIN_MEMBERS_DDL",
    "PLEX_REGION_ID",
    "PLEX_TYPE_ID",
    "SKILL_EXTRACTOR_TYPE_ID",
    "SKILL_INJECTOR_TYPE_ID",
    "SMALL_INJECTOR_TYPE_ID",
    "clear_accel_type_cache",
    "clear_market_chain_caches",
    "compute_ai_alert_triggers",
    "get_affected_plan_alerts",
    "get_dynamic_chains",
    "get_economic_barometer",
    "get_filtered_movers",
    "get_item_industrial_anchors",
    "get_item_kline",
    "get_macro_sector_matrix",
    "get_plan_cost_impacts",
    "get_transmission_chain",
    "recompute_economic_barometer_in_memory",
    "refresh_chain_daily",
    "search_chain_catalog",
]
